"""Consent v2: registration accepts v1 until the release-day switch (CONSENT_REQUIRED_VERSION), and after
it an existing worker or business must accept v2 (POST auth/consent/) before using the API."""
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.consent import CONSENT_TEXT, CONSENT_VERSION
from accounts.models import Role, User
from audit.models import AuditEvent


def register(client, phone, version):
    return client.post(reverse("auth-register"), {
        "phone": phone, "password": "StrongPass123!", "role": Role.WORKER,
        "full_name": "عامل تجريبي", "consent_version": version,
    })


class ConsentTextTests(APITestCase):

    def test_v2_has_no_national_id_line_and_names_the_observer_dashboard(self):
        self.assertEqual(CONSENT_VERSION, 2)
        self.assertNotIn("هويتك الوطنية", CONSENT_TEXT)
        self.assertIn("Tech for Palestine", CONSENT_TEXT)


class ConsentTextInEveryAppTests(APITestCase):
    """The Android and iPhone apps show the same v2 text the server records."""

    def app_text(self, relative, name):
        import pathlib
        import re
        source = (pathlib.Path(__file__).resolve().parents[3] / relative).read_text(encoding="utf-8")
        return re.search(name + r'[^"]*"""(.*?)"""', source, re.S).group(1).strip()

    def test_android_and_ios_match_the_server(self):
        self.assertEqual(self.app_text("android/app/src/main/java/com/yawmiyati/app/ui/screens/auth/ConsentScreen.kt",
                                       "CONSENT_TEXT"), CONSENT_TEXT.strip())
        self.assertEqual(self.app_text("ios/Wathb/UI/Auth/RegisterViews.swift", "consentText"), CONSENT_TEXT.strip())

    def test_v2_says_where_to_delete_and_names_job_titles(self):
        self.assertIn("«حسابي ← حذف حسابي» في التطبيق، أو بالتواصل مع الدعم", CONSENT_TEXT)
        self.assertIn("أسماء المنشآت والعمال، وعناوين فرص العمل، وحالة العمل والأجور", CONSENT_TEXT)


class RegistrationBeforeTheSwitchTests(APITestCase):

    def test_v1_and_v2_are_accepted_and_the_sent_version_is_recorded(self):
        for phone, version in (("0599002001", 1), ("0599002002", 2)):
            with self.subTest(version=version):
                response = register(self.client, phone, version)
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                user = User.objects.get(phone="+970" + phone[1:])
                self.assertEqual(user.consent_version, version)
                self.assertIsNotNone(user.accepted_at)

    def test_an_unknown_version_is_refused(self):
        for version in (0, 3):
            with self.subTest(version=version):
                self.assertEqual(register(self.client, "0599002003", version).status_code,
                                 status.HTTP_400_BAD_REQUEST)

    def test_v1_accounts_and_accounts_without_consent_are_not_blocked(self):
        for phone, version in (("+970599002004", 1), ("+970599002005", None)):
            with self.subTest(version=version):
                User.objects.create_user(phone, "StrongPass123!", role=Role.WORKER, consent_version=version)
                login = self.client.post(reverse("auth-login"), {"phone": phone, "password": "StrongPass123!"})
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
                self.assertFalse(self.client.get(reverse("auth-me")).data["consent_required"])
                self.assertEqual(self.client.get(reverse("notification-list")).status_code, status.HTTP_200_OK)
                self.client.credentials()


@override_settings(CONSENT_REQUIRED_VERSION=2)
class AfterTheSwitchTests(APITestCase):

    def setUp(self):
        self.worker = User.objects.create_user("+970599002010", "StrongPass123!", role=Role.WORKER, consent_version=1)
        self.business = User.objects.create_user("+970599002011", "StrongPass123!", role=Role.BUSINESS)  # no recorded consent

    def test_registration_needs_v2(self):
        self.assertEqual(register(self.client, "0599002012", 1).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(register(self.client, "0599002013", 2).status_code, status.HTTP_201_CREATED)

    def test_an_outdated_account_gets_consent_required_except_on_the_allowed_endpoints(self):
        for user in (self.worker, self.business):
            with self.subTest(role=user.role):
                login = self.client.post(reverse("auth-login"), {"phone": user.phone, "password": "StrongPass123!"})
                self.assertEqual(login.status_code, status.HTTP_200_OK)
                self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")

                me = self.client.get(reverse("auth-me"))
                self.assertEqual(me.status_code, status.HTTP_200_OK)
                self.assertTrue(me.data["consent_required"])

                blocked = self.client.get(reverse("notification-list"))
                self.assertEqual(blocked.status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(blocked.data["error"], "consent_required")

                accepted = self.client.post(reverse("auth-consent"), {"consent_version": 2}, format="json")
                self.assertEqual(accepted.status_code, status.HTTP_200_OK, accepted.data)
                self.assertEqual(self.client.get(reverse("notification-list")).status_code, status.HTTP_200_OK)
                self.assertFalse(self.client.get(reverse("auth-me")).data["consent_required"])
                self.client.credentials()

        self.worker.refresh_from_db()
        self.assertEqual(self.worker.consent_version, 2)
        self.assertIsNotNone(self.worker.accepted_at)
        event = AuditEvent.objects.get(action="consent_accepted", object_id=str(self.worker.pk))
        self.assertEqual(event.details, {"version": 2})

    def test_only_the_current_version_can_be_accepted(self):
        self.client.force_authenticate(user=self.worker)
        for body in ({"consent_version": 1}, {"consent_version": "2"}, {}):
            with self.subTest(body=body):
                response = self.client.post(reverse("auth-consent"), body, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.worker.refresh_from_db()
        self.assertEqual(self.worker.consent_version, 1)

    def test_admins_are_never_asked(self):
        admin = User.objects.create_user("+970599002014", "StrongPass123!", role=Role.ADMIN, is_staff=True)
        self.client.force_authenticate(user=admin)
        self.assertFalse(self.client.get(reverse("auth-me")).data["consent_required"])
        self.assertEqual(self.client.post(reverse("auth-consent"), {"consent_version": 2}, format="json").status_code,
                         status.HTTP_400_BAD_REQUEST)
