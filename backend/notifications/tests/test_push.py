"""Push notifications: device tokens (register, refresh, sign-out, account deletion), the lock-screen
safe message, and sending that never slows down or breaks the request."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.deletion import delete_account
from accounts.models import Role, User
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_c5_cancel import make_business, make_worker
from notifications import push
from notifications.models import DeviceToken, Notification, NotificationType

PASSWORD = "Test-Pass-123"


def fake_credentials():
    return mock.Mock(project_id="wathb-test", valid=True, token="access")


class PushStateMixin:
    def setUp(self):
        super().setUp()
        push._state.update(loaded=False, credentials=None)
        self.addCleanup(push._state.update, loaded=False, credentials=None)

    def with_credentials(self):
        push._state.update(loaded=True, credentials=fake_credentials())


class DeviceTokenEndpointTests(PushStateMixin, APITestCase):
    url = reverse("notification-devices")

    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599900001")
        self.client.force_authenticate(user=self.worker)

    def test_register_then_refresh(self):
        r = self.client.post(self.url, {"token": "tok-1", "platform": "android"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED)
        r = self.client.post(self.url, {"token": "tok-1", "platform": "ANDROID"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        self.assertEqual(list(DeviceToken.objects.values_list("user", "token", "platform")),
                         [(self.worker.pk, "tok-1", "ANDROID")])

    def test_token_moves_to_whoever_signs_in_on_the_device(self):
        self.client.post(self.url, {"token": "shared"}, format="json")
        biz_user, _ = make_business("+970599900002")
        self.client.force_authenticate(user=biz_user)
        self.client.post(self.url, {"token": "shared"}, format="json")
        self.assertEqual(DeviceToken.objects.get(token="shared").user, biz_user)

    def test_invalid_input(self):
        for body in ({}, {"token": ""}, {"token": "x" * 513}, {"token": "t", "platform": "WEB"}):
            self.assertEqual(self.client.post(self.url, body, format="json").status_code, 400, body)
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.post(self.url, {"token": "t"}, format="json").status_code, 401)
        self.assertFalse(DeviceToken.objects.exists())

    def test_delete_removes_only_own_token(self):
        other = make_worker("+970599900003")
        DeviceToken.objects.create(user=self.worker, token="mine")
        DeviceToken.objects.create(user=other, token="theirs")
        self.assertEqual(self.client.delete(self.url, {"token": "theirs"}, format="json").status_code, 204)
        self.assertEqual(self.client.delete(self.url, {"token": "mine"}, format="json").status_code, 204)
        self.assertEqual(list(DeviceToken.objects.values_list("token", flat=True)), ["theirs"])


class SignOutAndDeletionTests(PushStateMixin, APITestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.worker = make_worker("+970599900011")
        self.worker.set_password(PASSWORD)
        self.worker.save()
        DeviceToken.objects.create(user=self.worker, token="phone")
        DeviceToken.objects.create(user=self.worker, token="tablet")
        DeviceToken.objects.create(user=make_worker("+970599900012"), token="someone-else")

    def refresh_token(self):
        r = self.client.post(reverse("auth-login"), {"phone": "0599900011", "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.data)
        return r.data["refresh"]

    def tokens(self):
        return sorted(DeviceToken.objects.values_list("token", flat=True))

    def test_sign_out_removes_this_device_token(self):
        r = self.client.post(reverse("auth-logout"), {"refresh": self.refresh_token(), "device_token": "phone"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.tokens(), ["someone-else", "tablet"])

    def test_sign_out_from_an_older_app_removes_all_the_users_tokens(self):
        r = self.client.post(reverse("auth-logout"), {"refresh": self.refresh_token()})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.tokens(), ["someone-else"])

    def test_invalid_sign_out_changes_nothing(self):
        r = self.client.post(reverse("auth-logout"), {"refresh": "not-a-token", "device_token": "phone"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(len(self.tokens()), 3)

    def test_account_deletion_removes_every_token(self):
        self.assertEqual(delete_account(self.worker), [])
        self.assertEqual(self.tokens(), ["someone-else"])


class LockScreenMessageTests(TestCase):
    def note(self, title, related_model="WageObligation"):
        return Notification(recipient_id=1, notification_type="PAYMENT_DECLARED", title=title,
                            body="حُوِّل أجرك 250.00 ₪ إلى محفظتك", related_model=related_model, related_id="abc")

    def test_no_names_amounts_or_job_titles(self):
        self.assertEqual(push.build_message(self.note("وصلك أجرك: 250.00 ₪"))["title"], "وصلك أجرك")
        self.assertEqual(push.lock_screen_title("اختارك صاحب العمل: مساعد مطبخ"), "اختارك صاحب العمل")
        self.assertEqual(push.lock_screen_title("تم التحقق من دفع أجرك"), "تم التحقق من دفع أجرك")
        # Reminder titles are fixed text and stay whole.
        self.assertEqual(push.lock_screen_title("تذكير: أجر لم يُدفع بعد"), "تذكير: أجر لم يُدفع بعد")

    def test_fixed_body_and_routing_data(self):
        message = push.build_message(self.note("وصلك أجرك: 250.00 ₪"))
        self.assertEqual(message["body"], "افتح وَثْب لتفاصيل الأجر.")
        self.assertFalse(any(ch.isdigit() for ch in message["title"] + message["body"]))
        self.assertEqual(message["data"]["related_model"], "WageObligation")
        self.assertEqual(message["data"]["related_id"], "abc")
        self.assertTrue(all(isinstance(v, str) for v in message["data"].values()))
        self.assertEqual(push.build_message(self.note("x", related_model=""))["body"], push.DEFAULT_BODY)


class PushOnNewNotificationTests(PushStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599900021")
        DeviceToken.objects.create(user=self.worker, token="device-1")

    def create_notification(self, **extra):
        with self.captureOnCommitCallbacks(execute=True):
            return Notification.objects.create(recipient=self.worker, notification_type=NotificationType.WAGE_DUE,
                                               title="أجر مستحق: 100 ₪", body="...", related_model="WageObligation",
                                               related_id="1", **extra)

    def test_every_new_notification_is_queued_for_push(self):
        self.with_credentials()
        with mock.patch("notifications.push._submit") as submit:
            note = self.create_notification()
        submit.assert_called_once()
        _, tokens, message = submit.call_args.args
        self.assertEqual(tokens, ["device-1"])
        self.assertEqual(message["title"], "أجر مستحق")
        self.assertEqual(message["data"]["notification_id"], str(note.pk))
        # Marking it read is not a new notification.
        with mock.patch("notifications.push._submit") as submit, self.captureOnCommitCallbacks(execute=True):
            note.is_read = True
            note.save()
        submit.assert_not_called()

    def test_without_credentials_nothing_is_sent_and_it_is_logged(self):
        with mock.patch.dict("os.environ", {}, clear=True), mock.patch("notifications.push._submit") as submit, \
                self.assertLogs("notifications.push", level="INFO") as logs:
            self.create_notification()
        submit.assert_not_called()
        self.assertTrue(any("GOOGLE_APPLICATION_CREDENTIALS is not set" in line for line in logs.output))
        self.assertFalse(push.is_configured())

    def test_unreadable_credentials_disable_push(self):
        with mock.patch.dict("os.environ", {"GOOGLE_APPLICATION_CREDENTIALS": "/nonexistent/firebase.json"}), \
                self.assertLogs("notifications.push", level="WARNING"):
            self.assertIsNone(push.credentials())

    def test_no_push_to_inactive_users_or_users_without_devices(self):
        self.with_credentials()
        User.objects.filter(pk=self.worker.pk).update(is_active=False)
        self.worker.refresh_from_db()
        with mock.patch("notifications.push._submit") as submit:
            self.create_notification()
        submit.assert_not_called()
        User.objects.filter(pk=self.worker.pk).update(is_active=True)
        self.worker.refresh_from_db()
        DeviceToken.objects.all().delete()
        with mock.patch("notifications.push._submit") as submit:
            self.create_notification()
        submit.assert_not_called()


class SendingTests(PushStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        worker = make_worker("+970599900031")
        DeviceToken.objects.create(user=worker, token="good")
        DeviceToken.objects.create(user=worker, token="gone")
        self.message = {"title": "t", "body": "b", "data": {"related_model": "", "related_id": ""}}
        patcher = mock.patch("notifications.push._access_token", return_value="access")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sends_with_a_short_timeout_and_forgets_unknown_tokens(self):
        def reply(url, json, headers, timeout):
            self.assertEqual(timeout, push.TIMEOUT)
            self.assertEqual(json["message"]["android"]["notification"]["channel_id"], push.ANDROID_CHANNEL)
            gone = json["message"]["token"] == "gone"
            return mock.Mock(status_code=404 if gone else 200, text='{"error": {"status": "NOT_FOUND"}}')
        with mock.patch("requests.post", side_effect=reply) as post:
            push._send_all(fake_credentials(), ["good", "gone"], self.message)
        self.assertEqual(post.call_count, 2)
        self.assertIn("/projects/wathb-test/messages:send", post.call_args.args[0])
        self.assertEqual(list(DeviceToken.objects.values_list("token", flat=True)), ["good"])

    def test_network_failures_are_only_logged(self):
        import requests
        with mock.patch("requests.post", side_effect=requests.Timeout()), \
                self.assertLogs("notifications.push", level="WARNING") as logs:
            push._send_all(fake_credentials(), ["good"], self.message)
        self.assertIn("Timeout", logs.output[0])
        self.assertEqual(DeviceToken.objects.count(), 2)

    def test_a_failed_access_token_is_only_logged(self):
        with mock.patch("notifications.push._access_token", side_effect=RuntimeError("boom")), \
                mock.patch("requests.post") as post, self.assertLogs("notifications.push", level="WARNING"):
            push._send_all(fake_credentials(), ["good"], self.message)
        post.assert_not_called()


class PushNeverBreaksTheRequestTests(PushStateMixin, APITestCase):
    def test_request_succeeds_even_when_push_blows_up(self):
        admin = User.objects.create_user("+970599900041", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        biz_user, bp = make_business("+970599900042")
        DeviceToken.objects.create(user=biz_user, token="device")
        self.client.force_authenticate(user=admin)
        with mock.patch("notifications.push.credentials", side_effect=RuntimeError("boom")), \
                self.assertLogs("notifications.push", level="WARNING"), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(reverse("admin-business-jobs", args=[bp.pk]), job_body(), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(Notification.objects.filter(recipient=biz_user).exists())


class HealthShowsPushTests(PushStateMixin, TestCase):
    def test_health_reports_whether_push_credentials_loaded(self):
        with mock.patch.dict("os.environ", {}, clear=True), self.assertLogs("notifications.push", level="WARNING"):
            self.assertEqual(self.client.get("/api/v1/health/").json()["push"], "off")
        self.with_credentials()
        data = self.client.get("/api/v1/health/").json()
        self.assertEqual(data["push"], "ok")
        self.assertNotIn("wathb-test", str(data))
