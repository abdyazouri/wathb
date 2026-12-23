"""The isolated /org/ demo: seed_org_demo's numbers (through the dashboard's own code) and DEMO_MODE's limits."""
import datetime
from collections import Counter

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from django.test import TestCase, override_settings

from disputes.models import Dispute, DisputeStatus
from programmes import ledger as L
from programmes import views
from programmes.i18n import text
from programmes.management.commands import seed_org_demo as demo
from programmes.models import InstitutionMember, MemberRole

LOGIN = "presenter@wathb.invalid"
PASSWORD = "demo-password-for-tests"
FINANCE_LOGIN = "finance@wathb.invalid"
FINANCE_PASSWORD = "finance-password-for-tests"

DEMO_SETTINGS = dict(
    DEMO_MODE=True,
    ROOT_URLCONF="yawmiyati.demo_urls",
    MIDDLEWARE=[settings.MIDDLEWARE[0], "programmes.demo.DemoModeMiddleware", *settings.MIDDLEWARE[1:]],
    TEMPLATES=[{**settings.TEMPLATES[0], "OPTIONS": {**settings.TEMPLATES[0]["OPTIONS"], "context_processors": [
        *settings.TEMPLATES[0]["OPTIONS"]["context_processors"], "programmes.demo.demo_mode"]}}],
)


@override_settings(ELIGIBILITY_HASH_KEY="test-demo-key")
class SeedNumbersTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.programme = demo.build("جمعية للاختبار", LOGIN, PASSWORD, demo.DEFAULT_PROGRAMME_NAME,
                                   FINANCE_LOGIN, FINANCE_PASSWORD)

    def test_the_reserved_balance_walk_has_its_programme(self):
        """«وَثْب يدفع عنكم» with «مخبز السنابل»: running, funded, open to every verified worker, its own institution
        (the association's /org/ demo is unchanged), its first week in six days, the demo clock ready."""
        from programmes.models import Programme
        from reserve.demo import PROGRAMME_NAME
        p = Programme.objects.get(name=PROGRAMME_NAME)
        self.assertEqual((p.payer, p.eligibility, p.category), ("WATHB", "OPEN", "FOOD"))
        self.assertIsNotNone(p.wathb_funded_on)
        self.assertNotEqual(p.institution_id, self.programme.institution_id)
        self.assertEqual([m.business.legal_name for m in p.memberships.select_related("business")], ["مخبز السنابل"])
        self.assertEqual((p.start_date - timezone.localdate()).days, 6)
        self.assertTrue(hasattr(p, "demo_clock"))

    def check_numbers(self, today=None):
        ledger = L.Ledger(self.programme, today)
        c = L.count(ledger.days)
        self.assertEqual((c.total, c.verified, c.other_proof, c.pending), (113, 104, 5, 4))
        self.assertEqual(dict(c.other_by_proof), {"ADMIN_PHONE": 3, "DISPUTE_RESOLVED": 2})
        self.assertEqual((c.awaiting_ack, c.open_dispute), (2, 2))
        self.assertEqual(L.eligible_stats(self.programme, ledger.days),
                         {"listed": 24, "registered": 24, "worked": 24, "min_days": 4, "max_days": 5})
        self.assertEqual(len({d.business_id for d in ledger.days}), 6)
        self.assertEqual(c.wages_paid, 109 * 4000)
        self.assertEqual((ledger.total_due, ledger.total_paid, ledger.budget_used), (208000, 156000, 208000))
        # 2,080 of 18,000 is 11.6%: the dashboard rounds down and shows 11٪ (the example report says 12%).
        self.assertEqual(ledger.budget_percent, 11)
        per_week = Counter(d.week for d in ledger.days if d.kind == L.VERIFIED)
        self.assertEqual([per_week[w] for w in ledger.weeks], [27, 23, 28, 26])
        self.assertEqual([sum(line.amount_due for line in ledger.week_lines(w)) for w in ledger.weeks],
                         [54000, 46000, 56000, 52000])
        return ledger, c

    def test_dashboard_numbers(self):
        self.check_numbers()

    def test_numbers_do_not_drift_with_the_date(self):
        for later in (datetime.date(2026, 12, 6), datetime.date(2027, 1, 15), datetime.date(2028, 6, 1)):
            with self.subTest(later=later):
                self.check_numbers(later)

    def test_attention_items(self):
        ledger, c = self.check_numbers(datetime.date(2026, 12, 6))
        t = text("ar")
        items = [label for label, _ in views._attention(t, views.Fmt("ar"), ledger, c)]
        self.assertEqual(items, [
            t["att_disputes"].format(n="٢"),  # two open disputes
            t["att_unpaid"].format(n="٦"),  # the W4 statement: six lines (businesses) awaiting payment
            t["att_unconfirmed"].format(n="٢"),  # W3: B2 and B5
            t["att_awaiting"].format(n="٢"),  # the dashboard also lists the two days awaiting the worker
        ])

    def test_november_report_matches_the_dashboard(self):
        for today in (None, datetime.date(2027, 3, 1)):
            with self.subTest(today=today):
                ledger = L.Ledger(self.programme, today)
                november = views._report(self.programme, ledger, datetime.date(2026, 11, 1))
                self.assertEqual((november["recorded"], november["verified"], november["other"], november["pending"]),
                                 (113, 104, 5, 4))
                self.assertEqual((november["wages"], november["support_due"], november["support_paid"]),
                                 (436000, 208000, 156000))
                self.assertEqual((november["workers"], november["businesses"]), (24, 6))
                december = views._report(self.programme, ledger, datetime.date(2026, 12, 1))
                self.assertEqual((december["recorded"], december["support_due"]), (0, 0))

    def test_payments_and_weeks(self):
        ledger = L.Ledger(self.programme)
        statuses = {w: Counter(line.status for line in ledger.week_lines(w)) for w in ledger.weeks}
        self.assertEqual(statuses[ledger.weeks[0]], Counter({"CONFIRMED": 6}))
        self.assertEqual(statuses[ledger.weeks[1]], Counter({"CONFIRMED": 6}))
        self.assertEqual(statuses[ledger.weeks[2]], Counter({"CONFIRMED": 4, "PENDING": 2}))
        self.assertEqual(statuses[ledger.weeks[3]], Counter({L.AWAITING_PAYMENT: 6}))
        unconfirmed = sorted(line.business_name for line in ledger.week_lines(ledger.weeks[2]) if line.status == "PENDING")
        self.assertEqual(unconfirmed, sorted(["بقالة الصفا", "مغسلة الندى"]))
        paid_on = {line.payment.recorded_at.date() for line in ledger.lines.values() if line.payment}
        self.assertEqual(paid_on, {datetime.date(2026, 11, 15), datetime.date(2026, 11, 22), datetime.date(2026, 11, 29)})
        self.assertEqual(L.current_week(self.programme), ledger.weeks[3])

    def test_disputes_and_dates(self):
        disputes = Counter(Dispute.objects.filter(assignment__job__programme=self.programme).values_list("status", flat=True))
        self.assertEqual(disputes, Counter({DisputeStatus.RESOLVED: 2, DisputeStatus.OPEN: 2}))
        days = L.days(self.programme)
        self.assertEqual(len(days), len({(d.worker_id, d.work_date) for d in days}), "nobody works twice on a date")
        self.assertTrue(all(d.work_date.weekday() != 4 for d in days), "no work on Fridays")
        self.assertTrue(all(d.work_date.month == 11 for d in days), "every work day is in November")
        week4 = {d.work_date for d in days if d.week == datetime.date(2026, 11, 28)}
        self.assertEqual(week4, {datetime.date(2026, 11, 28), datetime.date(2026, 11, 29), datetime.date(2026, 11, 30)})
        fixed = sorted((d.work_date, d.pending_reason) for d in days if d.kind == L.PENDING)
        self.assertEqual(fixed, [(datetime.date(2026, 11, 24), L.OPEN_DISPUTE), (datetime.date(2026, 11, 28), L.OPEN_DISPUTE),
                                 (datetime.date(2026, 11, 29), L.AWAITING_ACK), (datetime.date(2026, 11, 30), L.AWAITING_ACK)])

    def test_manager_and_finance_can_sign_in(self):
        members = {m.role: m for m in InstitutionMember.objects.filter(institution=self.programme.institution)
                   .select_related("user")}  # the demo institution's (the sample has its own)
        self.assertEqual(members[MemberRole.MANAGER].user.email, LOGIN)
        self.assertEqual(members[MemberRole.MANAGER].display_name, "مدير البرنامج (حساب العرض)")
        self.assertTrue(members[MemberRole.MANAGER].user.check_password(PASSWORD))
        self.assertFalse(members[MemberRole.ME].user.has_usable_password())
        self.assertEqual(members[MemberRole.FINANCE].user.email, FINANCE_LOGIN)
        self.assertEqual(members[MemberRole.FINANCE].display_name, "موظف المالية (مثال)")
        self.assertTrue(members[MemberRole.FINANCE].user.check_password(FINANCE_PASSWORD))
        self.assertEqual(self.programme.donor, "")

    def test_dashboard_page(self):
        self.client.post("/org/login/", {"email": LOGIN, "password": PASSWORD})
        response = self.client.get("/org/")
        self.assertEqual(response.status_code, 200)
        values = [card["value"] for card in response.context["cards"]]
        self.assertEqual(values[:3], ["١٠٤", "٥", "٤"])
        self.assertEqual(values[3], "٤٬٣٦٠ ₪")
        self.assertEqual(values[6], "٢٬٠٨٠ ₪")
        self.assertEqual([c["value"] for c in response.context["chart"]], ["٢٧", "٢٣", "٢٨", "٢٦"])

    def test_finance_records_the_week_4_payment(self):
        self.client.post("/org/login/", {"email": FINANCE_LOGIN, "password": FINANCE_PASSWORD})
        self.assertRedirects(self.client.get("/org/"), "/org/statements/", fetch_redirect_response=False)
        line = L.Ledger(self.programme).week_lines(datetime.date(2026, 11, 28))[0]
        response = self.client.post("/org/statements/", {"week": "2026-11-28", "business": line.business_id,
                                                         "reference": "TRF-LIVE-01"})
        self.assertEqual(response.status_code, 200)
        paid = L.Ledger(self.programme).line(datetime.date(2026, 11, 28), line.business_id)
        self.assertEqual((paid.payment.amount, paid.payment.reference), (line.amount_due, "TRF-LIVE-01"))


class DemoModeTests(TestCase):
    def test_seed_refused_outside_demo_mode(self):
        with self.assertRaises(CommandError):
            call_command("seed_org_demo")

    @override_settings(**DEMO_SETTINGS)
    def test_seed_refused_on_postgresql(self):
        with self.assertRaises(CommandError):
            call_command("seed_org_demo")

    @override_settings(**DEMO_SETTINGS)
    def test_only_org_pages_and_the_api_are_served(self):
        for path in ("/django-admin/", "/django-admin/login/", "/observer/", "/observer/login/", "/static/x.css"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        # The mobile API is served for the iPhone demo build (its own rules: sign-in needed, POST only, ...).
        for path, code in (("/api/v1/jobs/", 401), ("/api/v1/auth/login/", 405), ("/api/v1/app/config/", 200),
                           ("/api/v1/org/me/", 401), ("/api/v1/admin/programmes/", 401)):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, code)
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
        self.assertIs(self.client.get("/api/v1/app/config/").data["demo_mode"], True)
        home = self.client.get("/")  # the same home page as the real service, with the demo banner
        self.assertContains(home, '<a class="btn" href="/org/login/?lang=ar">دخول المؤسسات</a>')
        self.assertContains(home, "حساب عرض ببيانات تجريبية، وليس حسابًا حقيقيًا")
        self.assertEqual(home["X-Robots-Tag"], "noindex, nofollow")
        # A page the demo hides answers like one that never existed: the same branded 404.
        self.assertEqual(self.client.get("/observer/").content, self.client.get("/no-such-page/").content)
        self.assertContains(self.client.get("/observer/"), "الصفحة غير موجودة", status_code=404)
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.content, b"User-agent: *\nDisallow: /\n")
        self.assertEqual(self.client.get("/org/assets/fonts.css").status_code, 200)

    @override_settings(**DEMO_SETTINGS)
    def test_banner_on_sign_in(self):
        response = self.client.get("/org/login/")
        self.assertContains(response, "حساب عرض ببيانات تجريبية، وليس حسابًا حقيقيًا")
        self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")

    def test_no_banner_outside_demo_mode(self):
        self.assertNotContains(self.client.get("/org/login/"), "حساب عرض ببيانات تجريبية")
