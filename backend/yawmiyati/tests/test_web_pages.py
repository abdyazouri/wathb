"""The site's own web pages (yawmiyati.web): the home page at "/", and the branded 404 and 500 for web paths. /api/
keeps its JSON, machine and file paths keep Django's small pages, a hidden address answers like one that never
existed, and the 500 renders with the database out of reach."""
from unittest import mock

from django.conf import settings
from django.http import Http404
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import include, path, reverse

from yawmiyati import error_views, web


def _boom(request):
    raise RuntimeError("boom")


urlpatterns = [
    path("boom/", _boom),
    path("api/v1/boom/", _boom),
    path("hooks/boom/", _boom),
    path("", include("yawmiyati.urls")),
]
handler404 = "yawmiyati.error_views.not_found"
handler500 = "yawmiyati.error_views.server_error"

BRANDED_404 = ("الصفحة غير موجودة", "تأكد من الرابط، أو ارجع إلى الصفحة الرئيسية.", "Page not found",
               "Check the address, or go back to the home page.")
BRANDED_500 = ("حدث خطأ عندنا", "حاول مرة أخرى بعد قليل.", "Something went wrong on our side",
               "Please try again in a moment.")
API_404 = {"error": "error", "detail": "غير موجود."}
API_500 = {"error": "error", "detail": "حدث خطأ في الخادم. الرجاء المحاولة لاحقاً."}


class PageChecks:
    def assert_page_headers(self, response):
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        self.assertEqual(response["Content-Security-Policy"], web.CSP)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")  # SecurityMiddleware's, kept
        self.assertContains(response, '<meta name="robots" content="noindex, nofollow">', status_code=response.status_code)
        self.assertNotContains(response, "<script", status_code=response.status_code)

    def assert_small(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertLess(len(response.content), 300)
        for words in BRANDED_404 + BRANDED_500:
            self.assertNotIn(words, response.content.decode())


class HomeTests(PageChecks, TestCase):
    def test_arabic_by_default(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('<html lang="ar" dir="rtl">', page)
        for words in ("وَثْب", "تطبيق يربط عمال اليومية بالمنشآت الصغيرة في غزة، ويوثّق كل يوم عمل.",
                      '<a class="btn" href="/org/login/?lang=ar">دخول المؤسسات</a>',
                      '<a class="btn ghost" href="/donor/?lang=ar">بوابة المتبرع</a>',
                      '<a class="about" href="https://wathb.quotefather.com">عن وَثْب</a>',
                      'href="?lang=ar"', 'href="?lang=en"'):
            self.assertIn(words, page)
        self.assertNotIn("/ops/", page)
        self.assertNotIn("/observer/", page)
        self.assert_page_headers(response)

    def test_english_with_lang_en(self):
        response = self.client.get("/?lang=en")
        self.assertEqual(response.status_code, 200)
        page = response.content.decode()
        self.assertIn('<html lang="en" dir="ltr">', page)
        for words in ("Wathb", "An app that connects day workers with small businesses in Gaza and records every day of work.",
                      '<a class="btn" href="/org/login/?lang=en">Institution sign-in</a>',
                      '<a class="btn ghost" href="/donor/?lang=en">Donor portal</a>',
                      '<a class="about" href="https://wathb.quotefather.com">About Wathb</a>'):
            self.assertIn(words, page)
        self.assertNotIn("دخول المؤسسات", page)
        self.assertNotIn("/ops/", page)
        self.assertNotIn("/observer/", page)
        self.assert_page_headers(response)

    def test_an_unknown_language_is_arabic(self):
        self.assertContains(self.client.get("/?lang=fr"), '<html lang="ar" dir="rtl">')

    def test_get_and_head_only(self):
        self.assertEqual(self.client.head("/").status_code, 200)
        for method in ("post", "put", "patch", "delete", "options"):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)("/").status_code, 405)

    def test_the_links_lead_to_real_pages(self):
        self.assertEqual(self.client.get("/org/login/?lang=ar").status_code, 200)
        self.assertEqual(self.client.get("/donor/?lang=ar").status_code, 302)  # to the donor sign-in

    def test_the_written_out_assets_are_the_org_assets(self):
        self.assertEqual(web.ASSETS, (reverse("programmes:asset", args=["fonts.css"]),
                                      reverse("programmes:asset", args=["wathb-mark-on-dark.svg"])))
        for asset in web.ASSETS:
            self.assertEqual(self.client.get(asset).status_code, 200)


class NotFoundTests(PageChecks, TestCase):
    def test_an_unknown_web_path_is_branded(self):
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        for words in BRANDED_404:
            self.assertContains(response, words, status_code=404)
        page = response.content.decode()
        self.assertLess(page.index("الصفحة غير موجودة"), page.index("Page not found"))  # Arabic first
        self.assertIn('<a class="btn" href="/">', page)
        self.assertNotIn("/ops/", page)
        self.assert_page_headers(response)

    def test_the_same_bytes_whatever_the_path(self):
        """A hidden address answers like one that never existed: nothing from the request is on the page."""
        first = self.client.get("/no-such-page/").content
        for p in ("/ops/no-such-page/", "/ops/fund/campaigns/999999/edit/x/", "/observer/nope/", "/org/nope/",
                  "/donor/nope/", "/a/b/c/?q=<script>", "/django-admin-nope/"):
            with self.subTest(path=p):
                response = self.client.get(p)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.content, first)

    def test_an_unknown_api_path_keeps_its_json(self):
        response = self.client.get("/api/v1/no-such-endpoint/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), API_404)
        self.assertEqual(response["Content-Type"], "application/json")

    def test_internal_cycle_without_the_secret_stays_small(self):
        for response in (self.client.get("/internal/cycle/"), self.client.post("/internal/cycle/"),
                         self.client.post("/internal/cycle/", HTTP_X_CYCLE_SECRET="wrong")):
            self.assert_small(response, 404)
        self.assertEqual(self.client.post("/internal/cycle/").content, self.client.get("/internal/nope/").content)

    def test_machine_and_file_paths_stay_small(self):
        for p in ("/hooks/nope/", "/internal/nope/", "/favicon.ico", "/robots.txt", "/org/assets/nope.svg",
                  "/donor/assets/nope.png", "/static/x.css", "/media/x.png", "/org/reports/nope.csv"):
            with self.subTest(path=p):
                self.assert_small(self.client.get(p), 404)


@override_settings(ROOT_URLCONF=__name__)
class ServerErrorTests(PageChecks, SimpleTestCase):
    """SimpleTestCase: any database query fails the test, so these pages render without one."""

    def setUp(self):
        self.client.raise_request_exception = False

    def test_a_web_error_is_branded(self):
        with self.assertLogs("django.request", "ERROR"):
            response = self.client.get("/boom/")
        self.assertEqual(response.status_code, 500)
        for words in BRANDED_500:
            self.assertContains(response, words, status_code=500)
        page = response.content.decode()
        self.assertLess(page.index("حدث خطأ عندنا"), page.index("Something went wrong"))
        self.assert_page_headers(response)

    def test_an_api_error_keeps_its_json(self):
        with self.assertLogs("django.request", "ERROR"):
            response = self.client.get("/api/v1/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), API_500)

    def test_a_hook_error_stays_small(self):
        with self.assertLogs("django.request", "ERROR"):
            self.assert_small(self.client.get("/hooks/boom/"), 500)

    def test_renders_with_the_database_down_and_no_context_processor(self):
        def down(*args, **kwargs):
            raise AssertionError("the 500 page touched the database")
        templates = [{**settings.TEMPLATES[0], "OPTIONS": {**settings.TEMPLATES[0]["OPTIONS"], "context_processors": [
            "yawmiyati.tests.test_web_pages.no_context_processor"]}}]
        with mock.patch("django.db.backends.base.base.BaseDatabaseWrapper.ensure_connection", down), \
                override_settings(TEMPLATES=templates):
            response = error_views.server_error(RequestFactory().get("/boom/"))
        self.assertEqual(response.status_code, 500)
        for words in BRANDED_500:
            self.assertIn(words, response.content.decode())
        self.assertNotIn("csrfmiddlewaretoken", response.content.decode())

    def test_nothing_from_the_request_is_used(self):
        a = error_views.server_error(RequestFactory().get("/boom/?x=<b>"))
        b = web.server_error_page()
        self.assertEqual(a.content, b.content)

    def test_a_broken_template_falls_back_to_plain_text(self):
        with mock.patch("yawmiyati.web.loader.get_template", side_effect=Exception("gone")), \
                self.assertLogs("yawmiyati.web", "ERROR"):
            response = web.server_error_page()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.content, b"<h1>Server Error (500)</h1>")


def no_context_processor(request):
    raise AssertionError("the 500 page ran a context processor")


class RaisedNotFoundTests(SimpleTestCase):
    def test_the_handler_itself_reads_only_the_path(self):
        request = RequestFactory().get("/somewhere/", HTTP_COOKIE="sessionid=x")
        self.assertEqual(error_views.not_found(request, Http404()).content, web.not_found_page().content)
