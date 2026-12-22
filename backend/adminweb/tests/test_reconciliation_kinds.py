"""The reconciliation page for the two money records that run on production: weekly statements (the institution
pays) and the fund's daily support. One line names the kind; only its columns appear; a mismatch is shown first; the
CSV has the page's columns and rows, money in shekels; both read in English."""
import csv
import io

from adminweb.tests.helpers import PASSWORD, make_admin, password_sign_in
from fund.models import DailyPayment
from fund.tests.test_daily import D1, PAST, DailyBase
from fund import daily
from programmes.models import StatementLine
from adminweb.reconciliation import signed_shekels
from programmes.tests.test_week_reconciliation import WEEK1, Base as StatementBase


def parse(response):
    lines = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    return [dict(zip(lines[0], line)) for line in lines[1:]], lines[0]


class PageChecks:
    """Shared by both kinds: the page against its CSV, row for row and column for column."""
    money = ()

    def check_csv(self, url, file_url, kind, columns):
        page = self.client.get(url).context
        rows, header = parse(self.client.get(file_url))
        self.assertEqual([h for h in header if h not in ("programme_id", "programme", "kind", "week_start",
                                                          "business_id", "business", "references", "mismatch")],
                         [f"{c}_ils" if c in self.money else c for c in columns])
        shown = page["result"]["rows"] + [page["result"]["total"]]
        self.assertEqual(len(rows), len(shown))
        for line, row in zip(rows, shown):
            self.assertEqual(line["kind"], kind)
            self.assertEqual(line["business"], "TOTAL" if row is page["result"]["total"] else row["name"])
            for c, value in zip(columns, row["figures"]):
                cell = line[f"{c}_ils" if c in self.money else c]
                self.assertEqual(cell, "" if value is None else (str(signed_shekels(value)) if c in self.money
                                                                 else str(value)), c)
            self.assertEqual(bool(line["mismatch"]), row["mismatch"])


class StatementsPageTests(PageChecks, StatementBase):
    money = ("rate", "amount_due", "paid", "still_open")
    columns = ("verified_days", "other_proof_days", "pending_days", "adjustment_days", "rate", "amount_due", "paid",
               "still_open")

    def setUp(self):
        super().setUp()
        password_sign_in(self, make_admin().phone, PASSWORD)
        self.url = f"/ops/programmes/reconciliation/?programme={self.p.pk}&week={WEEK1.isoformat()}"
        self.file_url = self.url.replace("/reconciliation/?", "/reconciliation/file/?")

    def test_the_kind_line_and_its_columns(self):
        r = self.client.get(self.url)
        self.assertContains(r, "الكشوف الأسبوعية: المؤسسة تدفع حصة الدعم")
        self.assertEqual(r.context["columns"], ["أيام موثّقة", "أيام بإثبات آخر", "أيام معلّقة", "أيام مرحّلة",
                                                "حصة اليوم", "المستحق", "المدفوع", "ما زال مفتوحًا"])
        self.assertNotContains(r, "المحجوز")
        self.assertContains(r, "كل الصفوف متطابقة")
        self.assertContains(r, "INST-REF-1")

    def test_a_mismatch_first_and_the_csv_is_the_page(self):
        StatementLine.objects.filter(business=self.b).delete()  # nothing frozen for b
        StatementLine.objects.filter(business=self.a).update(amount_due=1)  # paid more than due: -49.99 open
        r = self.client.get(self.url)
        self.assertIn("-49.99", r.content.decode().replace("٫", ".").translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")))
        first = r.context["result"]["rows"][0]
        self.assertTrue(first["mismatch"])
        self.assertEqual(first["name"], self.a.legal_name)
        self.check_csv(self.url, self.file_url, "statements", self.columns)

    def test_english(self):
        r = self.client.get(self.url + "&lang=en")
        self.assertContains(r, "Weekly statements: the institution pays")
        self.assertContains(r, "Carried days")


class DailyPageTests(PageChecks, DailyBase):
    money = ("owed", "reserved", "paid", "came_back", "still_open")
    columns = ("days", "owed", "reserved", "paid", "came_back", "still_open")

    def setUp(self):
        super().setUp()
        self.work(self.worker())
        daily.record_payment(self.p, self.b, D1, "JP-DAY-9", self.admin)
        password_sign_in(self, make_admin("+970599900009").phone, PASSWORD)
        self.url = f"/ops/programmes/reconciliation/?programme={self.p.pk}&week={PAST.isoformat()}"
        self.file_url = self.url.replace("/reconciliation/?", "/reconciliation/file/?")

    def test_the_kind_line_its_columns_and_the_week_only_figures(self):
        r = self.client.get(self.url)
        self.assertContains(r, "الدعم اليومي من صندوق وَثْب")
        self.assertContains(r, "JP-DAY-9")
        row, total = r.context["result"]["rows"][0], r.context["result"]["total"]
        self.assertEqual((row["cells"][2], row["cells"][4]), ("—", "—"))  # reserved and came back: the week only
        self.assertNotEqual(total["cells"][2], "—")
        self.assertContains(r, "كل الصفوف متطابقة")

    def test_a_mismatch_first_and_the_csv_is_the_page(self):
        DailyPayment.objects.update(reference="")
        r = self.client.get(self.url)
        self.assertTrue(r.context["result"]["rows"][0]["mismatch"])
        self.assertIn("دفعة بلا رقم تحويل.", r.context["result"]["rows"][0]["reasons"])
        self.check_csv(self.url, self.file_url, "daily", self.columns)

    def test_english(self):
        r = self.client.get(self.url + "&lang=en")
        self.assertContains(r, "Daily support from the Wathb Fund")
        self.assertContains(r, "Transfer reference")
