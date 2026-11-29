"""A failed notification never undoes the action that sent it: «الدفع تم» / «الدفع لم يتم» and the
admin's add-job and publish-job actions stay saved, with their audit entries, and the error is logged.
The failure is a real database error, so only a savepoint keeps the transaction usable."""
from unittest import mock

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITransactionTestCase

from accounts.models import Role, User
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from jobs.models import JobListing, JobListingStatus
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_c5_cancel import make_business as make_jobs_business, make_job
from notifications.models import Notification
from wages.models import PaymentDeclaration, PaymentDeclarationStatus, WageObligation, WageObligationStatus
from wages.tests.test_wages import (
    make_business, make_declaration, make_job_and_assignment, make_obligation, make_user, make_worker,
)
from yawmiyati.tests.forced_failures import database_error


def notifications_fail():
    return mock.patch.object(Notification.objects, "create", side_effect=database_error)


class SettlementNotificationTests(APITransactionTestCase):

    def setUp(self):
        self.admin = make_user("+970599019101", Role.ADMIN, is_staff=True)
        biz_user, biz_profile = make_business("+970599019102")
        self.worker = make_worker("+970599019103")
        _, assignment = make_job_and_assignment(biz_profile, self.worker)
        self.obligation = make_obligation(assignment, obligation_status=WageObligationStatus.DISPUTED)
        self.declaration = make_declaration(self.obligation, biz_user, decl_status=PaymentDeclarationStatus.DISPUTED)
        self.dispute = Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=assignment,
                                              wage_obligation=self.obligation, raised_by=self.worker,
                                              description="لم أستلم")
        self.client.force_authenticate(user=self.admin)

    def test_settlement_survives_failed_notifications(self):
        for action, wage_status in (("verify", WageObligationStatus.VERIFIED_PAID),
                                    ("reject", WageObligationStatus.DUE)):
            with self.subTest(action=action):
                WageObligation.objects.filter(pk=self.obligation.pk).update(status=WageObligationStatus.DISPUTED)
                PaymentDeclaration.objects.filter(pk=self.declaration.pk).update(
                    status=PaymentDeclarationStatus.DISPUTED)
                Dispute.objects.filter(pk=self.dispute.pk).update(status=DisputeStatus.OPEN)
                with notifications_fail(), self.assertLogs("wages.views", level="ERROR"):
                    r = self.client.post(reverse("wage-admin-verify", args=[self.obligation.pk, self.declaration.pk]),
                                         {"action": action, "review_notes": "قرار المشرف"}, format="json")
                self.assertEqual(r.status_code, status.HTTP_200_OK, r.content)
                self.assertEqual(WageObligation.objects.get(pk=self.obligation.pk).status, wage_status)
                self.assertEqual(Dispute.objects.get(pk=self.dispute.pk).status, DisputeStatus.RESOLVED)
                audit_action = "payment_verified" if action == "verify" else "payment_rejected"
                self.assertTrue(AuditEvent.objects.filter(action=audit_action).exists())
                self.assertFalse(Notification.objects.exists())


class AdminJobNotificationTests(APITransactionTestCase):

    def setUp(self):
        self.admin = User.objects.create_user("+970599019201", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.biz_user, self.bp = make_jobs_business("+970599019202")
        self.client.force_authenticate(user=self.admin)

    def test_admin_add_job_survives_a_failed_notification(self):
        with notifications_fail(), self.assertLogs("jobs.views", level="ERROR"):
            r = self.client.post(reverse("admin-business-jobs", args=[self.bp.pk]), job_body(), format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.content)
        job = JobListing.objects.get(pk=r.json()["id"])
        self.assertEqual((job.business, job.status), (self.bp, JobListingStatus.DRAFT))
        self.assertTrue(AuditEvent.objects.filter(action="job_created_by_admin", object_id=str(job.pk)).exists())
        self.assertFalse(Notification.objects.exists())

    def test_admin_publish_job_survives_a_failed_notification(self):
        job = make_job(self.bp, status=JobListingStatus.DRAFT, days_ahead=3)
        with notifications_fail(), self.assertLogs("jobs.views", level="ERROR"):
            r = self.client.post(reverse("admin-job-publish", args=[job.pk]),
                                 {"expected_version": job.version, "reason": "طلب صاحب المنشأة"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.content)
        job.refresh_from_db()
        self.assertEqual(job.status, JobListingStatus.PUBLISHED)
        self.assertTrue(AuditEvent.objects.filter(action="job_published_by_admin", object_id=str(job.pk)).exists())
        self.assertFalse(Notification.objects.exists())
