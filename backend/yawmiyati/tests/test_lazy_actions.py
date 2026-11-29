"""Automatic actions that run while lists load: each item in its own transaction.

A forced audit failure on one item rolls back that item only and is logged; the list still
returns 200, the other items are processed, and the failed item is retried on the next request.
Runs in autocommit (APITransactionTestCase), as production does.
"""
import datetime

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITransactionTestCase

from accounts.models import Role
from assignments.models import (
    AssignmentStatus, AttendanceRecord, AttendanceStatus, CompletionRecord, CompletionStatus,
)
from audit.models import AuditEvent
from notifications.models import Notification
from wages.models import (
    PaymentAttempt, PaymentAttemptStatus, PaymentDeclaration, PaymentDeclarationStatus,
    WageObligation, WageObligationStatus,
)
from wages.tests.test_wages import make_business, make_job_and_assignment, make_obligation, make_user, make_worker
from yawmiyati.tests.forced_failures import FAILURES, audit_fails_when

STALE = datetime.timedelta(hours=25)
LISTS = ("wage-list", "notification-list")


class LazyActionFixtures:

    def setUp(self):
        super().setUp()
        self.biz_user, self.biz_profile = make_business("+970599019001")
        self.worker_a = make_worker("+970599019002")
        self.worker_b = make_worker("+970599019003")
        self.admin = make_user("+970599019004", Role.ADMIN, is_staff=True)

    def get_list(self, name, user):
        self.client.force_authenticate(user=user)
        return self.client.get(reverse(name))


class AutoAcknowledgeIsolationTests(LazyActionFixtures, APITransactionTestCase):

    def _provider_paid(self, worker, reference):
        _, assignment = make_job_and_assignment(self.biz_profile, worker)
        obligation = make_obligation(assignment, obligation_status=WageObligationStatus.AWAITING_ACK)
        PaymentAttempt.objects.create(
            wage_obligation=obligation, provider="fake", idempotency_key=f"test-{obligation.pk}",
            amount=obligation.amount, currency="ILS", payer_wallet="0599000001", payee_wallet=worker.phone,
            initiated_by=self.biz_user, status=PaymentAttemptStatus.SUCCEEDED, provider_reference=reference,
        )
        declaration = PaymentDeclaration.objects.create(
            wage_obligation=obligation, declared_amount=obligation.amount, currency="ILS",
            payment_date=timezone.localdate(), payment_method="JAWWAL_PAY", declared_by=self.biz_user,
            provider_confirmed=True, transaction_reference=reference,
        )
        PaymentDeclaration.objects.filter(pk=declaration.pk).update(declared_at=timezone.now() - STALE)
        return obligation, declaration

    def _state(self, obligation, declaration):
        return (WageObligation.objects.get(pk=obligation.pk).status,
                PaymentDeclaration.objects.get(pk=declaration.pk).status)

    def test_one_failed_acknowledgement_does_not_stop_the_list(self):
        for list_name in LISTS:
            for failure_name, failure in FAILURES.items():
                with self.subTest(list=list_name, failure=failure_name):
                    PaymentAttempt.objects.all().delete()
                    PaymentDeclaration.objects.all().delete()
                    WageObligation.objects.all().delete()
                    failing = self._provider_paid(self.worker_a, "JP-A")
                    other = self._provider_paid(self.worker_b, "JP-B")
                    target = str(failing[0].pk)
                    with audit_fails_when(failure, lambda **f: f.get("action") == "payment_auto_acknowledged"
                                          and f.get("object_id") == target), \
                            self.assertLogs("yawmiyati.lazy", level="ERROR"):
                        response = self.get_list(list_name, self.worker_a)
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    self.assertEqual(self._state(*failing),
                                     (WageObligationStatus.AWAITING_ACK, PaymentDeclarationStatus.SUBMITTED))
                    self.assertEqual(self._state(*other),
                                     (WageObligationStatus.VERIFIED_PAID, PaymentDeclarationStatus.ACKNOWLEDGED))
                    self.assertFalse(AuditEvent.objects.filter(action="payment_auto_acknowledged",
                                                               object_id=target).exists())

                    response = self.get_list(list_name, self.worker_a)  # retried on the next request
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    self.assertEqual(self._state(*failing),
                                     (WageObligationStatus.VERIFIED_PAID, PaymentDeclarationStatus.ACKNOWLEDGED))
                    self.assertTrue(AuditEvent.objects.filter(action="payment_auto_acknowledged",
                                                              object_id=target).exists())


class AutoConfirmIsolationTests(LazyActionFixtures, APITransactionTestCase):

    def _assignment(self, worker):
        _, assignment = make_job_and_assignment(self.biz_profile, worker)
        assignment.status = AssignmentStatus.ACCEPTED
        assignment.save(update_fields=["status"])
        return assignment

    def _stale_attendance(self, assignment):
        record = AttendanceRecord.objects.create(
            assignment=assignment, submitted_by=assignment.worker, work_date=timezone.localdate(),
        )
        AttendanceRecord.objects.filter(pk=record.pk).update(submitted_at=timezone.now() - STALE)
        return record

    def _stale_completion(self, assignment):
        record = CompletionRecord.objects.create(assignment=assignment, submitted_by=assignment.worker)
        CompletionRecord.objects.filter(pk=record.pk).update(submitted_at=timezone.now() - STALE)
        return record

    def _notifications(self, assignment):
        return Notification.objects.filter(related_model="Assignment", related_id=str(assignment.pk)).count()

    def test_one_failed_attendance_confirmation_does_not_stop_the_list(self):
        for list_name in LISTS:
            for failure_name, failure in FAILURES.items():
                with self.subTest(list=list_name, failure=failure_name):
                    a, b = self._assignment(self.worker_a), self._assignment(self.worker_b)
                    failing, other = self._stale_attendance(a), self._stale_attendance(b)
                    target = str(failing.pk)
                    with audit_fails_when(failure, lambda **f: f.get("action") == "attendance_auto_confirmed"
                                          and f.get("object_id") == target), \
                            self.assertLogs("yawmiyati.lazy", level="ERROR"):
                        response = self.get_list(list_name, self.worker_a)
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    failing.refresh_from_db()
                    other.refresh_from_db()
                    self.assertEqual((failing.status, failing.confirmed_at), (AttendanceStatus.SUBMITTED, None))
                    self.assertEqual(self._notifications(a), 0)
                    self.assertEqual(other.status, AttendanceStatus.CONFIRMED)
                    self.assertEqual(self._notifications(b), 2)

                    self.get_list(list_name, self.worker_a)  # retried on the next request
                    failing.refresh_from_db()
                    self.assertEqual(failing.status, AttendanceStatus.CONFIRMED)

    def test_one_failed_completion_confirmation_does_not_stop_the_list(self):
        for list_name in LISTS:
            for failure_name, failure in FAILURES.items():
                with self.subTest(list=list_name, failure=failure_name):
                    a, b = self._assignment(self.worker_a), self._assignment(self.worker_b)
                    failing, other = self._stale_completion(a), self._stale_completion(b)
                    target = str(failing.pk)
                    with audit_fails_when(failure, lambda **f: f.get("action") == "completion_auto_confirmed"
                                          and f.get("object_id") == target), \
                            self.assertLogs("yawmiyati.lazy", level="ERROR"):
                        response = self.get_list(list_name, self.worker_a)
                    self.assertEqual(response.status_code, status.HTTP_200_OK)
                    failing.refresh_from_db()
                    a.refresh_from_db()
                    self.assertEqual(failing.status, CompletionStatus.SUBMITTED)
                    self.assertEqual(a.status, AssignmentStatus.ACCEPTED)
                    self.assertFalse(WageObligation.objects.filter(assignment=a).exists())
                    self.assertFalse(AuditEvent.objects.filter(action="wage_created",
                                                               details__assignment_id=str(a.pk)).exists())
                    other.refresh_from_db()
                    b.refresh_from_db()
                    self.assertEqual((other.status, b.status), (CompletionStatus.CONFIRMED, AssignmentStatus.COMPLETED))
                    self.assertTrue(WageObligation.objects.filter(assignment=b).exists())

                    self.get_list(list_name, self.worker_a)  # retried on the next request
                    failing.refresh_from_db()
                    self.assertEqual(failing.status, CompletionStatus.CONFIRMED)
                    self.assertTrue(WageObligation.objects.filter(assignment=a).exists())

    def test_assignment_screens_survive_a_failed_confirmation(self):
        """The same auto-confirm runs when an assignment, its attendance or its completion opens."""
        a = self._assignment(self.worker_a)
        record = self._stale_completion(a)
        target = str(record.pk)
        for name in ("assignment-detail", "completion"):
            with self.subTest(screen=name):
                with audit_fails_when(FAILURES["python error"],
                                      lambda **f: f.get("action") == "completion_auto_confirmed"
                                      and f.get("object_id") == target), \
                        self.assertLogs("yawmiyati.lazy", level="ERROR"):
                    self.client.force_authenticate(user=self.worker_a)
                    response = self.client.get(reverse(name, args=[a.pk]))
                self.assertEqual(response.status_code, status.HTTP_200_OK)
                record.refresh_from_db()
                self.assertEqual(record.status, CompletionStatus.SUBMITTED)
                if name == "assignment-detail":
                    self.assertEqual(response.data["status"], AssignmentStatus.ACCEPTED)
