import datetime
import re
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Role, User
from sms import codes
from sms.models import PhoneCode
from sms.tests.helpers import ON, FakeHotSMS, sent

OTP = {**ON, "SMS_OTP_ENABLED": True}
NO_SMS = {"SMS_OTP_ENABLED": False}
PHONE = "0599900001"
E164 = "+970599900001"
PASSWORD = "Admin-Pass-2026"


def make_admin(phone=E164, password=PASSWORD, role=Role.ADMIN, **extra):
    return User.objects.create_user(phone, password, role=role, is_verified=True, **extra)


class PanelBase(TestCase):
    """HotSMS is faked (sms.tests.helpers); the SMS goes synchronously."""

    def setUp(self):
        self.fake = FakeHotSMS({"POST /messages/send": [sent(f"{i:016x}") for i in range(60)]})
        patcher = mock.patch("sms.hotsms.requests.request", side_effect=self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.admin = make_admin()
        self.now = timezone.now()

    def at(self, **delta):
        return mock.patch("django.utils.timezone.now", return_value=self.now + datetime.timedelta(**delta))

    def login(self, phone=PHONE, password=PASSWORD, ip="10.0.0.1"):
        return self.client.post("/ops/login/", {"phone": phone, "password": password}, HTTP_X_FORWARDED_FOR=ip)

    def enter(self, code, ip="10.0.0.1"):
        return self.client.post("/ops/login/code/", {"code": code}, HTTP_X_FORWARDED_FOR=ip)

    def sms_texts(self):
        return [c["json"]["message"] for c in self.fake.calls if c["path"] == "/messages/send"]

    def last_code(self):
        return re.search(r"\b(\d{6})\b", self.sms_texts()[-1]).group(1)

    def sign_in(self):
        """Password and the SMS code, as on production."""
        with override_settings(**OTP):
            self.assertEqual(self.login().status_code, 302)
            self.assertEqual(self.enter(self.last_code())["Location"], "/ops/")


__all__ = ["OTP", "NO_SMS", "PHONE", "E164", "PASSWORD", "PanelBase", "make_admin", "PhoneCode", "codes"]


def password_sign_in(test, phone, password):
    """Off production without SMS the password alone signs in (adminweb.auth): for test classes built on other apps'
    fixtures. The SMS path itself is covered in test_signin."""
    with override_settings(SMS_OTP_ENABLED=False, IS_PRODUCTION=False):
        r = test.client.post("/ops/login/", {"phone": phone, "password": password})
    test.assertEqual(r["Location"], "/ops/")
