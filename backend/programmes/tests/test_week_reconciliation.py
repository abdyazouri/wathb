"""Weekly reconciliation of the statements an institution pays (programmes.week_reconciliation.statements): a clean
week has no mismatch; each check is caught: a frozen amount that is not days × rate + adjustments, a day verified
after the freeze that no carry-over covers, a line recorded as paid with no payment, a payment for another amount,
and the statement's total against the sum of its lines."""
import datetime

from django.test import TestCase
from django.utils import timezone

from accounts.models import Role, User
from programmes import ledger as L
from programmes import services
from programmes import week_reconciliation as R
from programmes.models import StatementLine, SupportPayment, WeeklyStatement
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before

DAY = datetime.timedelta(days=1)
WEEK1 = saturday_on_or_before(timezone.localdate()) - 21 * DAY


class Base(TestCase):
    weeks = 3

    def setUp(self):
        weeks = self.weeks
        self.finance = User.objects.create_user("+970599610001", "Finance-Pass-2026", role=Role.ADMIN)
        self.p = make_programme(start=WEEK1, weeks=weeks)
        _, self.a = make_business("+970599610010", name="ورشة أ")
        _, self.b = make_business("+970599610011", name="ورشة ب")
        for business in (self.a, self.b):
            services.add_business(self.p, business, WEEK1)
        n = 0
        for business, count in ((self.a, 2), (self.b, 1)):
            for i in range(count):
                n += 1
                make_day(self.p, business, make_worker(f"+9705996101{n:02d}"), WEEK1 + i * DAY,
                         wage_status="VERIFIED_PAID", proof="WORKER_ACK")
        L.record_payment(self.p, WEEK1, self.a.pk, "INST-REF-1", self.finance)

    def result(self):
        return R.statements(self.p, WEEK1)

    def row(self, business):
        return next(r for r in self.result()["rows"] if r.business_id == business.pk)


class StatementReconciliationTests(Base):
    def test_the_kind_and_a_clean_week(self):
        self.assertEqual(R.kind_of(self.p), R.STATEMENTS)
        result = self.result()
        self.assertEqual(result["mismatches"], 0, [(r.name, r.reasons) for r in result["rows"]] + [result["total"].reasons])
        a = self.row(self.a).figures
        self.assertEqual((a["verified_days"], a["amount_due"], a["paid"], a["still_open"]),
                         (2, 2 * self.p.support_rate, 2 * self.p.support_rate, 0))
        b = self.row(self.b).figures
        self.assertEqual((b["paid"], b["still_open"]), (0, self.p.support_rate))
        self.assertEqual(self.row(self.a).references, ["INST-REF-1"])

    def test_a_frozen_amount_that_is_not_days_times_rate(self):
        StatementLine.objects.filter(business=self.a).update(amount_due=1)
        self.assertIn("frozen_amount", self.row(self.a).reasons)
        self.assertEqual(self.result()["rows"][0].business_id, self.a.pk)  # shown first

    def test_a_line_recorded_as_paid_with_no_payment(self):
        SupportPayment.objects.filter(line__business=self.a).delete()
        self.assertIn("no_payment", self.row(self.a).reasons)

    def test_a_payment_for_another_amount(self):
        SupportPayment.objects.filter(line__business=self.a).update(amount=1)
        self.assertIn("payment_amount", self.row(self.a).reasons)

    def test_the_statement_total_against_its_lines(self):
        _, outsider = make_business("+970599610020", name="خارج البرنامج")  # no membership, no days: not a row
        statement = WeeklyStatement.objects.get(programme=self.p, week_start=WEEK1)
        StatementLine.objects.create(statement=statement, business=outsider, verified_days=1, rate=self.p.support_rate,
                                     amount_due=self.p.support_rate, frozen_at=timezone.now())
        result = self.result()
        self.assertEqual(result["total"].reasons, ["total"])
        self.assertTrue(result["mismatches"])


class LateDayTests(Base):
    """One week only: a day verified after its freeze has no later open week to carry to."""
    weeks = 1

    def test_a_day_verified_after_the_freeze_that_no_carry_over_covers(self):
        make_day(self.p, self.a, make_worker("+970599610199"), WEEK1 + 3 * DAY, wage_status="VERIFIED_PAID",
                 proof="WORKER_ACK")
        self.assertIn("late_uncovered", self.row(self.a).reasons)


class CarriedTests(Base):
    def test_a_late_day_with_a_later_open_week_is_carried_not_a_mismatch(self):
        make_day(self.p, self.a, make_worker("+970599610198"), WEEK1 + 3 * DAY, wage_status="VERIFIED_PAID",
                 proof="WORKER_ACK")
        self.assertNotIn("late_uncovered", self.row(self.a).reasons)
        nxt = R.statements(self.p, WEEK1 + 7 * DAY)
        carried = next(r for r in nxt["rows"] if r.business_id == self.a.pk).figures
        self.assertEqual(carried["adjustment_days"], 1)
