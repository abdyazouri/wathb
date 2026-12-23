"""The entry to the sample programme, /org/sample/?lang=ar|en: on the demo service only (404 everywhere else), signed
in as the sample MANAGER of that language with no password, read-only (every POST is 403), with the sample's banner
and the way back to the real account on every page, the print page included, and no «البداية». The same with the
reserved wage balance on and off."""
from html import unescape

from django.test import TestCase, override_settings

from accounts.models import Role, User
from programmes import sample_seed
from programmes.tests.test_org_demo import DEMO_SETTINGS
from programmes.views import Fmt

ACCOUNT = "https://app.example.org"
BANNER_AR = "بيانات تجريبية: كل الأسماء والأرقام هنا للعرض، وليست حقيقية."
BANNER_EN = "Sample data: every name and number here is for display and is not real."


class SampleBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin = User.objects.create_user("+970599450098", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        cls.programme = sample_seed.seed(admin)


class OutsideTheDemoTests(SampleBase):
    def test_not_found_with_production_settings(self):
        for query in ("", "?lang=ar", "?lang=en"):
            self.assertEqual(self.client.get(f"/org/sample/{query}").status_code, 404)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_no_link_on_the_real_sign_in_page(self):
        self.assertNotContains(self.client.get("/org/login/"), "/org/sample/")


@override_settings(**DEMO_SETTINGS, ORG_ACCOUNT_URL=ACCOUNT)
class SampleSessionTests(SampleBase):
    def enter(self, lang="ar"):
        response = self.client.get(f"/org/sample/?lang={lang}")
        self.assertRedirects(response, "/org/", fetch_redirect_response=False)
        self.assertEqual(self.client.session["org_sample"], lang)

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200, path)
        return unescape(response.content.decode())

    def test_the_dashboard_with_the_banner_and_the_way_back(self):
        self.enter()
        page = self.page("/org/")
        self.assertIn(f'{BANNER_AR} <a href="{ACCOUNT}/org/">الرجوع إلى حسابكم</a>', page)
        self.assertIn(f'<a class="back" href="{ACCOUNT}/org/">الرجوع إلى حسابكم</a>', page)
        self.assertNotIn(">خروج<", page)
        self.assertNotIn("/org/welcome/", page)  # no «البداية»
        self.assertNotIn("حساب عرض ببيانات تجريبية", page)  # the sample's banner instead of the demo's
        self.assertIn(Fmt("ar").money(960_000), page)

    def test_every_page_and_the_print_page_carry_the_banner(self):
        self.enter()
        for path in ("/org/businesses/", "/org/workers/", "/org/days/", "/org/statements/", "/org/balance/",
                     "/org/reports/", "/org/settings/", "/org/reports/print/?final=1"):
            self.assertIn(BANNER_AR, self.page(path), path)

    def test_the_welcome_page_goes_to_the_dashboard(self):
        self.enter()
        self.assertRedirects(self.client.get("/org/welcome/"), "/org/", fetch_redirect_response=False)

    def test_in_english(self):
        self.enter("en")
        page = self.page("/org/")
        self.assertIn(f'{BANNER_EN} <a href="{ACCOUNT}/org/">Back to your account</a>', page)
        self.assertIn('<html lang="en" dir="ltr">', page)

    def test_every_post_is_refused(self):
        self.enter()
        for path in ("/org/logout/", "/org/login/", "/org/workers/", "/org/statements/", "/org/sample/",
                     "/org/welcome/", "/org/"):
            with self.subTest(path=path):
                self.assertEqual(self.client.post(path, {"reference": "X", "email": "a@b.c"}).status_code, 403)
        self.assertEqual(self.client.session["org_sample"], "ar")  # still in the sample

    def test_the_demo_sign_in_page_links_to_the_sample(self):
        self.assertContains(self.client.get("/org/login/"), '<a href="/org/sample/?lang=ar">شاهدوا البيانات التجريبية</a>')
        self.assertContains(self.client.get("/org/login/?lang=en"), '<a href="/org/sample/?lang=en">See the sample data</a>')

    def test_a_real_member_session_is_not_a_sample(self):
        self.client.get("/org/sample/?lang=ar")
        self.client.logout()
        self.assertNotIn("org_sample", self.client.session)


class ReservedWagesBase(SampleBase):
    def check_numbers(self):
        self.client.get("/org/sample/?lang=ar")
        page = unescape(self.client.get("/org/").content.decode())
        ar = Fmt("ar")
        for words in (ar.n(474), ar.n(240), ar.money(1_920_000), f"المدفوع منها {ar.money(960_000)}", f"{ar.n(96)}٪",
                      "لا شيء يحتاج انتباهك الآن."):
            self.assertIn(words, page)
        balance = unescape(self.client.get("/org/balance/").content.decode())
        self.assertIn(f'<td>{ar.money(0)}</td>', balance)


@override_settings(**DEMO_SETTINGS, ORG_ACCOUNT_URL=ACCOUNT, RESERVED_WAGES_ENABLED=True)
class ReservedWagesOnTests(ReservedWagesBase):
    def test_the_same_numbers(self):
        self.check_numbers()


@override_settings(**DEMO_SETTINGS, ORG_ACCOUNT_URL=ACCOUNT, RESERVED_WAGES_ENABLED=False)
class ReservedWagesOffTests(ReservedWagesBase):
    def test_the_same_numbers(self):
        self.check_numbers()
