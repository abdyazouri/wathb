"""«رسالة الترحيب» in the admin web panel: shown, changed, refused with what was typed kept, and turned off."""
from audit.models import AuditEvent
from adminweb.tests.helpers import PanelBase
from notifications import welcome

URL = "/ops/people/welcome/"


class WelcomePageTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def test_shows_the_message_new_workers_get(self):
        r = self.client.get(URL)
        self.assertContains(r, "أهلًا بك في وَثْب")
        self.assertContains(r, "استقطاب الدعم لأجور عمال اليومية")
        self.assertContains(r, 'name="enabled" value="1" checked')
        self.assertContains(self.client.get("/ops/people/workers/"), f'href="{URL}"')

    def test_change_it_then_turn_it_off(self):
        r = self.client.post(URL, {"enabled": "1", "title": " مرحبًا ", "body": "سطر أول\r\nسطر ثانٍ"}, follow=True)
        self.assertContains(r, "حُفظت الرسالة")
        self.assertEqual((welcome.current().enabled, welcome.current().title, welcome.current().body), (True, "مرحبًا", "سطر أول\nسطر ثانٍ"))
        r = self.client.post(URL, {"enabled": "1", "title": "مرحبًا", "body": "سطر أول\nسطر ثانٍ"}, follow=True)
        self.assertContains(r, "لم يتغيّر شيء")
        r = self.client.post(URL, {"title": "مرحبًا", "body": "سطر أول\nسطر ثانٍ"}, follow=True)  # the box unticked
        self.assertFalse(welcome.current().enabled)
        self.assertNotContains(r, "checked")
        self.assertEqual(AuditEvent.objects.filter(action="welcome_message_changed", actor=self.admin).count(), 2)

    def test_empty_or_too_long_is_refused_and_kept(self):
        before = welcome.current().title
        r = self.client.post(URL, {"enabled": "1", "title": "", "body": "ن" * 501})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.context["errors"]), {"title", "body"})
        self.assertContains(r, "ن" * 501, status_code=400)
        self.assertEqual(welcome.current().title, before)

    def test_only_for_a_signed_in_admin(self):
        self.client.post("/ops/logout/")
        self.assertEqual(self.client.get(URL)["Location"], "/ops/login/")
        self.assertEqual(self.client.post(URL, {"enabled": "1", "title": "x", "body": "y"})["Location"], "/ops/login/")
