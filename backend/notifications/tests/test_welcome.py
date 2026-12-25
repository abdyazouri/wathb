"""The message every new worker finds in the bell: created with the account, however it was created; editable and
switchable; never in the way of a registration."""
from unittest import mock

from django.urls import reverse
from rest_framework.test import APITestCase

from accounts import admin_people
from accounts.consent import CONSENT_VERSION
from accounts.models import Role, User
from audit.models import AuditEvent
from jobs.tests.test_jobs import make_user
from notifications import welcome
from notifications.models import Notification, NotificationType, WelcomeMessage


class WelcomeMessageTests(APITestCase):
    def setUp(self):
        self.admin = make_user("+970599041000", Role.ADMIN)

    def register(self, phone="0599041001", role="WORKER", **extra):
        body = {"phone": phone, "password": "Wathb-Pass-2026", "role": role, "consent_version": CONSENT_VERSION,
                "full_name": "سامي حسن", **extra}
        return self.client.post(reverse("auth-register"), body, format="json")

    def bell(self, phone):
        return list(Notification.objects.filter(recipient__phone=phone))

    def test_a_worker_who_registers_finds_it_unread(self):
        r = self.register()
        self.assertEqual(r.status_code, 201, r.data)
        (n,) = self.bell("+970599041001")
        self.assertEqual((n.notification_type, n.title, n.is_read), (NotificationType.ADMIN_ANNOUNCEMENT, "أهلًا بك في وَثْب", False))
        self.assertIn("استقطاب الدعم", n.body)
        self.assertLessEqual(len(n.title), welcome.TITLE_MAX)
        self.assertLessEqual(len(n.body), welcome.BODY_MAX)
        # the app reads it as any other notification, right after registering
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
        rows = self.client.get(reverse("notification-list")).data["results"]
        self.assertEqual([(row["title"], row["is_read"]) for row in rows], [("أهلًا بك في وَثْب", False)])

    def test_a_worker_an_admin_creates_finds_it_too_and_a_business_does_not(self):
        admin_people.create_worker(self.admin, "0599041002", {"full_name": "ليلى خالد"})
        self.assertEqual(len(self.bell("+970599041002")), 1)
        admin_people.create_business(self.admin, "0599041003", {"legal_name": "مخبز", "contact_name": "أم أحمد", "contact_phone": "0599041003"})
        r = self.register("0599041004", role="BUSINESS", legal_name="ورشة", contact_name="أبو علي", contact_phone="0599041004")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(self.bell("+970599041003") + self.bell("+970599041004"), [])

    def test_changed_text_and_turned_off(self):
        changes = welcome.change(self.admin, True, "مرحبًا", "نص جديد")
        self.assertEqual(set(changes), {"title", "body"})
        self.register("0599041005")
        self.assertEqual([(n.title, n.body) for n in self.bell("+970599041005")], [("مرحبًا", "نص جديد")])
        self.assertEqual(welcome.change(self.admin, True, "مرحبًا", "نص جديد"), {})  # nothing changed, nothing written
        welcome.change(self.admin, False, "مرحبًا", "نص جديد")
        self.assertEqual(self.register("0599041006").status_code, 201)
        self.assertEqual(self.bell("+970599041006"), [])
        events = list(AuditEvent.objects.filter(action="welcome_message_changed").order_by("timestamp"))
        self.assertEqual([(e.actor, sorted(e.details["changes"])) for e in events], [(self.admin, ["body", "title"]), (self.admin, ["enabled"])])
        self.assertEqual(WelcomeMessage.objects.count(), 1)

    def test_a_failure_never_undoes_the_registration(self):
        with mock.patch.object(Notification.objects, "create", side_effect=RuntimeError("no")), self.assertLogs("notifications.welcome", "ERROR"):
            r = self.register("0599041007")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(User.objects.filter(phone="+970599041007", worker_profile__full_name="سامي حسن").exists())

    def test_a_refused_registration_sends_nothing(self):
        self.assertEqual(self.register("0599041008", password="1").status_code, 400)
        self.assertEqual(Notification.objects.count(), 0)
