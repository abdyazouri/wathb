"""Weekly reconciliation of the fund's daily support (programmes.week_reconciliation.daily): a clean week has no
mismatch; each check is caught: an owed day with no payment record once the week is closed, a payment with no
transfer reference, payments beyond what the week's pool holds, the week's stored figures against its pool entries,
and the week's total against the sum of its rows."""
from fund import daily, services, weekly
from fund.models import DailyPayment, EntryKind, ProgrammeWeek
from fund.tests.test_daily import D1, DAY, PAST, DailyBase
from programmes import week_reconciliation as R


class DailyReconciliationTests(DailyBase):
    def setUp(self):
        super().setUp()
        self.pw = ProgrammeWeek.objects.get(programme=self.p, week_start=PAST)
        self.work(self.worker())
        daily.record_payment(self.p, self.b, D1, "JP-DAY-1", self.admin)

    def result(self):
        return R.daily(self.p, PAST)

    def row(self):
        return next(r for r in self.result()["rows"] if r.business_id == self.b.pk)

    def test_the_kind_and_a_clean_settled_week(self):
        weekly.settle(self.pw)
        self.assertEqual(R.kind_of(self.p), R.DAILY)
        result = self.result()
        self.assertEqual(result["mismatches"], 0, [(r.name, r.reasons) for r in result["rows"]] + [result["total"].reasons])
        row = self.row()
        self.assertEqual((row.figures["days"], row.figures["owed"], row.figures["paid"], row.figures["still_open"]),
                         (1, self.p.support_rate, self.p.support_rate, 0))
        self.assertEqual(row.references, ["JP-DAY-1"])
        total = result["total"].figures
        self.assertEqual(total["reserved"] - total["came_back"], total["owed"])  # the pool keeps what was due

    def test_an_owed_day_with_no_payment_record_once_the_week_is_closed(self):
        self.work(self.worker(), day=D1 + DAY)  # ready, never paid; the week ended more than seven days ago
        self.assertIn("no_payment_record", self.row().reasons)
        self.assertEqual(self.result()["rows"][0].business_id, self.b.pk)  # shown first

    def test_a_payment_with_no_transfer_reference(self):
        DailyPayment.objects.update(reference="  ")
        self.assertIn("no_reference", self.row().reasons)

    def test_payments_beyond_what_the_pool_holds(self):
        DailyPayment.objects.update(amount=self.pw.reserved + 1)
        self.assertIn("pool_paid", self.result()["total"].reasons)

    def test_the_stored_figures_against_the_pool_entries(self):
        ProgrammeWeek.objects.filter(pk=self.pw.pk).update(reserved=self.pw.reserved + 500)
        self.assertIn("stored", self.result()["total"].reasons)

    def test_a_release_the_settlement_did_not_make(self):
        weekly.settle(self.pw)
        services.append_entry(self.p.category, EntryKind.RELEASE, 100, programme=self.p, programme_week=self.pw)
        self.assertIn("stored", self.result()["total"].reasons)

    def test_the_week_total_against_its_rows(self):
        DailyPayment.objects.create(programme=self.p, business=self.b, work_date=D1 + 2 * DAY, confirmed_workers=1,
                                    rate=self.p.support_rate, amount=self.p.support_rate, reference="ORPHAN",
                                    recorded_by=self.admin)  # a payment for a day with no work behind it
        self.assertIn("total", self.result()["total"].reasons)
