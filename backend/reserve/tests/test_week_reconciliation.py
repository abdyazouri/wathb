"""The weekly reconciliation of the reserved balance (reserve.week_reconciliation): a healthy week adds up with no
mismatch; a row whose records and ledger entries disagree is named a mismatch, with its reason, and sorted first; the
total line is recomputed from the whole week and equals the sum of the rows."""
from django.test import TestCase

from assignments.views import _create_wage_obligation
from reserve import ledger, sending
from reserve import week_reconciliation as R
from reserve.models import EntryKind, PayoutStatus, PayoutTransfer, ReserveEntry, ReserveSeat, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, PastWeekFixture
from reserve.tests.test_weeks import ON


@ON
class WeekReconciliationTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(members=2)
        a, b = self.members
        for business in (a, a, b):
            _create_wage_obligation(self.assignment(business=business))
        self.first = WagePayout.objects.filter(seat__business=a).order_by("pk").first()
        sending.sent(self.first, "JP-OUT-1", fee=0, actor=self.admin)

    def rows(self):
        return {r.business_id: r for r in R.week(self.week)["rows"]}

    def test_a_healthy_week_adds_up(self):
        result = R.week(self.week)
        self.assertEqual(result["mismatches"], 0, [(r.name, r.reasons) for r in result["rows"]])
        a = self.rows()[self.members[0].pk].figures
        share = self.seats[0].share
        self.assertEqual((a["days"], a["owed"], a["paid"], a["reserved"]), (2, 2 * SHARE_PER_DAY, SHARE_PER_DAY,
                                                                              share))
        self.assertEqual(a["reserved"], a["paid"] + a["came_back"] + a["still_open"])
        self.assertEqual(result["total"].figures, result["summed"])
        self.assertFalse(result["total"].reasons)
        self.assertFalse(result["support"]["over"])

    def test_a_sent_payout_without_its_ledger_entry_is_a_mismatch_shown_first(self):
        ReserveEntry.objects.filter(kind=EntryKind.PAYOUT, payout=self.first).delete()
        result = R.week(self.week)
        first = result["rows"][0]
        self.assertEqual(first.business_id, self.members[0].pk)
        self.assertEqual(first.reasons, ["paid_ledger", "held_ledger"])
        self.assertEqual(result["mismatches"], 1)
        self.assertFalse(self.rows()[self.members[1].pk].reasons)

    def test_a_sent_payout_without_a_transfer_and_a_short_day(self):
        PayoutTransfer.objects.filter(payout=self.first).delete()
        other = WagePayout.objects.filter(seat__business=self.members[1]).get()
        WagePayout.objects.filter(pk=other.pk).update(status=PayoutStatus.SHORT)
        rows = self.rows()
        self.assertIn("no_transfer", rows[self.members[0].pk].reasons)
        self.assertIn("short", rows[self.members[1].pk].reasons)

    def test_a_hold_with_no_payout_behind_it_breaks_the_balance(self):
        account = ledger.account_for(self.p, self.members[1], lock=False)
        ReserveEntry.objects.create(account=account, kind=EntryKind.HOLD, amount=500, seat=self.seats[1])
        reasons = self.rows()[self.members[1].pk].reasons
        self.assertIn("balance", reasons)

    def test_the_seat_record_disagreeing_with_its_entries(self):
        ReserveSeat.objects.filter(pk=self.seats[1].pk).update(used=1)
        self.assertIn("used", self.rows()[self.members[1].pk].reasons)

    def test_an_entry_on_another_business_account(self):
        account = ledger.account_for(self.p, self.members[1], lock=False)
        ReserveEntry.objects.create(account=account, kind=EntryKind.UNCOMMIT, amount=1, seat=self.seats[0])
        self.assertIn("other_account", self.rows()[self.members[0].pk].reasons)
