"""A failed audit entry or dispute record rolls back the whole wage action.

Runs in autocommit (APITransactionTestCase), as production does; see yawmiyati.tests.forced_failures.
"""
import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITransactionTestCase

from accounts.models import Role
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeEvent, DisputeStatus
from notifications.models import Notification
from wages.models import (
    PaymentAttempt, PaymentAttemptStatus, PaymentDeclaration, PaymentDeclarationStatus,
    WageObligation, WageObligationStatus,
)
from wages.tests.test_wages import (
    make_business, make_declaration, make_job_and_assignment, make_obligation, make_user, make_worker,
)
from yawmiyati.tests.forced_failures import (
    RollbackAssertions, audit_fails, database_error, dispute_fails,
)


class WageActionRollbackTests(RollbackAssertions, APITransactionTestCase):

    def setUp(self):
        super().setUp()
        self.admin = make_user("+970599017001", Role.ADMIN, is_staff=True)
        self.biz_user, biz_profile = make_business("+970599017002")
        self.worker = make_worker("+970599017003")
        _, self.assignment = make_job_and_assignment(biz_profile, self.worker)
        self.obligation = make_obligation(self.assignment, obligation_status=WageObligationStatus.AWAITING_ACK)
        self.declaration = make_declaration(self.obligation, self.biz_user)

    def _disputed(self):
        """The worker pressed «لم أستلم أجري»: the state admin verify/reject settle."""
        self.obligation.status = WageObligationStatus.DISPUTED
        self.obligation.save(update_fields=["status"])
        self.declaration.status = PaymentDeclarationStatus.DISPUTED
        self.declaration.save(update_fields=["status"])
        Dispute.objects.create(
            category="PAYMENT_NOT_RECEIVED", assignment=self.assignment,
            wage_obligation=self.obligation, raised_by=self.worker, description="لم أستلم",
        )

    def _snapshot(self):
        wage = WageObligation.objects.get(pk=self.obligation.pk)
        return {
            "wage": wage.status,
            "declarations": sorted(
                PaymentDeclaration.objects.filter(wage_obligation=self.obligation)
                .values_list("pk", "status", "reviewed_by_id", "reviewed_at", "review_notes")
            ),
            "disputes": sorted(
                Dispute.objects.filter(wage_obligation=self.obligation)
                .values_list("pk", "status", "resolved_at", "resolution_notes")
            ),
            "dispute_events": DisputeEvent.objects.count(),
            "audit": AuditEvent.objects.count(),
            "notifications": Notification.objects.count(),
        }

    def _check(self, patcher, request):
        return self.assert_rolls_back(patcher, request, self._snapshot)

    def _declare(self):
        self.client.force_authenticate(user=self.biz_user)
        return self.client.post(reverse("wage-declare-payment", args=[self.obligation.pk]),
                                {"transaction_reference": "TEST-0001"}, format="json")

    def _acknowledge(self):
        self.client.force_authenticate(user=self.worker)
        return self.client.post(reverse("wage-acknowledge", args=[self.obligation.pk]), {}, format="json")

    def _dispute_payment(self):
        self.client.force_authenticate(user=self.worker)
        return self.client.post(reverse("wage-dispute-payment", args=[self.obligation.pk]),
                                {"description": "لم أستلم أجري"}, format="json")

    def _settle(self, action):
        self.client.force_authenticate(user=self.admin)
        return self.client.post(reverse("wage-admin-verify", args=[self.obligation.pk, self.declaration.pk]),
                                {"action": action, "review_notes": "قرار المشرف"}, format="json")

    def _phone_resolve(self, action):
        self.client.force_authenticate(user=self.admin)
        return self.client.patch(reverse("wage-admin-phone-resolve", args=[self.obligation.pk]),
                                 {"action": action, "notes": "تحدثت مع العامل"}, format="json")

    def test_declare_payment_rolls_back_when_audit_fails(self):
        WageObligation.objects.filter(pk=self.obligation.pk).update(status=WageObligationStatus.DUE)
        PaymentDeclaration.objects.filter(pk=self.declaration.pk).delete()
        before = self._check(audit_fails, self._declare)
        self.assertEqual((before["wage"], before["declarations"]), (WageObligationStatus.DUE, []))

    def test_acknowledge_rolls_back_when_audit_fails(self):
        before = self._check(audit_fails, self._acknowledge)
        self.assertEqual(before["wage"], WageObligationStatus.AWAITING_ACK)

    def test_dispute_payment_rolls_back_when_audit_fails(self):
        before = self._check(audit_fails, self._dispute_payment)
        self.assertEqual(before["disputes"], [])

    def test_dispute_payment_rolls_back_when_dispute_record_fails(self):
        self._check(dispute_fails, self._dispute_payment)

    def test_verify_and_reject_roll_back_when_audit_fails(self):
        self._disputed()
        for action in ("verify", "reject"):
            with self.subTest(action=action):
                before = self._check(audit_fails, lambda: self._settle(action))
                self.assertEqual(before["wage"], WageObligationStatus.DISPUTED)
                self.assertEqual(before["disputes"][0][1], DisputeStatus.OPEN)

    def test_admin_phone_resolve_rolls_back_when_audit_fails(self):
        for action in ("confirmed_by_phone", "disputed_by_phone"):
            with self.subTest(action=action):
                before = self._check(audit_fails, lambda: self._phone_resolve(action))
                self.assertEqual(before["disputes"], [])

    def test_admin_phone_dispute_rolls_back_when_dispute_record_fails(self):
        self._check(dispute_fails, lambda: self._phone_resolve("disputed_by_phone"))

    def test_auto_acknowledge_rolls_back_when_audit_fails(self):
        """A provider-confirmed transfer acknowledged after 24 hours, when the wage list loads."""
        PaymentAttempt.objects.create(
            wage_obligation=self.obligation, provider="fake", idempotency_key=f"test-{self.obligation.pk}",
            amount=self.obligation.amount, currency="ILS", payer_wallet="0599000001",
            payee_wallet=self.worker.phone, initiated_by=self.biz_user,
            status=PaymentAttemptStatus.SUCCEEDED, provider_reference="JP-REF-1",
        )
        PaymentDeclaration.objects.filter(pk=self.declaration.pk).update(
            provider_confirmed=True, transaction_reference="JP-REF-1",
            declared_at=timezone.now() - datetime.timedelta(hours=25))

        def wage_list():
            self.client.force_authenticate(user=self.worker)
            return self.client.get(reverse("wage-list"))

        before = self._check(audit_fails, wage_list)
        self.assertEqual(before["wage"], WageObligationStatus.AWAITING_ACK)
        response = wage_list()  # control: without the failure it is acknowledged, with its audit entry
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(self._snapshot()["wage"], WageObligationStatus.VERIFIED_PAID)
        self.assertTrue(AuditEvent.objects.filter(action="payment_auto_acknowledged").exists())

    def test_actions_succeed_with_their_audit_and_dispute(self):
        """Control: without a forced failure the same requests succeed and leave their records."""
        response = self._dispute_payment()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertEqual(Dispute.objects.filter(wage_obligation=self.obligation).count(), 1)
        self.assertTrue(AuditEvent.objects.filter(action="payment_disputed",
                                                  object_id=str(self.obligation.pk)).exists())
        response = self._settle("verify")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        self.assertTrue(AuditEvent.objects.filter(action="payment_verified").exists())


class NotificationFailureTests(APITransactionTestCase):
    """A notification is allowed to fail: in its own savepoint, it is logged and the action stays saved."""

    def setUp(self):
        self.biz_user, biz_profile = make_business("+970599017011")
        self.worker = make_worker("+970599017012")
        _, assignment = make_job_and_assignment(biz_profile, self.worker)
        self.obligation = make_obligation(assignment, obligation_status=WageObligationStatus.DUE)

    def test_declare_payment_survives_a_failed_notification(self):
        """A real database error: the savepoint keeps the outer transaction usable."""
        self.client.force_authenticate(user=self.biz_user)
        with mock.patch.object(Notification.objects, "create", side_effect=database_error), \
                self.assertLogs("wages.views", level="ERROR"):
            response = self.client.post(reverse("wage-declare-payment", args=[self.obligation.pk]),
                                        {"transaction_reference": "TEST-0001"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        self.obligation.refresh_from_db()
        self.assertEqual(self.obligation.status, WageObligationStatus.AWAITING_ACK)
        self.assertTrue(AuditEvent.objects.filter(action="payment_declared").exists())


class DisputeResolveRollbackTests(RollbackAssertions, APITransactionTestCase):

    def setUp(self):
        super().setUp()
        self.admin = make_user("+970599017021", Role.ADMIN, is_staff=True)
        biz_user, biz_profile = make_business("+970599017022")
        self.worker = make_worker("+970599017023")
        _, assignment = make_job_and_assignment(biz_profile, self.worker)
        self.dispute = Dispute.objects.create(
            category="OTHER", assignment=assignment, raised_by=self.worker, description="مشكلة",
        )

    def _snapshot(self):
        dispute = Dispute.objects.get(pk=self.dispute.pk)
        return (dispute.status, dispute.resolution_notes, dispute.resolved_at,
                DisputeEvent.objects.filter(dispute=dispute).count(), AuditEvent.objects.count())

    def test_resolve_rolls_back_when_audit_fails(self):
        def resolve():
            self.client.force_authenticate(user=self.admin)
            return self.client.post(reverse("admin-dispute-resolve", args=[self.dispute.pk]),
                                    {"resolution_notes": "تمت المراجعة"}, format="json")

        before = self.assert_rolls_back(audit_fails, resolve, self._snapshot)
        self.assertEqual(before[:3], (DisputeStatus.OPEN, "", None))
