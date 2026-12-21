"""Admin password reset → temporary password shown once, sessions ended, the API refuses everything
but choosing a new password until the user does; both steps audited without the password."""
from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Role, User
from accounts.passwords import TEMP_ALPHABET, TEMP_LENGTH
from audit.models import AuditEvent
from jobs.tests.test_c5_cancel import make_business, make_worker
from notifications.models import DeviceToken

NEW_PASSWORD = "Gaza-Bakery-2026"


class PasswordResetTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.admin = User.objects.create_user("+970599950001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.biz_user, self.bp = make_business("+970599950002")
        self.worker = make_worker("+970599950003")
        self.worker_profile = self.worker.worker_profile

    def reset(self, kind="worker", user=None):
        self.client.force_authenticate(user=user or self.admin)
        pk = self.worker_profile.pk if kind == "worker" else self.bp.pk
        response = self.client.post(reverse(f"admin-{kind}-reset-password", args=[pk]))
        self.client.force_authenticate(user=None)
        return response

    def login(self, phone, password):
        r = self.client.post(reverse("auth-login"), {"phone": phone, "password": password})
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def bearer(self, access):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

    def test_admin_gets_a_readable_temporary_password_once(self):
        r = self.reset("business")
        self.assertEqual(r.status_code, 200)
        password = r.data["temporary_password"]
        self.assertEqual(len(password), TEMP_LENGTH)
        self.assertTrue(set(password) <= set(TEMP_ALPHABET))
        self.biz_user.refresh_from_db()
        self.assertTrue(self.biz_user.check_password(password))
        self.assertTrue(self.biz_user.must_change_password)
        event = AuditEvent.objects.get(action="password_reset_by_admin")
        self.assertEqual((event.actor, event.object_id), (self.admin, str(self.biz_user.pk)))
        self.assertNotIn(password, str(event.details))

    def test_only_admins_and_only_workers_or_businesses(self):
        self.assertEqual(self.reset(user=self.biz_user).status_code, 403)
        self.assertEqual(self.reset(user=self.worker).status_code, 403)
        self.assertEqual(self.client.post(reverse("admin-worker-reset-password", args=[self.worker_profile.pk])).status_code, 401)
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.post(reverse("admin-worker-reset-password", args=[999999])).status_code, 404)
        User.objects.filter(pk=self.worker.pk).update(is_active=False)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.reset().status_code, 400)
        self.assertFalse(AuditEvent.objects.filter(action="password_reset_by_admin").exists())

    def test_reset_ends_sessions_and_push(self):
        old = self.login("0599950003", "P@ss1234")
        DeviceToken.objects.create(user=self.worker, token="phone")
        self.reset()
        self.assertFalse(DeviceToken.objects.filter(user=self.worker).exists())
        self.assertEqual(self.client.post(reverse("auth-token-refresh"), {"refresh": old["refresh"]}).status_code, 401)
        # The old access token is refused at once (accounts.sessions): the session that may have been someone
        # else's cannot even choose the new password.
        self.bearer(old["access"])
        self.assertEqual(self.client.get(reverse("job-list")).status_code, 401)
        self.assertEqual(self.client.post(reverse("auth-change-password"), {}).status_code, 401)

    def test_flagged_user_can_only_choose_a_new_password(self):
        password = self.reset().data["temporary_password"]
        tokens = self.login("0599950003", password)
        self.bearer(tokens["access"])
        me = self.client.get(reverse("auth-me"))
        self.assertEqual(me.status_code, 200)
        self.assertTrue(me.data["must_change_password"])
        for url in (reverse("job-list"), reverse("notification-list"), reverse("worker-profile")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 403, url)
            self.assertEqual(r.data["error"], "password_change_required")
            self.assertIn("كلمة مرور جديدة", r.data["detail"])
        # Push registration still works.
        self.assertEqual(self.client.post(reverse("notification-devices"), {"token": "t"}, format="json").status_code, 201)

        # Wrong current password, same password, weak password: refused, still flagged.
        change = reverse("auth-change-password")
        self.assertIn("current_password", self.client.post(change, {"current_password": "nope", "new_password": NEW_PASSWORD}).data["fields"])
        self.assertIn("new_password", self.client.post(change, {"current_password": password, "new_password": password}).data["fields"])
        self.assertIn("new_password", self.client.post(change, {"current_password": password, "new_password": "123"}).data["fields"])
        self.worker.refresh_from_db()
        self.assertTrue(self.worker.must_change_password)

        r = self.client.post(change, {"current_password": password, "new_password": NEW_PASSWORD})
        self.assertEqual(r.status_code, 200, r.data)
        self.worker.refresh_from_db()
        self.assertFalse(self.worker.must_change_password)
        self.assertTrue(self.worker.check_password(NEW_PASSWORD))
        self.assertEqual(self.client.get(reverse("job-list")).status_code, 200)
        event = AuditEvent.objects.get(action="password_changed")
        self.assertEqual((event.actor, event.details), (self.worker, {"forced": True}))
        self.assertNotIn(NEW_PASSWORD, str(event.details))

        # The temporary password no longer signs in; the new one does.
        self.client.credentials()
        self.assertEqual(self.client.post(reverse("auth-login"), {"phone": "0599950003", "password": password}).status_code, 401)
        self.login("0599950003", NEW_PASSWORD)

    def test_unflagged_users_are_not_affected(self):
        self.client.force_authenticate(user=self.biz_user)
        self.assertEqual(self.client.get(reverse("job-list")).status_code, 200)
        self.assertFalse(self.client.get(reverse("auth-me")).data["must_change_password"])

    def test_change_password_needs_sign_in(self):
        r = self.client.post(reverse("auth-change-password"), {"current_password": "x", "new_password": NEW_PASSWORD})
        self.assertEqual(r.status_code, 401)
