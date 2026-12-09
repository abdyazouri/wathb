"""The admin API: admins only; the summary and deliveries never show the webhook URL or key; masked phones; the test
SMS only to the admin's own phone; the preview sends nothing; «ربط الويب هوك» builds the URL on the server; the
health flag; the alerts at most every six hours and once a day."""
import datetime
import json
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role, User
from notifications.models import Notification, NotificationType
from sms import monitor, outbox
from sms.models import SmsAccount, SmsMessage, SmsPurpose, SmsState
from sms.tests.helpers import DLR_KEY, ON, TOKEN, FakeHotSMS, FakeResponse, ok, sent

SAVED_URL = (f"https://wathb.example.org/hooks/hotsms/dlr/?key={DLR_KEY}&rid={{request_id}}&mid={{message_id}}"
             "&to={mobile}&st={status_code}&s={status}&t={dlr_time}")


def account(credits=500, state="active"):
    return {"GET /credits": ok({"credits": credits}),
            "GET /webhooks/dlr": ok({"url": SAVED_URL, "state": state, "attempts": {"failed": 0}})}


@override_settings(**ON)
class AdminApiTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("0599000001", "admin-pass-1", role=Role.ADMIN, is_verified=True)
        self.worker = User.objects.create_user("0599000002", "worker-pass-1", role=Role.WORKER, is_verified=True)

    def auth(self, user=None):
        token = RefreshToken.for_user(user or self.admin).access_token
        return {"HTTP_AUTHORIZATION": f"Bearer {token}"}

    def call(self, method, path, answers=None, data=None, user=None):
        fake = FakeHotSMS(answers)
        with mock.patch("sms.hotsms.requests.request", side_effect=fake):
            fn = getattr(self.client, method)
            kwargs = {"data": json.dumps(data), "content_type": "application/json"} if data is not None else {}
            response = fn(f"/api/v1/admin/sms/{path}", **kwargs, **self.auth(user))
        return response, fake

    def test_admins_only(self):
        for method, path in (("get", "summary/"), ("get", "messages/"), ("post", "test/"), ("post", "preview/"),
                             ("post", "webhook/connect/"), ("get", "webhook/deliveries/")):
            self.assertEqual(self.call(method, path, user=self.worker)[0].status_code, 403, path)
            self.assertEqual(getattr(self.client, method)(f"/api/v1/admin/sms/{path}").status_code, 401, path)

    def test_summary_never_shows_the_url_or_key(self):
        SmsMessage.objects.create(phone="+970599000003", purpose=SmsPurpose.TEST, body="x", dedupe_key="s1",
                                  state=SmsState.SENT, delivery_status="DELIVERED")
        response, fake = self.call("get", "summary/", account(credits=150, state="paused"))
        self.assertEqual(response.status_code, 200)
        text = response.content.decode()
        for secret in (DLR_KEY, "hooks/hotsms", TOKEN):
            self.assertNotIn(secret, text)
        d = response.data
        self.assertTrue(d["enabled"])
        self.assertEqual((d["account"]["credits"], d["account"]["credits_low"], d["account"]["webhook_state"]),
                         ("150", True, "paused"))
        sent_count = next(s["count"] for s in d["last_7_days"]["states"] if s["state"] == "SENT")
        delivered = next(s["count"] for s in d["last_7_days"]["deliveries"] if s["status"] == "DELIVERED")
        self.assertEqual((sent_count, delivered), (1, 1))

    def test_messages_masked(self):
        outbox.queue("+970599123456", SmsPurpose.TEST, "x", "m1")
        rows = self.call("get", "messages/")[0].data
        self.assertEqual(rows[0]["phone"], "+97059•••••56")
        self.assertNotIn("+970599123456", json.dumps(rows))

    def test_test_sms_only_to_the_admins_own_phone(self):
        response, fake = self.call("post", "test/", {"POST /messages/send": sent()}, data={"to": "0599999999"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["ok"])
        self.assertEqual(fake.calls[0]["json"]["mobile"], self.admin.phone.lstrip("+"))
        self.assertLessEqual(len(fake.calls[0]["json"]["message"]), 70)
        m = SmsMessage.objects.get()
        self.assertEqual((m.purpose, m.state, m.user), (SmsPurpose.TEST, SmsState.SENT, self.admin))
        self.assertEqual(self.call("post", "test/")[0].status_code, 429)  # one a minute

    @override_settings(SMS_SENDING_ENABLED=False)
    def test_test_sms_says_why_when_off(self):
        response, fake = self.call("post", "test/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("SMS_SENDING_ENABLED", response.data["detail"])
        self.assertEqual(fake.calls, [])

    def test_preview_sends_nothing(self):
        summary = ok({"routing": {"network": "jawwal"}, "segments": 1, "cost": 1, "can_send": True})
        response, fake = self.call("post", "preview/", {"POST /messages/send/summary": summary},
                                   data={"text": "مرحبا"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual((response.data["segments"], response.data["cost"], response.data["can_send"]), (1, 1, True))
        self.assertEqual(fake.paths(), ["POST /messages/send/summary"])
        self.assertEqual(SmsMessage.objects.count(), 0)

    def test_connect_webhook_builds_the_url_on_the_server(self):
        answers = {"PUT /webhooks/dlr": ok({"url": SAVED_URL, "state": "active"}),
                   "POST /webhooks/dlr/test": ok({}), **account()}
        response, fake = self.call("post", "webhook/connect/", answers, data={"url": "https://evil.example/"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(fake.paths()[:2], ["PUT /webhooks/dlr", "POST /webhooks/dlr/test"])
        self.assertEqual(fake.calls[0]["json"]["url"], SAVED_URL)
        self.assertNotIn(DLR_KEY, response.content.decode())

    @override_settings(PUBLIC_BASE_URL="http://wathb.example.org")
    def test_connect_needs_https(self):
        response, fake = self.call("post", "webhook/connect/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(fake.calls, [])

    def test_deliveries_masked(self):
        rows = {"deliveries": [{"url": SAVED_URL.replace("{request_id}", "abc"), "status": 200,
                                "note": f"GET {SAVED_URL}", "mobile": "970599123456"}]}
        response, fake = self.call("get", "webhook/deliveries/", {"GET /webhooks/dlr/deliveries": ok(rows)})
        self.assertEqual(fake.calls[0]["params"], {"limit": 20})
        text = response.content.decode()
        self.assertNotIn(DLR_KEY, text)
        self.assertNotIn("970599123456", text)
        self.assertEqual(response.data["deliveries"][0]["url"], "https://wathb.example.org/hooks/hotsms/dlr/?…")

    def test_resend_a_failed_message_creates_a_new_one_each_time(self):
        from audit.models import AuditEvent
        old = SmsMessage.objects.create(phone="+970599000003", purpose=SmsPurpose.WAGE_REMINDER_WORKER, body="نص",
                                        dedupe_key="old", state=SmsState.FAILED, request_id="")
        answers = {"POST /messages/send": [sent("1111111111111111"), sent("2222222222222222")]}
        first, fake = self.call("post", f"messages/{old.pk}/resend/", answers, data={})
        self.assertEqual(first.status_code, 201, first.data)
        second, _ = self.call("post", f"messages/{old.pk}/resend/", {"POST /messages/send": sent("3333333333333333")},
                              data={})
        self.assertEqual(second.status_code, 201)
        news = SmsMessage.objects.filter(resend_of=old).order_by("pk")
        self.assertEqual(len(news), 2)
        self.assertEqual([m.request_id for m in news], ["1111111111111111", "3333333333333333"])
        self.assertTrue(all(m.body == "نص" and m.state == SmsState.SENT for m in news))
        self.assertEqual(first.data["resend_of"], old.pk)
        old.refresh_from_db()
        self.assertEqual((old.state, old.request_id), (SmsState.FAILED, ""))
        self.assertEqual(AuditEvent.objects.filter(action="sms_resent").count(), 2)

    def test_resend_unknown_warns_that_it_may_arrive_twice(self):
        old = SmsMessage.objects.create(phone="+970599000003", purpose=SmsPurpose.TEST, body="نص", dedupe_key="u",
                                        state=SmsState.UNKNOWN, request_id="abcdabcdabcdabcd")
        r, fake = self.call("post", f"messages/{old.pk}/resend/", data={})
        self.assertEqual((r.status_code, r.data["error"]), (409, "may_arrive_twice"))
        self.assertIn("قد تصل مرتين", r.data["detail"])
        self.assertEqual(fake.calls, [])
        r, fake = self.call("post", f"messages/{old.pk}/resend/", {"POST /messages/send": sent("9999999999999999")},
                            data={"confirm_unknown": True})
        self.assertEqual(r.status_code, 201)
        self.assertNotEqual(SmsMessage.objects.get(resend_of=old).request_id, old.request_id)

    def test_no_resend_for_sent_messages_codes_or_non_admins(self):
        ok_msg = SmsMessage.objects.create(phone="+970599000003", purpose=SmsPurpose.TEST, body="x", dedupe_key="s",
                                           state=SmsState.SENT)
        code = SmsMessage.objects.create(phone="+970599000003", purpose=SmsPurpose.PHONE_CODE, body="رمز تأكيد رقمك في تطبيق وثب: ••••••",
                                         dedupe_key="c", state=SmsState.FAILED)
        for m in (ok_msg, code):
            self.assertEqual(self.call("post", f"messages/{m.pk}/resend/", data={})[0].status_code, 400)
        self.assertEqual(self.call("post", f"messages/{code.pk}/resend/", data={}, user=self.worker)[0].status_code,
                         403)
        rows = self.call("get", "messages/")[0].data
        self.assertEqual({r["id"]: r["can_resend"] for r in rows}, {ok_msg.pk: False, code.pk: False})

    def test_hotsms_unreachable_is_a_sentence(self):
        import requests
        response, _ = self.call("get", "webhook/deliveries/",
                                {"GET /webhooks/dlr/deliveries": requests.exceptions.ReadTimeout()})
        self.assertEqual(response.status_code, 502)
        self.assertIn("HotSMS", response.data["detail"])


class HealthTests(TestCase):
    def test_sms_flag_never_the_token(self):
        with override_settings(**ON):
            r = self.client.get("/api/v1/health/")
        self.assertIs(r.json()["sms"], True)
        self.assertNotIn(TOKEN, r.content.decode())
        with override_settings(**{**ON, "HOTSMS_API_TOKEN": ""}):
            self.assertIs(self.client.get("/api/v1/health/").json()["sms"], False)
        self.assertIs(self.client.get("/api/v1/health/").json()["sms"], False)


@override_settings(**ON)
class MonitorTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("0599000001", "admin-pass-1", role=Role.ADMIN, is_verified=True)

    def check(self, answers, now):
        fake = FakeHotSMS(answers)
        with mock.patch("sms.hotsms.requests.request", side_effect=fake):
            monitor.check_due(now)
        return fake

    def alerts(self):
        return Notification.objects.filter(recipient=self.admin, notification_type=NotificationType.SMS_ALERT)

    def test_every_six_hours_and_one_alert_a_day(self):
        start = datetime.datetime(2026, 12, 9, 8, 0, tzinfo=monitor.GAZA)
        self.assertEqual(len(self.check(account(credits=150), start).calls), 2)
        self.assertEqual(self.check({}, start + datetime.timedelta(hours=5)).calls, [])  # not before six hours
        self.assertEqual(self.alerts().count(), 1)
        self.assertIn("١٥٠", self.alerts().first().body)
        self.assertEqual(len(self.check(account(credits=120), start + datetime.timedelta(hours=6, minutes=1)).calls), 2)
        self.assertEqual(self.alerts().count(), 1)  # the same day
        self.check(account(credits=100), start + datetime.timedelta(days=1))
        self.assertEqual(self.alerts().count(), 2)  # a new day

    def test_webhook_paused_or_disabled(self):
        now = timezone.now()
        self.check(account(state="disabled"), now)
        note = self.alerts().get()
        self.assertIn("ربط الويب هوك", note.body)
        self.assertEqual(note.title, "تنبيه الرسائل النصية")

    def test_all_well_no_alert(self):
        self.check(account(), timezone.now())
        self.assertEqual(self.alerts().count(), 0)
        a = SmsAccount.get()
        self.assertEqual((a.credits, a.webhook_state, a.check_error), ("500", "active", ""))

    def test_unreachable_is_kept_as_a_sentence(self):
        bad = FakeResponse(401, {"status": False, "code": 1004, "message": "x", "data": {}})
        self.check({"GET /credits": bad, "GET /webhooks/dlr": bad}, timezone.now())
        self.assertIn("HOTSMS_API_TOKEN", SmsAccount.get().check_error)
        self.assertEqual(self.alerts().count(), 0)

    @override_settings(HOTSMS_API_TOKEN="")
    def test_nothing_without_a_token(self):
        self.assertIsNone(monitor.check_due())
