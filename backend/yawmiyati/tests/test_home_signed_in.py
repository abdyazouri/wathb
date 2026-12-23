"""The home page "/" for people already signed in somewhere: a signed-in institution member goes to /org/ and a
signed-in observer to /observer/; once their session has ended they are signed out and see the home page. Every
other path outside their area keeps its 403."""
import datetime
import time

from django.test import TestCase

from observers.models import ObserverLevel
from observers.services import create_observer
from programmes.models import MemberRole
from programmes.tests.helpers import make_member, make_programme

PASSWORD = "Strong-Pass-2026!"
HOURS_5 = 5 * 3600


class SignedInHomeTests(TestCase):
    def member_client(self):
        member = make_member(make_programme(), MemberRole.MANAGER, email="manager@example.org", password=PASSWORD)
        self.assertEqual(self.client.post("/org/login/", {"email": member.user.email, "password": PASSWORD}).status_code, 302)
        return member

    def observer_client(self):
        profile, _ = create_observer(name="مراقب", organisation="Org", email="observer@example.org",
                                     level=ObserverLevel.AGGREGATE, language="ar",
                                     expires_at=datetime.date.today() + datetime.timedelta(days=90))
        profile.user.set_password(PASSWORD)
        profile.user.save()
        self.assertEqual(self.client.post("/observer/login/", {"email": profile.user.email, "password": PASSWORD}).status_code, 302)
        return profile

    def expire(self, key):
        session = self.client.session
        session[key] = time.time() - HOURS_5
        session.save()

    def test_a_member_goes_to_org(self):
        self.member_client()
        self.assertRedirects(self.client.get("/"), "/org/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/donor/").status_code, 403)  # elsewhere: still 403
        self.assertEqual(self.client.get("/observer/").status_code, 403)

    def test_an_expired_member_sees_the_home_page_signed_out(self):
        self.member_client()
        self.expire("org_login_at")
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "دخول المؤسسات")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_an_expired_member_elsewhere_keeps_the_403(self):
        self.member_client()
        self.expire("org_login_at")
        self.assertEqual(self.client.get("/donor/").status_code, 403)

    def test_an_observer_goes_to_the_dashboard(self):
        self.observer_client()
        self.assertRedirects(self.client.get("/"), "/observer/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/org/").status_code, 403)

    def test_an_expired_observer_sees_the_home_page_signed_out(self):
        self.observer_client()
        self.expire("observer_login_at")
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "بوابة المتبرع")
        self.assertNotIn("_auth_user_id", self.client.session)
