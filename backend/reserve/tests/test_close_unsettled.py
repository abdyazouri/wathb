"""A week's close never refunds what an unsettled day may still need: a day whose completion is open, awaiting
confirmation or disputed keeps its business share committed, released at the day's outcome (paid to the worker, or
back to the free balance and the refund). The SHORT case does not arise in this flow."""
import datetime

from django.test import TestCase

from assignments.models import CompletionRecord, CompletionStatus
from assignments.views import _create_wage_obligation
from disputes.models import Dispute, DisputeStatus
from programmes.models import ProgrammeBusiness
from reserve import closing, ledger
from reserve.models import PayoutStatus, ReserveRefund, ReserveSeat, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, PastWeekFixture
from reserve.tests.test_weeks import ON

H = datetime.timedelta(hours=1)


@ON
class CloseKeepsUnsettledTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        ProgrammeBusiness.objects.filter(business=self.members[0]).update(left_on=self.week.last_day)  # leaving
        self.share = self.seats[0].share
        self.task = self.assignment()
        CompletionRecord.objects.create(assignment=self.task, submitted_by=self.task.worker)  # open, unconfirmed

    def close(self):
        closing.close_weeks(self.week.closes_at + H)

    def test_the_open_day_is_kept_out_of_the_refund_then_paid_without_short(self):
        self.close()
        seat = ReserveSeat.objects.get(pk=self.seats[0].pk)
        self.assertEqual(seat.committed, SHARE_PER_DAY)
        self.assertEqual(ReserveRefund.objects.get().amount, self.share - SHARE_PER_DAY)
        CompletionRecord.objects.update(status=CompletionStatus.CONFIRMED)
        _create_wage_obligation(self.task)
        payout = WagePayout.objects.get()
        self.assertEqual(payout.status, PayoutStatus.QUEUED)  # never SHORT
        self.assertEqual(closing.release_settled(), 0)
        account = self.account()
        self.assertEqual((account.free, account.committed, account.held), (self.share - SHARE_PER_DAY, 0, SHARE_PER_DAY))
        self.assertEqual(ledger.entries_total(account), account.total)

    def test_a_dispute_keeps_it_until_settled_as_not_done_then_it_joins_the_refund(self):
        CompletionRecord.objects.update(status=CompletionStatus.DISPUTED)
        dispute = Dispute.objects.create(category="WORK_INCOMPLETE", assignment=self.task,
                                         raised_by=self.members[0].user, description="x", status=DisputeStatus.OPEN)
        self.close()
        self.assertEqual(closing.release_settled(), 0)
        self.assertEqual(ReserveSeat.objects.get(pk=self.seats[0].pk).committed, SHARE_PER_DAY)
        Dispute.objects.filter(pk=dispute.pk).update(status=DisputeStatus.RESOLVED)
        self.assertEqual(closing.release_settled(), SHARE_PER_DAY)
        refund = ReserveRefund.objects.get()  # one transfer: the due refund grows
        self.assertEqual(refund.amount, self.share)
        self.assertEqual(self.account().committed, 0)
