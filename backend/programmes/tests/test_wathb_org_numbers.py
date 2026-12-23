"""«وَثْب يدفع عنكم» on the institution's pages and API: every support amount comes from fund.daily (wathb_support),
the same rule as the admin panel's summary, so days proven by a phone call or a resolved dispute count, the
institution is never asked to record a payment, and nothing is negative. Open programmes have no list. Days stay the
ledger's: only WORKER_ACK is a verified day."""
import csv
import io
import re
from html import unescape

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from fund import daily
from fund.models import DailyPayment
from programmes import wathb, wathb_support
from programmes.models import BusinessConfirmation, Eligibility, MemberRole
from programmes.summary import summary
from programmes.tests.helpers import make_day, make_member, make_programme
from programmes.tests.test_wathb_daily import DAY, TODAY, WathbBase
from programmes.views import Fmt

PASSWORD = "Strong-Pass-2026!"
AR = Fmt("ar")


class WathbNumbersBase(WathbBase):
    """Week 1 of an OPEN «وَثْب يدفع عنكم» programme (rate 25 ₪, two businesses of capacity 2):
    - منشأة 1, day 2: two WORKER_ACK days, paid 50 ₪;
    - منشأة 2, day 2: one ADMIN_PHONE and one DISPUTE_RESOLVED day, paid 50 ₪;
    - منشأة 1, day 3: one WORKER_ACK day, ready, not paid yet (25 ₪).
    Due 125 ₪, paid 100 ₪. The ledger alone would say due 75 ₪ (verified days only) and paid 0."""

    def setUp(self):
        self.fixture()
        self.programme.eligibility = Eligibility.OPEN
        self.programme.save(update_fields=["eligibility"])
        self.members = {role: make_member(self.programme, role, email=f"{role.lower()}-num@example.org",
                                          password=PASSWORD)
                        for role in (MemberRole.MANAGER, MemberRole.FINANCE)}
        wathb.record_incoming(self.programme, self.budget, self.start - DAY, "BANK-1", self.admin)
        self.funded_from(self.start)
        b1, b2 = self.businesses
        self.day2, self.day3 = self.start + DAY, self.start + 2 * DAY
        for business, proofs in ((b1, ("WORKER_ACK", "WORKER_ACK")), (b2, ("ADMIN_PHONE", "DISPUTE_RESOLVED"))):
            for proof in proofs:
                make_day(self.programme, business, self.worker(), self.day2, "VERIFIED_PAID", proof)
            daily.record_payment(self.programme, business, self.day2, f"JP-{business.pk}", self.admin)
        make_day(self.programme, b1, self.worker(), self.day3, "VERIFIED_PAID", "WORKER_ACK")

    def page(self, name, role=MemberRole.MANAGER, query=""):
        self.client.logout()
        self.client.post(reverse("programmes:login"), {"email": self.members[role].user.email, "password": PASSWORD})
        response = self.client.get(reverse(f"programmes:{name}") + query)
        self.assertEqual(response.status_code, 200)
        return unescape(response.content.decode())

    def end_programme(self):
        self.programme.end_date = TODAY - DAY
        self.programme.save(update_fields=["end_date"])


class HelperTests(WathbNumbersBase, TestCase):
    def test_the_same_totals_as_fund_daily(self):
        support = wathb_support.Support(self.programme)
        self.assertEqual((support.due(), support.paid()), (12_500, 10_000))
        totals = daily.totals(self.programme)
        self.assertEqual((support.due(), support.paid()), (totals["due"], totals["paid"]))
        self.assertEqual(support.week(self.start), (12_500, 10_000))
        self.assertEqual(dict(support.due_by_business()), {self.businesses[0].pk: 7_500, self.businesses[1].pk: 5_000})
        self.assertEqual(support.month(self.day2.replace(day=1))[0] + support.month(
            (self.day2.replace(day=28) + 4 * DAY).replace(day=1))[0], 12_500)

    def test_an_institution_paid_programme_has_none(self):
        self.assertIsNone(wathb_support.for_programme(make_programme(name="Other")))


class DashboardTests(WathbNumbersBase, TestCase):
    def test_support_card_workers_card_and_attention(self):
        page = self.page("dashboard")
        self.assertIn(AR.money(12_500), page)  # (a) due
        self.assertIn(f"المدفوع منها {AR.money(10_000)}", page)
        self.assertNotIn("كشوف أسابيع انتهت ولم تُسجَّل دفعتها", page)  # (b)
        self.assertNotIn("مؤهلًا", page)  # (c) an open programme has no list
        self.assertIn(f"أقل عدد أيام {AR.n(1)} · أكثر عدد {AR.n(1)}", page)
        self.assertIn(f"{AR.n(62)}٪", page)  # budget used = due / budget = 12,500 / 20,000

    def test_a_business_that_did_not_receive(self):
        DailyPayment.objects.filter(business=self.businesses[1]).update(
            business_status=BusinessConfirmation.NOT_RECEIVED)
        self.assertIn(f"منشآت قالت إنها لم تستلم الدفعة: {AR.n(1)}", self.page("dashboard"))

    def test_the_budget_stops_warning_once_ended(self):
        self.programme.support_budget = 12_500
        self.programme.save(update_fields=["support_budget"])
        page = self.page("dashboard")
        self.assertIn("تجاوز المستحق ميزانية الدعم", page)
        self.assertIn('class="bar warn"', page)
        self.end_programme()
        page = self.page("dashboard")
        self.assertNotIn("تجاوز المستحق ميزانية الدعم", page)
        self.assertNotIn('class="bar warn"', page)

    def test_before_the_start_and_before_the_money(self):
        later = make_programme(institution=self.programme.institution, name="Later", payer=self.programme.payer,
                               start=TODAY + 10 * DAY, support_budget=20_000)
        self.client.logout()
        self.client.post(reverse("programmes:login"), {"email": self.members[MemberRole.MANAGER].user.email,
                                                       "password": PASSWORD})
        page = unescape(self.client.get(reverse("programmes:dashboard") + f"?programme={later.pk}").content.decode())
        self.assertIn(f"يبدأ البرنامج في {AR.date(later.start_date)}", page)
        self.assertNotIn("الأسبوع ١ من", page)
        self.assertIn(f"ننتظر تحويلكم: بقي {AR.money(20_000)} من {AR.money(20_000)}.", page)
        self.assertRegex(page, r'<a href="/org/balance/">ننتظر تحويلكم')


class OtherPagesTests(WathbNumbersBase, TestCase):
    def test_statements_never_negative(self):
        page = self.page("statements", MemberRole.FINANCE, f"?week={self.start.isoformat()}")
        self.assertIn(f"بانتظار الدفع {AR.money(2_500)}", page)  # (e) 125 due, 100 paid
        self.assertIn(f"مدفوع {AR.money(10_000)}", page)
        self.assertNotIn("-", re.search(r"مستحق الأسبوع[^<]*", page).group(0))

    def test_day_log_shows_the_share_wathb_paid(self):
        page = self.page("days", query="?filter=ADMIN_PHONE")
        self.assertNotIn("بقرار المؤسسة", page)  # (f)
        self.assertIn(AR.money(2_500), page)
        self.client.logout()
        self.client.post(reverse("programmes:login"), {"email": self.members[MemberRole.MANAGER].user.email,
                                                       "password": PASSWORD})
        rows = list(csv.DictReader(io.StringIO(self.client.get(reverse("programmes:report-days-csv")).content
                                               .decode("utf-8-sig"))))
        self.assertEqual({r["proof"]: r["support_agorot"] for r in rows},
                         {"WORKER_ACK": "2500", "ADMIN_PHONE": "2500", "DISPUTE_RESOLVED": "2500"})

    def test_businesses(self):
        page = self.page("businesses")
        self.assertIn(AR.money(5_000), page)  # (g) منشأة 2: its two days proven otherwise
        self.assertIn(AR.money(12_500), page)
        self.assertNotIn("ولا يتقدّم لها إلا من في قائمة البرنامج", page)
        self.assertIn("ويتقدّم لها أي عامل موثّق في وَثْب", page)
        self.assertNotIn("ولا تدخل المستحق تلقائيًا", page)

    def test_workers_of_an_open_programme(self):
        page = self.page("workers")
        self.assertIn("يشارك في البرنامج كل عامل موثّق في وَثْب، ويظهر باسم مستعار.", page)  # (h)
        self.assertNotIn("قائمة المؤسسة", page)
        self.assertNotIn('type="file"', page)
        self.assertNotIn("ليس في القائمة (برنامج مفتوح)", page)
        self.assertEqual(self.client.post(reverse("programmes:workers"), {}).status_code, 403)  # no upload either

    def test_reports(self):
        self.end_programme()
        page = self.page("reports")
        self.assertIn(AR.money(12_500), page)  # (d) final: due
        self.assertIn(AR.money(10_000), page)  # paid
        summary_csv = self.client.get(reverse("programmes:report-summary-csv")).content.decode("utf-8-sig")
        self.assertIn("support_due_agorot,12500", summary_csv)
        self.assertIn("support_paid_agorot,10000", summary_csv)
        printed = unescape(self.client.get(reverse("programmes:report-print") + "?final=1").content.decode())
        self.assertIn(AR.money(10_000), printed)

    def test_the_return_note_only_while_something_is_left(self):
        self.end_programme()
        self.assertIn("يُعاد إليكم المتبقي حتى", self.page("balance"))  # (i)
        daily.record_payment(self.programme, self.businesses[0], self.day3, "JP-LAST", self.admin)
        left = wathb.balance(self.programme)["returnable"]
        wathb.record_return(self.programme, left, TODAY, "RET-1", self.admin)
        self.assertEqual(wathb.balance(self.programme)["returnable"], 0)
        self.assertNotIn("يُعاد إليكم المتبقي حتى", self.page("balance"))

    def test_the_balance_has_its_own_icon(self):
        page = self.page("dashboard")
        link = re.search(r'<a href="/org/balance/"[^>]*>(.*?)</a>', page, re.S).group(1)
        self.assertNotIn("M19.4 15", link)  # not the settings gear


class ApiTests(WathbNumbersBase, TestCase):
    def api(self, path, role=MemberRole.MANAGER):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.members[role].user).access_token}")
        return client.get(f"/api/v1/org/programmes/{self.programme.pk}/{path}")

    def test_summary_and_attention(self):
        s = summary(self.programme)
        self.assertEqual((s["support_due"]["amount"], s["support_paid"]["amount"]), (12_500, 10_000))
        self.assertEqual(s["attention"]["unpaid_lines"], 0)
        self.assertEqual(s["attention"]["budget_percent"], 62)

    def test_businesses_statements_days_reports(self):
        rows = {r["name"]: r["support_due"]["amount"] for r in self.api("businesses/").data}
        self.assertEqual(rows, {"منشأة 1": 7_500, "منشأة 2": 5_000})
        week = self.api(f"statements/?week={self.start.isoformat()}", MemberRole.FINANCE).data["weeks"][0]
        self.assertEqual((week["due"]["amount"], week["paid"]["amount"], week["awaiting"]["amount"]),
                         (12_500, 10_000, 2_500))
        self.assertFalse(any(line["can_pay"] for line in week["lines"]))
        days = self.api("days/?status=DISPUTE_RESOLVED").data["results"]
        self.assertEqual(days[0]["support"]["amount"], 2_500)
        self.end_programme()
        final = self.api("reports/").data["final"]
        self.assertEqual((final["support_due"]["amount"], final["support_paid"]["amount"]), (12_500, 10_000))

    def test_paying_a_line_is_refused_not_an_error(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.members[MemberRole.FINANCE].user).access_token}")
        line = f"{self.programme.pk}-{self.start:%Y%m%d}-{self.businesses[0].pk}"
        response = client.post(f"/api/v1/org/statement-lines/{line}/payment/", {"reference": "X"}, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"], "wathb_pays")
