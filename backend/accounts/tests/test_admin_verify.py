"""Admin verification of businesses and workers: each action is saved with its audit entry, or not at all."""
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase, APITransactionTestCase

from accounts.models import BusinessProfile, Role, User, VerificationStatus, WorkerProfile
from audit.models import AuditEvent
from yawmiyati.tests.forced_failures import RollbackAssertions, audit_fails


class AdminVerifyFixtures:

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("+970599018001", "P@ss1234", role=Role.ADMIN, is_staff=True)
        biz_user = User.objects.create_user("+970599018002", "P@ss1234", role=Role.BUSINESS)
        self.business = BusinessProfile.objects.create(
            user=biz_user, legal_name="Verify Co", contact_name="Owner", contact_phone="0599000400",
        )
        worker_user = User.objects.create_user("+970599018003", "P@ss1234", role=Role.WORKER)
        self.worker = WorkerProfile.objects.create(user=worker_user, full_name="Verify Worker")

    def verify_business(self, action, reason=""):
        self.client.force_authenticate(user=self.admin)
        return self.client.patch(reverse("admin-business-verify", args=[self.business.pk]),
                                 {"action": action, "reason": reason}, format="json")

    def verify_worker(self, action):
        self.client.force_authenticate(user=self.admin)
        return self.client.patch(reverse("admin-worker-verify", args=[self.worker.pk]),
                                 {"action": action}, format="json")

    def business_state(self):
        bp = BusinessProfile.objects.select_related("user").get(pk=self.business.pk)
        return (bp.verification_status, bp.verified_by_id, bp.verified_at, bp.suspension_reason,
                bp.user.is_verified, AuditEvent.objects.count())

    def worker_state(self):
        return (User.objects.get(pk=self.worker.user_id).is_verified, AuditEvent.objects.count())


class AdminVerifyTests(AdminVerifyFixtures, APITestCase):

    def audited(self, action, object_id):
        return AuditEvent.objects.filter(action=action, actor=self.admin, object_id=str(object_id)).exists()

    def test_approve_business(self):
        response = self.verify_business("approve")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        state = self.business_state()
        self.assertEqual((state[0], state[1], state[4]), (VerificationStatus.APPROVED, self.admin.pk, True))
        self.assertTrue(self.audited("business_approved", self.business.pk))

    def test_reject_business(self):
        response = self.verify_business("reject", reason="وثائق ناقصة")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.business_state()[0], VerificationStatus.REJECTED)
        self.assertTrue(self.audited("business_rejected", self.business.pk))

    def test_suspend_business(self):
        self.verify_business("approve")
        response = self.verify_business("suspend", reason="شكاوى متكررة")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        state = self.business_state()
        self.assertEqual((state[0], state[3], state[4]), (VerificationStatus.SUSPENDED, "شكاوى متكررة", False))
        self.assertTrue(self.audited("business_suspended", self.business.pk))

    def test_verify_and_suspend_worker(self):
        response = self.verify_worker("verify")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertTrue(self.worker_state()[0])
        self.assertTrue(self.audited("worker_verified", self.worker.pk))
        response = self.verify_worker("suspend")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(self.worker_state()[0])
        self.assertTrue(self.audited("worker_suspended", self.worker.pk))


class AdminVerifyRollbackTests(AdminVerifyFixtures, RollbackAssertions, APITransactionTestCase):

    def test_business_actions_roll_back_when_audit_fails(self):
        for action, reason, start in (("approve", "", VerificationStatus.PENDING),
                                      ("reject", "وثائق ناقصة", VerificationStatus.PENDING),
                                      ("suspend", "شكاوى متكررة", VerificationStatus.APPROVED)):
            with self.subTest(action=action):
                BusinessProfile.objects.filter(pk=self.business.pk).update(verification_status=start)
                User.objects.filter(pk=self.business.user_id).update(
                    is_verified=start == VerificationStatus.APPROVED)
                before = self.assert_rolls_back(
                    audit_fails, lambda: self.verify_business(action, reason), self.business_state)
                self.assertEqual(before[0], start)

    def test_worker_actions_roll_back_when_audit_fails(self):
        for action, start in (("verify", False), ("suspend", True)):
            with self.subTest(action=action):
                User.objects.filter(pk=self.worker.user_id).update(is_verified=start)
                before = self.assert_rolls_back(audit_fails, lambda: self.verify_worker(action), self.worker_state)
                self.assertEqual(before[0], start)
