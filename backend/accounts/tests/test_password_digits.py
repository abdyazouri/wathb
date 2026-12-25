"""The same password whichever digits are typed (accounts.models.User): saved with its digits as 0-9, checked as 0-9,
then as typed, then with Arabic-Indic digits, so a password saved before (with either) still opens. In the app, /ops/
and /org/; and /ops/ costs as many hashes for an unknown phone as for a wrong password."""
from unittest import mock

from django.contrib.auth import hashers
from django.contrib.auth.hashers import make_password
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role, User
from accounts.utils import password_forms
from adminweb import auth as adminweb_auth
from adminweb.tests.helpers import PanelBase, make_admin
from programmes.tests.helpers import make_member, make_programme

ARABIC, LATIN, PERSIAN = "Strong-Pass-١٢٣", "Strong-Pass-123", "Strong-Pass-۱۲۳"


def login(client, phone, password):
    return client.post("/api/v1/auth/login/", {"phone": phone, "password": password}, content_type="application/json")


class UserPasswordTests(TestCase):
    def user(self, password, phone="0599700001"):
        return User.objects.create_user(phone, password, role=Role.WORKER, is_verified=True)

    def test_saved_with_its_digits_as_latin(self):
        user = self.user(ARABIC)
        self.assertTrue(hashers.check_password(LATIN, user.password))
        self.assertFalse(hashers.check_password(ARABIC, user.password))

    def test_set_with_arabic_opens_with_latin_and_the_reverse(self):
        for i, saved in enumerate((ARABIC, LATIN, PERSIAN)):
            user = self.user(saved, phone=f"059970000{i + 1}")
            for typed in (ARABIC, LATIN, PERSIAN):
                self.assertTrue(user.check_password(typed), (saved, typed))
            self.assertFalse(user.check_password("Strong-Pass-124"))
            self.assertFalse(user.check_password("Strong-Pass-١٢٤"))

    def test_a_password_saved_before_opens_with_both_and_is_not_saved_again(self):
        for i, old in enumerate((ARABIC, LATIN)):
            user = self.user(None, phone=f"059970001{i}")
            User.objects.filter(pk=user.pk).update(password=make_password(old))  # as set_password did before
            user.refresh_from_db()
            saved = user.password
            for typed in (ARABIC, LATIN, PERSIAN):
                self.assertTrue(user.check_password(typed), (old, typed))
            self.assertFalse(user.check_password("Strong-Pass-١٢٤"))
            user.refresh_from_db()
            self.assertEqual(user.password, saved)

    def test_none_is_still_unusable(self):
        user = self.user(None)
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.check_password(None))
        self.assertFalse(user.check_password(""))

    def test_each_form_once_in_order(self):
        self.assertEqual(password_forms("abc"), ["abc"])
        self.assertEqual(password_forms(LATIN), [LATIN, ARABIC])
        self.assertEqual(password_forms(ARABIC), [LATIN, ARABIC])
        self.assertEqual(password_forms(PERSIAN), [LATIN, PERSIAN, ARABIC])

    def test_app_login_both_ways(self):
        self.user(ARABIC)
        self.assertEqual(login(self.client, "0599700001", LATIN).status_code, 200)
        self.user(LATIN, phone="0599700002")
        self.assertEqual(login(self.client, "0599700002", ARABIC).status_code, 200)
        self.assertEqual(login(self.client, "0599700002", "Strong-Pass-١٢٤").status_code, 401)


class OpsSignInTests(PanelBase):
    def test_both_ways(self):
        for saved, typed, phone in ((ARABIC, LATIN, "0599700101"), (LATIN, ARABIC, "0599700102")):
            make_admin(phone=phone, password=saved)
            self.client.logout()
            self.assertEqual(self.login(phone=phone, password=typed)["Location"], "/ops/")
        self.client.logout()
        self.assertNotEqual(self.login(phone="0599700101", password="Strong-Pass-١٢٤").get("Location"), "/ops/")

    def test_an_unknown_phone_costs_as_many_hashes_as_a_wrong_password(self):
        admin = make_admin(phone="0599700103", password=LATIN)
        for typed in ("wrong", "Wrong-124", "Wrong-١٢٤", "Wrong-۱٢4"):
            with mock.patch("adminweb.auth.make_password", wraps=make_password) as unknown:
                self.assertIsNone(adminweb_auth.check_password("+970599700999", typed))
            with mock.patch("django.contrib.auth.base_user.check_password", wraps=hashers.check_password) as first, \
                    mock.patch("django.contrib.auth.hashers.check_password", wraps=hashers.check_password) as older:
                self.assertIsNone(adminweb_auth.check_password(admin.phone, typed))
            self.assertEqual(unknown.call_count, first.call_count + older.call_count, typed)
            self.assertEqual(unknown.call_count, len(password_forms(typed)), typed)


class InstitutionSignInTests(TestCase):
    def test_both_ways(self):
        programme = make_programme()
        for saved, typed, email in ((ARABIC, LATIN, "a@example.org"), (LATIN, ARABIC, "b@example.org")):
            make_member(programme, email=email, password=saved)
            self.client.logout()
            r = self.client.post(reverse("programmes:login"), {"email": email, "password": typed})
            self.assertEqual(r.status_code, 302, email)
            self.assertIn("_auth_user_id", self.client.session)
        self.client.logout()
        self.client.post(reverse("programmes:login"), {"email": "a@example.org", "password": "Strong-Pass-١٢٤"})
        self.assertNotIn("_auth_user_id", self.client.session)
