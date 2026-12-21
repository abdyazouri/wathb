import datetime
from unittest import mock

import pyotp
from django.test import TestCase
from django.utils import timezone

from accounts.models import Role, User
from adminweb import totp
from adminweb.models import AdminTotp

PHONE = "0599900001"
E164 = "+970599900001"
PASSWORD = "Admin-Pass-2026"


def make_admin(phone=E164, password=PASSWORD, role=Role.ADMIN, **extra):
    return User.objects.create_user(phone, password, role=role, is_verified=True, **extra)


def turn_on_totp(user, now=None):
    """A confirmed authenticator for the user; returns its secret. The code used to confirm it is spent."""
    row = totp.start_enrolment(user)
    moment = now or timezone.now()
    assert totp.confirm_enrolment(row, pyotp.TOTP(row.secret).at(moment), now=moment)
    return AdminTotp.objects.get(user=user).secret


def code_at(secret, moment):
    return pyotp.TOTP(secret).at(moment)


class PanelBase(TestCase):
    def setUp(self):
        self.admin = make_admin()
        self.now = timezone.now()

    def at(self, **delta):
        return mock.patch("django.utils.timezone.now", return_value=self.now + datetime.timedelta(**delta))

    def login(self, phone=PHONE, password=PASSWORD, ip="10.0.0.1"):
        return self.client.post("/ops/login/", {"phone": phone, "password": password}, HTTP_X_FORWARDED_FOR=ip)

    def enter(self, code, ip="10.0.0.1", field="code"):
        return self.client.post("/ops/login/totp/", {field: code}, HTTP_X_FORWARDED_FOR=ip)

    def sign_in(self):
        """Password only: an admin without an authenticator."""
        self.assertEqual(self.login()["Location"], "/ops/")


def password_sign_in(test, phone, password):
    """For test classes built on other apps' fixtures: the password alone signs in an admin without TOTP."""
    r = test.client.post("/ops/login/", {"phone": phone, "password": password})
    test.assertEqual(r["Location"], "/ops/")
