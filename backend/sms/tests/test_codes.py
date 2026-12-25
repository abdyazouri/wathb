"""Phone codes: send and verify, expiry, wrong attempts, the cooldown and every limit, a new code cancelling the old
one, the phone_token (single use, expiry), password reset (the same generic answer, no SMS to unknown, test or admin
numbers, refresh tokens blacklisted), registration with and without a token under both flags, «تأكيد رقمي», the
app/config flags, the demo forcing them off, and the code never stored, logged or audited."""
import datetime
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from audit.models import AuditEvent
from notifications.models import Notification, NotificationType
from sms import codes
from accounts.utils import normalize_phone
from sms.models import CodePurpose, PhoneCode, SmsMessage, SmsPurpose, SmsState
from sms.phone_api import REGISTERED
from sms.tests.helpers import ON, FakeHotSMS, FakeResponse, sent

OTP = {**ON, "SMS_OTP_ENABLED": True}
PHONE = "0599123456"
E164 = "+970599123456"
PASSWORD = "Strong-Pass-2026"
WRITTEN = ("٠٥٩٩١٢٣٤٥٦", "059 912 3456", "+970 59-912-3456")  # as people type them, or a contact gives them
REGISTERED_SIGN_UP = "لهذا الرقم حساب في وَثْب. ارجع إلى شاشة الدخول، وإن نسيت كلمة السر فاضغط «نسيت كلمة السر؟»."
REGISTERED_SIGN_UP_NO_CODES = "لهذا الرقم حساب في وَثْب. ارجع إلى شاشة الدخول."


def run_now(fn, pk, code, ip):
    """codes._executor.submit, synchronously (the thread would close the test's connection)."""
    try:
        codes._send(PhoneCode.objects.get(pk=pk), code, ip)
    except codes.CodeError:
        pass


def worker(phone=PHONE, test=False, password=PASSWORD):
    user = User.objects.create_user(phone, password, role=Role.WORKER, is_verified=True, consent_version=2,
                                    accepted_at=timezone.now())
    WorkerProfile.objects.create(user=user, full_name="سامي", is_test=test)
    return user


@override_settings(**OTP)
class CodeBase(TestCase):
    def setUp(self):
        self.fake = FakeHotSMS({"POST /messages/send": [sent(f"{i:016x}") for i in range(40)]})
        patcher = mock.patch("sms.hotsms.requests.request", side_effect=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        thread = mock.patch.object(codes._executor, "submit", side_effect=run_now)
        thread.start()
        self.addCleanup(thread.stop)
        self.now = timezone.now()

    def at(self, **delta):
        return mock.patch("django.utils.timezone.now", return_value=self.now + datetime.timedelta(**delta))

    def send(self, phone=PHONE, purpose=CodePurpose.REGISTER, ip="10.0.0.1", **delta):
        with self.at(**delta):
            return self.client.post("/api/v1/auth/phone/send-code/", {"phone": phone, "purpose": purpose},
                                    content_type="application/json", HTTP_X_FORWARDED_FOR=ip)

    def verify(self, code, phone=PHONE, purpose=CodePurpose.REGISTER, **delta):
        with self.at(**delta):
            return self.client.post("/api/v1/auth/phone/verify/", {"phone": phone, "purpose": purpose, "code": code},
                                    content_type="application/json")

    def last_code(self):
        texts = [c["json"]["message"] for c in self.fake.calls if c["path"] == "/messages/send"]
        return re.search(r"\b(\d{6})\b", texts[-1]).group(1)

    def sms_sent(self):
        return sum(1 for c in self.fake.calls if c["path"] == "/messages/send")


class SendAndVerifyTests(CodeBase):
    def test_send_then_verify(self):
        r = self.send()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["resend_after"], r.data["expires_in"]), (60, 600))
        call = self.fake.calls[0]["json"]
        code = self.last_code()
        self.assertEqual(call["mobile"], "970599123456")
        self.assertRegex(call["message"], r"^رمز التسجيل في تطبيق وثب: \d{6}\nلا تعطه لأحد\.$")
        self.assertLessEqual(len(call["message"]), 70)
        row = PhoneCode.objects.get()
        self.assertEqual((row.phone, row.purpose, row.ip_address), (E164, CodePurpose.REGISTER, "10.0.0.1"))
        self.assertNotIn(code, row.code_hash)
        self.assertEqual(row.code_hash, codes.code_hash(code, E164, CodePurpose.REGISTER))
        self.assertEqual(row.sms.state, SmsState.SENT)
        self.assertNotIn(code, row.sms.body)  # stored masked
        self.assertEqual(row.sms.body, "رمز التسجيل في تطبيق وثب: ••••••\nلا تعطه لأحد.")
        r = self.verify(code)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.data["phone_token"])
        self.assertEqual(r.data["expires_in"], 900)
        self.assertEqual(self.verify(code).data["error"], "no_code")  # used
        for event in AuditEvent.objects.filter(model_name="PhoneCode"):
            self.assertNotIn(code, str(event.details))
        self.assertEqual(set(AuditEvent.objects.values_list("action", flat=True)),
                         {"phone_code_sent", "phone_code_verified"})

    def test_arabic_digits_are_accepted(self):
        self.send()
        arabic = self.last_code().translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
        self.assertEqual(self.verify(arabic).status_code, 200)

    def test_expiry(self):
        self.send()
        r = self.verify(self.last_code(), minutes=10, seconds=1)
        self.assertEqual((r.status_code, r.data["error"]), (400, "expired"))
        self.assertIn("انتهت صلاحية الرمز", r.data["detail"])

    def test_five_wrong_attempts_kill_the_code(self):
        self.send()
        code = self.last_code()
        wrong = "000000" if code != "000000" else "111111"
        for left in (4, 3, 2, 1):
            r = self.verify(wrong)
            self.assertEqual(r.data["error"], "wrong")
        self.assertIn("محاولة واحدة", r.data["detail"])
        r = self.verify(wrong)
        self.assertEqual(r.data["error"], "locked")
        self.assertEqual(self.verify(code).data["error"], "locked")
        self.assertTrue(AuditEvent.objects.filter(action="phone_code_locked").exists())
        self.assertEqual(AuditEvent.objects.filter(action="phone_code_failed").count(), 5)

    def test_a_new_code_cancels_the_old_one(self):
        self.send()
        old = self.last_code()
        self.send(seconds=61)
        new = self.last_code()
        if old != new:
            self.assertEqual(self.verify(old, seconds=62).data["error"], "wrong")
        self.assertEqual(self.verify(new, seconds=63).status_code, 200)
        self.assertEqual(PhoneCode.objects.filter(cancelled_at__isnull=False).count(), 1)

    def test_the_cooldown(self):
        self.send()
        r = self.send(seconds=30)
        self.assertEqual((r.status_code, r.data["error"]), (429, "cooldown"))
        self.assertEqual(r.data["retry_after"], 30)
        self.assertEqual(self.send(seconds=61).status_code, 200)
        self.assertEqual(self.sms_sent(), 2)

    def test_three_an_hour_and_six_a_day_per_phone(self):
        for i in range(3):
            self.assertEqual(self.send(minutes=2 * i).status_code, 200)
        r = self.send(minutes=6)
        self.assertEqual((r.status_code, r.data["error"]), (429, "hourly"))
        self.assertEqual(self.send(minutes=61).status_code, 200)
        self.assertEqual(self.send(minutes=63).status_code, 200)
        self.assertEqual(self.send(minutes=65).status_code, 200)
        r = self.send(minutes=125)
        self.assertEqual((r.status_code, r.data["error"]), (429, "daily"))
        self.assertEqual(self.sms_sent(), 6)
        self.assertEqual(self.send(hours=24, minutes=1).status_code, 200)

    def test_ten_an_hour_per_ip(self):
        for i in range(10):
            self.assertEqual(self.send(phone=f"05991000{i:02d}").status_code, 200)
        r = self.send(phone="0599100099")
        self.assertEqual((r.status_code, r.data["error"]), (429, "ip"))
        self.assertEqual(self.send(phone="0599100099", ip="10.0.0.2").status_code, 200)

    def test_register_refuses_a_registered_phone(self):
        worker()
        r = self.send()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], REGISTERED)
        self.assertEqual(r.data, {"error": "phone", "detail": REGISTERED, "phone": [REGISTERED]})
        self.assertTrue(REGISTERED.startswith("لهذا الرقم حساب في وَثْب، لذلك لا نرسل رمزًا هنا."))
        self.assertEqual(self.sms_sent(), 0)
        self.assertFalse(PhoneCode.objects.exists())

    def test_register_verify_for_a_registered_phone_counts_no_attempt(self):
        self.send()
        code = self.last_code()
        worker()  # the number got an account meanwhile
        for attempt in (code, "000000"):
            r = self.verify(attempt)
            self.assertEqual(r.data, {"error": "phone", "detail": REGISTERED, "phone": [REGISTERED]})
            self.assertEqual(r.status_code, 400)
        row = PhoneCode.objects.get()
        self.assertEqual((row.wrong_attempts, row.consumed_at), (0, None))
        self.assertEqual(self.sms_sent(), 1)

    def test_sending_failure_is_a_clear_error(self):
        self.fake.answers["POST /messages/send"] = [FakeResponse(401, {"status": False, "code": 1004, "message": "x",
                                                                       "data": {}})]
        r = self.send()
        self.assertEqual((r.status_code, r.data["error"]), (502, "send_failed"))
        self.assertIn("تعذّر إرسال", r.data["detail"])
        self.assertEqual(SmsMessage.objects.get().state, SmsState.FAILED)

    def test_unsure_is_a_failure_and_never_retried(self):
        import requests
        self.fake.answers["POST /messages/send"] = [requests.exceptions.ReadTimeout()]
        self.assertEqual(self.send().status_code, 502)
        self.assertEqual(SmsMessage.objects.get().state, SmsState.UNKNOWN)
        from sms import outbox
        self.assertEqual(outbox.due().count(), 0)

    def test_not_reached_is_failed_not_retried_with_a_masked_text(self):
        from sms import outbox
        from sms.tests.test_outbox import refused
        self.fake.answers["POST /messages/send"] = [refused()]
        self.assertEqual(self.send().status_code, 502)
        self.assertEqual(SmsMessage.objects.get().state, SmsState.FAILED)
        self.assertEqual(outbox.due().count(), 0)

    def refused(self):
        return FakeResponse(401, {"status": False, "code": 1004, "message": "x", "data": {}})

    def test_a_certainly_failed_send_does_not_count_toward_the_phone_limits(self):
        from sms.tests.test_outbox import refused
        self.fake.answers["POST /messages/send"] = [self.refused(), refused(), self.refused(), self.refused(),
                                                    sent("1"), sent("2"), sent("3")]
        # Each failed attempt still holds the gap; spaced 4 minutes apart, the breaker's 3 minutes pass between them
        # (after the third failure, each one is the breaker's test request).
        for i in range(4):  # refused by HotSMS or never reached: no SMS can have gone out
            r = self.send(seconds=240 * i)
            self.assertEqual((r.status_code, r.data["error"]), (502, "send_failed"))
            self.assertEqual(r.data["retry_after"], 60)  # the gap holds after a failed send
        for i in range(3):
            self.assertEqual(self.send(seconds=960 + 61 * i).status_code, 200)
        r = self.send(seconds=960 + 61 * 3)
        self.assertEqual((r.status_code, r.data["error"]), (429, "hourly"))  # only the three that went out count

    def test_an_unknown_send_counts(self):
        import requests
        self.fake.answers["POST /messages/send"] = [requests.exceptions.ReadTimeout()]
        r = self.send()
        self.assertEqual((r.status_code, r.data["error"]), (502, "send_failed"))
        self.assertEqual(r.data["retry_after"], 60)
        r = self.send(seconds=5)
        self.assertEqual((r.status_code, r.data["error"]), (429, "cooldown"))

    def test_the_ip_limit_counts_failed_sends_too(self):
        from sms import breaker
        self.fake.answers["POST /messages/send"] = [self.refused() for _ in range(10)]
        for i in range(10):  # ten numbers from one address; the breaker is not the topic here (test_breaker)
            breaker.reset()
            self.assertEqual(self.send(phone=f"05991234{i:02d}", seconds=i).status_code, 502)
        breaker.reset()
        r = self.send(phone="0599123499", seconds=11)
        self.assertEqual((r.status_code, r.data["error"]), (429, "ip"))

    def test_a_test_account_code_does_not_count(self):
        from sms.models import PhoneCode as PC
        row = codes.issue(E164, CodePurpose.VERIFY_PHONE, send=False)
        msg = SmsMessage.objects.create(phone=E164, purpose=SmsPurpose.PHONE_CODE, body="x", dedupe_key="t",
                                        state=SmsState.SKIPPED_TEST)
        PC.objects.filter(pk=row.pk).update(sms=msg)
        self.assertEqual(codes.counted(PC.objects.filter(phone=E164)).count(), 0)
        silent = codes.issue(E164, CodePurpose.RESET_PASSWORD, send=False)  # no SMS at all: counts
        self.assertEqual(list(codes.counted(PC.objects.filter(phone=E164))), [silent])

    @override_settings(SMS_OTP_ENABLED=False)
    def test_off_answers_503(self):
        for path, body in (("phone/send-code/", {"phone": PHONE, "purpose": "REGISTER"}),
                           ("phone/verify/", {"phone": PHONE, "purpose": "REGISTER", "code": "123456"}),
                           ("password/reset/", {"phone": PHONE, "phone_token": "x", "new_password": PASSWORD})):
            r = self.client.post(f"/api/v1/auth/{path}", body, content_type="application/json")
            self.assertEqual(r.status_code, 503, path)
            self.assertEqual(r.data["detail"], "التحقق برسالة نصية غير متاح الآن.")

    def test_the_code_is_never_logged(self):
        with self.assertLogs("sms", level="INFO") as logs:
            self.send()
        self.assertNotIn(self.last_code(), "\n".join(logs.output))


@override_settings(SMS_OTP_HOURLY_CAP=3, SMS_OTP_DAILY_CAP=5)
class GlobalCapTests(CodeBase):
    """All codes across all phones: a rolling hour and day, counted like the per-phone limits."""

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("0599000222", PASSWORD, role=Role.ADMIN, is_verified=True)

    def alerts(self):
        return Notification.objects.filter(recipient=self.admin, notification_type=NotificationType.SMS_ALERT)

    def test_the_hourly_cap(self):
        for i in range(3):
            self.assertEqual(self.send(phone=f"05991000{i:02d}", ip=f"10.0.1.{i}").status_code, 200)
        calls = self.sms_sent()
        r = self.send(phone="0599100099", ip="10.0.1.99")
        self.assertEqual((r.status_code, r.data["error"]), (503, "busy"))
        self.assertEqual(r.data["detail"], "الخدمة مشغولة الآن، جرّب بعد قليل.")
        self.assertEqual(self.sms_sent(), calls)  # HotSMS not called
        self.assertEqual(PhoneCode.objects.count(), 3)  # nothing written
        self.assertEqual(self.send(phone="0599100099", ip="10.0.1.99", minutes=61).status_code, 200)

    def test_the_daily_cap(self):
        for i in range(5):
            self.assertEqual(self.send(phone=f"05991000{i:02d}", ip=f"10.0.1.{i}", minutes=61 * i).status_code, 200)
        r = self.send(phone="0599100099", ip="10.0.1.99", minutes=61 * 5)
        self.assertEqual((r.status_code, r.data["error"]), (503, "busy"))
        self.assertEqual(self.send(phone="0599100099", ip="10.0.1.99", hours=24, minutes=1).status_code, 200)

    def test_what_counts(self):
        import requests
        self.fake.answers["POST /messages/send"] = [self.refused_answer(), requests.exceptions.ReadTimeout(),
                                                    sent("1"), sent("2"), sent("3")]
        self.assertEqual(self.send(phone="0599100001", ip="10.0.2.1").status_code, 502)  # refused: does not count
        self.assertEqual(self.send(phone="0599100002", ip="10.0.2.2").status_code, 502)  # UNKNOWN: counts
        codes.issue("+970599100003", CodePurpose.RESET_PASSWORD, send=False)  # silent, no SMS: does not count
        self.assertEqual(codes.global_usage()["last_hour"], 1)
        self.assertEqual(self.send(phone="0599100004", ip="10.0.2.4").status_code, 200)
        self.assertEqual(self.send(phone="0599100005", ip="10.0.2.5").status_code, 200)
        self.assertEqual(self.send(phone="0599100006", ip="10.0.2.6").data["error"], "busy")

    def refused_answer(self):
        return FakeResponse(401, {"status": False, "code": 1004, "message": "x", "data": {}})

    def test_reset_and_my_number_answer_busy_too(self):
        for i in range(3):
            self.send(phone=f"05991000{i:02d}", ip=f"10.0.1.{i}")
        worker("0599000777")
        r = self.send(phone="0599000777", purpose=CodePurpose.RESET_PASSWORD, ip="10.0.3.1")
        self.assertEqual((r.status_code, r.data["error"]), (503, "busy"))
        self.assertEqual(self.sms_sent(), 3)

    def test_the_admins_are_told_once_a_day(self):
        for i in range(3):
            self.send(phone=f"05991000{i:02d}", ip=f"10.0.1.{i}")
        for i in range(3):
            self.send(phone=f"05991001{i:02d}", ip=f"10.0.4.{i}", seconds=i)
        self.assertEqual(self.alerts().count(), 1)
        self.assertIn("بلغت رموز التحقق الحد", self.alerts().get().body)
        for i in range(3):
            self.send(phone=f"05991002{i:02d}", ip=f"10.0.5.{i}", hours=24, minutes=i)
        self.send(phone="0599100299", ip="10.0.5.99", hours=24, minutes=10)
        self.assertEqual(self.alerts().count(), 2)  # a new day

    def test_the_admin_summary_shows_the_counts(self):
        self.send()
        token = RefreshToken.for_user(self.admin).access_token
        with mock.patch("sms.hotsms.requests.request", side_effect=FakeHotSMS({
                "GET /credits": FakeResponse(200, {"status": True, "code": 1001, "message": "", "data": {"credits": 9}}),
                "GET /webhooks/dlr": FakeResponse(200, {"status": True, "code": 1001, "message": "",
                                                        "data": {"state": "active"}})})):
            d = self.client.get("/api/v1/admin/sms/summary/", HTTP_AUTHORIZATION=f"Bearer {token}").data
        self.assertEqual(d["phone_codes"], {"last_hour": 1, "last_24h": 1, "hourly_cap": 3, "daily_cap": 5})


class TokenTests(CodeBase):
    def token(self, purpose=CodePurpose.REGISTER):
        self.send(purpose=purpose)
        return self.verify(self.last_code(), purpose=purpose).data["phone_token"]

    def test_single_use(self):
        token = self.token()
        codes.check_token(token, E164, CodePurpose.REGISTER, consume=True)
        with self.assertRaises(codes.CodeError):
            codes.check_token(token, E164, CodePurpose.REGISTER, consume=True)

    def test_expiry_and_binding(self):
        token = self.token()
        with self.assertRaises(codes.CodeError):
            codes.check_token(token, "+970599000000", CodePurpose.REGISTER)
        with self.assertRaises(codes.CodeError):
            codes.check_token(token, E164, CodePurpose.RESET_PASSWORD)
        with mock.patch.object(codes, "TOKEN_AGE", -1):
            with self.assertRaises(codes.CodeError):
                codes.check_token(token, E164, CodePurpose.REGISTER)
        codes.check_token(token, E164, CodePurpose.REGISTER)  # still good within 15 minutes


class ResetTests(CodeBase):
    def reset_request(self, phone=PHONE, **delta):
        r = self.send(phone=phone, purpose=CodePurpose.RESET_PASSWORD, **delta)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["detail"], "إذا كان الرقم مسجلاً سيصله رمز.")
        return r

    def test_same_generic_answer_and_no_sms_for_unknown_test_and_admin_numbers(self):
        worker("0599000111", test=True)
        User.objects.create_user("0599000222", PASSWORD, role=Role.ADMIN, is_verified=True)
        observer = User.objects.create_user("0599000333", PASSWORD, role=Role.OBSERVER, is_verified=True) \
            if hasattr(Role, "OBSERVER") else None
        phones = ["0599000999", "0599000111", "0599000222"] + (["0599000333"] if observer else [])
        answers = [self.reset_request(phone).data for phone in phones]
        self.assertTrue(all(a == answers[0] for a in answers))
        self.assertEqual(self.sms_sent(), 0)
        self.assertEqual(SmsMessage.objects.count(), 0)
        for _ in range(5):  # the cooldown stays the generic answer
            self.reset_request("0599000999")

    def test_the_fourth_request_in_an_hour_is_told_the_same_with_or_without_an_account(self):
        worker()
        bodies = []
        for phone in (PHONE, "0599000999"):
            for i in range(3):
                self.reset_request(phone, minutes=2 * i)
            r = self.send(phone=phone, purpose=CodePurpose.RESET_PASSWORD, minutes=6)
            self.assertEqual((r.status_code, r.data["error"]), (429, "hourly"))
            self.assertEqual(r.data["retry_after"], 54 * 60)
            self.assertEqual(r.data["detail"], "طلبت رموزًا كثيرة لهذا الرقم. حاول بعد ساعة.")
            bodies.append(r.data)
        self.assertEqual(bodies[0], bodies[1])
        self.assertEqual(self.sms_sent(), 3)  # only the number with an account got its codes

    def test_a_second_request_within_the_minute_says_when_to_ask_again(self):
        worker()
        for phone in (PHONE, "0599000999"):
            self.assertEqual(self.reset_request(phone).data["resend_after"], 60)
            self.assertEqual(self.reset_request(phone, seconds=20).data["resend_after"], 40)
        self.assertEqual(self.sms_sent(), 1)

    def test_reset_for_a_worker(self):
        user = worker()
        refresh = RefreshToken.for_user(user)
        self.reset_request()
        self.assertEqual(self.sms_sent(), 1)
        self.assertTrue(self.fake.calls[-1]["json"]["message"].startswith("رمز استعادة كلمة السر في تطبيق وثب: "))
        token = self.verify(self.last_code(), purpose=CodePurpose.RESET_PASSWORD).data["phone_token"]
        body = {"phone": PHONE, "phone_token": token, "new_password": "123"}
        r = self.client.post("/api/v1/auth/password/reset/", body, content_type="application/json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "new_password"))  # the validators run
        body["new_password"] = "Another-Strong-2026"
        r = self.client.post("/api/v1/auth/password/reset/", body, content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        user.refresh_from_db()
        self.assertTrue(user.check_password("Another-Strong-2026"))
        self.assertIsNotNone(user.phone_verified_at)
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": str(refresh)}, content_type="application/json")
        self.assertEqual(r.status_code, 401)  # the old sessions end
        self.assertTrue(AuditEvent.objects.filter(action="password_reset_by_sms", object_id=str(user.pk)).exists())
        note = Notification.objects.get(recipient=user, notification_type=NotificationType.PASSWORD_CHANGED)
        self.assertIn("إن لم تكن أنت", note.body)
        r = self.client.post("/api/v1/auth/password/reset/", body, content_type="application/json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "token"))  # single use
        r = self.client.post("/api/v1/auth/login/", {"phone": PHONE, "password": "Another-Strong-2026"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)

    def test_an_admin_is_never_reset_by_sms(self):
        admin = User.objects.create_user(PHONE, PASSWORD, role=Role.ADMIN, is_verified=True)
        row = codes.issue(E164, CodePurpose.RESET_PASSWORD, send=False)  # even with a code somehow known
        PhoneCode.objects.filter(pk=row.pk).update(consumed_at=timezone.now())
        body = {"phone": PHONE, "phone_token": codes.token_for(row), "new_password": "Another-Strong-2026"}
        r = self.client.post("/api/v1/auth/password/reset/", body, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password(PASSWORD))


class RegistrationTests(CodeBase):
    body = {"phone": PHONE, "password": PASSWORD, "role": "WORKER", "full_name": "سامي", "consent_version": 2}

    def register(self, **extra):
        return self.client.post("/api/v1/auth/register/", {**self.body, **extra}, content_type="application/json")

    def token(self, phone=PHONE):
        self.send(phone=phone)
        return self.verify(self.last_code(), phone=phone).data["phone_token"]

    def test_without_a_token_while_not_required(self):
        r = self.register()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertFalse(r.data["user"]["phone_verified"])

    def test_with_a_token(self):
        r = self.register(phone_token=self.token())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.data["user"]["phone_verified"])
        self.assertIsNotNone(PhoneCode.objects.get().token_used_at)

    def test_a_token_for_another_phone(self):
        r = self.register(phone_token=self.token("0599888777"))
        self.assertEqual(r.status_code, 400)
        self.assertIn("phone_token", r.data.get("fields", r.data) if isinstance(r.data, dict) else {})

    @override_settings(SMS_PHONE_VERIFICATION_REQUIRED=True)
    def test_required(self):
        r = self.register()
        self.assertEqual(r.status_code, 400)
        self.assertIn("أكّد رقم هاتفك", str(r.data))
        self.assertEqual(self.register(phone_token=self.token()).status_code, 201)

    @override_settings(SMS_PHONE_VERIFICATION_REQUIRED=True, SMS_OTP_ENABLED=False)
    def test_required_has_no_effect_without_codes(self):
        self.assertEqual(self.register().status_code, 201)

    def test_a_registered_phone_is_sent_back_to_sign_in(self):
        worker()
        r = self.register()
        self.assertEqual((r.status_code, r.data["error"]), (400, "validation_error"))
        self.assertEqual(r.data["fields"]["phone"], [REGISTERED_SIGN_UP])
        with override_settings(SMS_OTP_ENABLED=False):  # no SMS reset: no «نسيت كلمة السر؟»
            r = self.register()
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["fields"]["phone"], [REGISTERED_SIGN_UP_NO_CODES])

    def test_a_failed_registration_keeps_the_token(self):
        token = self.token()
        self.assertEqual(self.register(phone_token=token, full_name="").status_code, 400)
        self.assertIsNone(PhoneCode.objects.get().token_used_at)
        self.assertEqual(self.register(phone_token=token).status_code, 201)


class PhoneAsWrittenTests(CodeBase):
    """A number typed with Arabic digits, spaces or dashes reaches the same account as 0599123456."""

    def test_normalize_phone(self):
        for written in WRITTEN + ("00970 599 123 456", "\u200e0599123456\u200f", "۰۵۹۹۱۲۳۴۵۶"):
            self.assertEqual(normalize_phone(written), E164, written)
        for refused in ("599123456", "059912345", "05991234567", "٠٥٩٩١٢٣٤٥", "deleted-0123456789ab",
                        "observer-0123456789a", "", None):
            with self.assertRaises(ValueError, msg=refused):
                normalize_phone(refused)

    def test_login(self):
        user = worker()
        for phone in WRITTEN + (PHONE,):
            r = self.client.post("/api/v1/auth/login/", {"phone": phone, "password": PASSWORD},
                                 content_type="application/json")
            self.assertEqual(r.status_code, 200, phone)
            self.assertEqual(AccessToken(r.data["access"])["user_id"], str(user.pk))
        for phone in ("599123456", "059912345", "05991234567"):
            r = self.client.post("/api/v1/auth/login/", {"phone": phone, "password": PASSWORD},
                                 content_type="application/json")
            self.assertEqual(r.status_code, 401, phone)

    def test_the_placeholders_never_sign_in(self):
        for placeholder in ("deleted-0123456789ab", "observer-0123456789a"):
            user = User(phone=placeholder, role=Role.WORKER)
            user.set_password(PASSWORD)
            user.save()
            r = self.client.post("/api/v1/auth/login/", {"phone": placeholder, "password": PASSWORD},
                                 content_type="application/json")
            self.assertEqual(r.status_code, 401, placeholder)

    def test_registration(self):
        body = {"password": PASSWORD, "role": "WORKER", "full_name": "سامي", "consent_version": 2}
        first, *others = WRITTEN
        r = self.client.post("/api/v1/auth/register/", {**body, "phone": first}, content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(User.objects.get().phone, E164)
        for phone in [*others, PHONE]:  # the same account
            r = self.client.post("/api/v1/auth/register/", {**body, "phone": phone}, content_type="application/json")
            self.assertEqual(r.data["fields"]["phone"], [REGISTERED_SIGN_UP], phone)
        r = self.client.post("/api/v1/auth/register/", {**body, "phone": "599123456"}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(User.objects.count(), 1)

    def test_send_code(self):
        for i, phone in enumerate(WRITTEN):
            self.assertEqual(self.send(phone=phone, minutes=2 * i).status_code, 200, phone)
        self.assertEqual(set(PhoneCode.objects.values_list("phone", flat=True)), {E164})
        self.assertEqual(self.sms_sent(), 3)
        r = self.send(phone="599123456", minutes=10)
        self.assertEqual((r.status_code, r.data["error"]), (400, "phone"))

    def test_password_reset(self):
        user = worker()
        for i, phone in enumerate(WRITTEN):
            self.assertEqual(self.send(phone=phone, purpose=CodePurpose.RESET_PASSWORD, minutes=2 * i).status_code,
                             200)
            self.assertEqual(PhoneCode.objects.order_by("-created_at").first().user, user)
            token = self.verify(self.last_code(), phone=phone, purpose=CodePurpose.RESET_PASSWORD,
                                minutes=2 * i).data["phone_token"]
            new = f"Another-Strong-202{i}"
            with self.at(minutes=2 * i):
                r = self.client.post("/api/v1/auth/password/reset/",
                                     {"phone": phone, "phone_token": token, "new_password": new},
                                     content_type="application/json")
            self.assertEqual(r.status_code, 200, r.content)
            user.refresh_from_db()
            self.assertTrue(user.check_password(new))
        self.assertEqual(self.sms_sent(), 3)


class MyNumberTests(CodeBase):
    def auth(self, user):
        return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}

    def test_verify_my_number(self):
        user = worker()
        me = self.client.get("/api/v1/auth/me/", **self.auth(user)).data
        self.assertFalse(me["phone_verified"])
        r = self.client.post("/api/v1/auth/phone/me/send-code/", **self.auth(user))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(self.fake.calls[-1]["json"]["message"].startswith("رمز تأكيد رقمك في تطبيق وثب: "))
        self.assertEqual(SmsMessage.objects.get().body, "رمز تأكيد رقمك في تطبيق وثب: ••••••\nلا تعطه لأحد.")
        r = self.client.post("/api/v1/auth/phone/me/verify/", {"code": self.last_code()},
                             content_type="application/json", **self.auth(user))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.data["phone_verified"])
        self.assertTrue(self.client.get("/api/v1/auth/me/", **self.auth(user)).data["phone_verified"])
        self.assertEqual(self.client.post("/api/v1/auth/phone/me/send-code/", **self.auth(user)).status_code, 400)
        self.client.patch("/api/v1/auth/me/", {"phone": "0599777666"}, content_type="application/json",
                          **self.auth(user))
        user.refresh_from_db()
        self.assertIsNone(user.phone_verified_at)  # a new number is not confirmed

    def test_a_test_account_gets_no_sms(self):
        user = worker(test=True)
        r = self.client.post("/api/v1/auth/phone/me/send-code/", **self.auth(user))
        self.assertEqual((r.status_code, r.data["error"]), (400, "test_account"))
        self.assertEqual(self.sms_sent(), 0)
        self.assertEqual(SmsMessage.objects.get().state, SmsState.SKIPPED_TEST)

    def test_needs_sign_in(self):
        self.assertEqual(self.client.post("/api/v1/auth/phone/me/send-code/").status_code, 401)


class ConfigTests(TestCase):
    def test_flags_in_app_config(self):
        d = self.client.get("/api/v1/app/config/").json()
        self.assertEqual((d["sms_otp_enabled"], d["phone_verification_required"]), (False, False))
        with override_settings(**OTP, SMS_PHONE_VERIFICATION_REQUIRED=True):
            d = self.client.get("/api/v1/app/config/").json()
        self.assertEqual((d["sms_otp_enabled"], d["phone_verification_required"]), (True, True))
        with override_settings(**{**OTP, "SMS_SENDING_ENABLED": False}):
            self.assertFalse(self.client.get("/api/v1/app/config/").json()["sms_otp_enabled"])

    def test_the_demo_forces_them_off(self):
        env = {**os.environ, "DJANGO_SECRET_KEY": "demo-test-only", "SMS_OTP_ENABLED": "true",
               "SMS_PHONE_VERIFICATION_REQUIRED": "true", "SMS_SENDING_ENABLED": "true", "HOTSMS_API_TOKEN": "x",
               "DEMO_LOCAL_PREVIEW": "1"}
        env.pop("RENDER", None)
        script = ("from yawmiyati.settings import demo as d; print(d.SMS_OTP_ENABLED, d.SMS_PHONE_VERIFICATION_REQUIRED,"
                  " d.SMS_SENDING_ENABLED, repr(d.HOTSMS_API_TOKEN))")
        out = subprocess.run([sys.executable, "-c", script], cwd=Path(settings.BASE_DIR), env=env,
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "False False False ''", out.stderr[-500:])
