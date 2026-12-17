"""Closing a week and refunds: what a seat did not use goes back to the free balance; a continuing business sees it
netted in its next request; a leaving business (its membership ends, or a week-only replacement) gets a refund of its
free balance, due within 3 days of the close, to the last wallet it paid from, in one transfer, the fee taken from it
(or borne by Wathb); the business can ask for its balance back; money promised to a due refund never funds a seat;
held days stay held; the ledger always adds up and no balance goes below zero."""
import datetime

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from programmes.models import ProgrammeBusiness
from reserve import closing, ledger, weeks
from reserve.models import (
    EntryKind, OperatingEntry, RefundStatus, ReserveEntry, ReserveRefund, ReserveSeat, ReserveWeek, SeatStatus,
    WeekStatus,
)
from reserve.tests.helpers import SHARE_PER_DAY, PastWeekFixture
from reserve.tests.test_weeks import ON

H = datetime.timedelta(hours=1)
URL = "/api/v1/admin/reserve/refunds/"


@ON
class CloseTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(members=2)
        for b in self.members:
            account = self.account(b)
            account.last_source_wallet, account.last_source_provider = f"059911{b.pk:04d}", "JAWWAL_PAY"
            account.save(update_fields=["last_source_wallet", "last_source_provider"])
        _create_wage_obligation(self.assignment())  # one day used by the first business
        self.share = self.seats[0].share

    def close(self):
        return closing.close_weeks(self.week.closes_at + H)

    def test_nothing_before_the_close_time(self):
        self.assertEqual(closing.close_weeks(self.week.closes_at - H), [])
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.RUNNING)

    def test_leftovers_go_back_to_free_and_a_continuing_business_nets_them(self):
        self.close()
        week = ReserveWeek.objects.get()
        self.assertEqual(week.status, WeekStatus.CLOSED)
        a = self.account(self.members[0])
        self.assertEqual((a.free, a.committed, a.held), (self.share - SHARE_PER_DAY, 0, SHARE_PER_DAY))  # held stays
        self.assertEqual(ReserveSeat.objects.get(pk=self.seats[0].pk).status, SeatStatus.CLOSED)
        self.assertFalse(ReserveRefund.objects.exists())  # both continue in the programme
        next_start = self.start + datetime.timedelta(days=7)
        days = weeks.work_days(self.p, next_start)
        request, *_ = weeks.timeline(self.p, next_start, days)
        weeks.open_weeks(request + H)
        seat = ReserveSeat.objects.get(week__week_start=next_start, business=self.members[0])
        self.assertEqual(seat.requested, seat.share - (self.share - SHARE_PER_DAY))  # netting
        self.assertEqual(ledger.entries_total(a), a.total)

    def test_a_leaving_business_gets_its_free_balance_back(self):
        ProgrammeBusiness.objects.filter(business=self.members[1]).update(left_on=self.week.last_day)
        self.close()
        refund = ReserveRefund.objects.get()
        self.assertEqual((refund.account.business, refund.amount, refund.status, refund.reason),
                         (self.members[1], self.share, RefundStatus.DUE, "leaving"))
        self.assertEqual(refund.due_by, self.week.closes_at + datetime.timedelta(days=3))
        self.assertEqual(refund.destination_wallet, f"059911{self.members[1].pk:04d}")
        self.assertEqual(self.close(), [])  # closing again changes nothing
        self.assertEqual(ReserveRefund.objects.count(), 1)

    def test_a_week_only_replacement_is_refunded(self):
        idle = self.business("بديلة")
        with self.atomic(idle) as account:
            ledger.move(account, EntryKind.TOPUP, 3_000)
        ReserveSeat.objects.create(week=self.week, business=idle, capacity=1, share=6 * SHARE_PER_DAY,
                                   requested=6 * SHARE_PER_DAY, deadline=self.week.replacement_deadline,
                                   status=SeatStatus.EXPIRED, replaces=self.seats[1])
        self.close()
        self.assertEqual(ReserveRefund.objects.get().account.business, idle)

    def atomic(self, business):
        from contextlib import contextmanager
        from django.db import transaction

        @contextmanager
        def ctx():
            with transaction.atomic():
                yield ledger.account_for(self.p, business)
        return ctx()


@ON
class RefundTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(members=1, extra=10_000)  # 10,000 free beyond the funded seat
        account = self.account()
        account.last_source_wallet, account.last_source_provider = "0599111222", "JAWWAL_PAY"
        account.save(update_fields=["last_source_wallet", "last_source_provider"])
        self.business_api = APIClient()
        self.business_api.force_authenticate(self.members[0].user)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def ask(self):
        return self.business_api.post("/api/v1/programmes/reserve/refund/", {"programme": self.p.pk}, format="json")

    def test_the_business_asks_and_the_admin_sends_with_the_fee_taken_from_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            r = self.ask()
        self.assertEqual((r.status_code, r.data["amount"]["amount"]), (201, 10_000), r.data)
        self.assertEqual(self.ask().data["id"], r.data["id"])  # asking again: the same refund
        from django.utils import timezone
        from notifications.models import Notification
        from programmes.views import Fmt
        from reserve.models import ReserveRefund
        due_by = timezone.localtime(ReserveRefund.objects.get(pk=r.data["id"]).due_by).date()
        body = Notification.objects.get(title="إعادة رصيدكم قيد التنفيذ").body
        self.assertIn(f"في موعد أقصاه {Fmt('ar').date(due_by)}.", body)  # «٣ يناير ٢٠٢٧», never 2027-01-03
        self.assertNotIn(due_by.isoformat(), body)
        row = self.api.get(URL).data[0]
        self.assertEqual((row["destination_wallet"], row["business"]["id"]), ("0599111222", self.members[0].pk))
        sent = self.api.post(f"{URL}{row['id']}/sent/", {"reference": "JP-R-1", "fee": 100}, format="json")
        self.assertEqual((sent.status_code, sent.data["status"]), (200, "SENT"), sent.data)
        account = self.account()
        self.assertEqual((account.free, account.committed), (0, self.seats[0].share))
        kinds = dict(ReserveEntry.objects.filter(refund_id=row["id"]).values_list("kind", "amount"))
        self.assertEqual(kinds, {EntryKind.REFUND: 9_900, EntryKind.REFUND_FEE: 100})
        again = self.api.post(f"{URL}{row['id']}/sent/", {"reference": "JP-R-1", "fee": 100}, format="json")
        self.assertEqual((again.status_code, ReserveEntry.objects.filter(refund_id=row["id"]).count()), (200, 2))
        other = self.api.post(f"{URL}{row['id']}/sent/", {"reference": "JP-R-2"}, format="json")
        self.assertEqual((other.status_code, other.data["error"]), (409, "already_sent"))
        self.assertEqual(ledger.entries_total(account), account.total)
        self.assertEqual(self.ask().data["error"], "nothing")

    @override_settings(RESERVE_REFUND_FEE_BEARER="wathb")
    def test_wathb_can_bear_the_refund_fee(self):
        refund_id = self.ask().data["id"]
        self.api.post(f"{URL}{refund_id}/sent/", {"reference": "JP-R-3", "fee": 100}, format="json")
        self.assertEqual(ReserveEntry.objects.get(refund_id=refund_id).amount, 10_000)
        self.assertEqual(OperatingEntry.objects.get().amount, -100)

    def test_money_promised_to_a_due_refund_never_funds_a_seat(self):
        refund = closing.request_refund(self.p, self.members[0], self.members[0].user)
        account = self.account()
        self.assertEqual(ledger.available(account), 0)
        nxt = self.start + datetime.timedelta(days=7)
        days = weeks.work_days(self.p, nxt)
        request, *_ = weeks.timeline(self.p, nxt, days)
        weeks.open_weeks(request + H)
        seat = ReserveSeat.objects.get(week__week_start=nxt)
        self.assertEqual((seat.status, seat.requested), (SeatStatus.INVITED, seat.share))  # not netted either
        r = self.api.post(f"{URL}{refund.pk}/cancel/", {"reason": "عادت المنشأة"}, format="json")
        self.assertEqual(r.data["status"], "CANCELLED")
        self.assertEqual(ledger.available(self.account()), 10_000)

    def test_a_refund_never_takes_money_that_left_meanwhile(self):
        refund = closing.request_refund(self.p, self.members[0], self.members[0].user)
        from reserve.models import ReserveAccount
        ReserveAccount.objects.filter(pk=self.account().pk).update(free=5_000, held=5_000)  # a payout took some
        r = self.api.post(f"{URL}{refund.pk}/sent/", {"reference": "JP-R-4"}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (409, "changed"))
        self.assertEqual(self.account().free, 5_000)

    def test_a_refund_without_a_known_wallet_needs_one(self):
        from reserve.models import ReserveAccount
        ReserveAccount.objects.filter(pk=self.account().pk).update(last_source_wallet="")
        refund = closing.request_refund(self.p, self.members[0], self.members[0].user)
        self.assertEqual(self.api.post(f"{URL}{refund.pk}/sent/", {"reference": "JP-R-5"},
                                       format="json").data["error"], "destination")
        r = self.api.post(f"{URL}{refund.pk}/sent/", {"reference": "JP-R-5", "destination_wallet": "0599333444"},
                          format="json")
        self.assertEqual((r.data["status"], r.data["destination_wallet"]), ("SENT", "0599333444"))


class TurnedOffTests(PastWeekFixture, TestCase):
    """Turning the setting off stops new weeks only: a running week is paid and closes, money is refunded."""

    def test_a_running_week_goes_on_to_its_close(self):
        with self.settings(RESERVED_WAGES_ENABLED=True):
            self.past_setup(members=1, extra=1_000)
        from reserve import cycle
        from reserve.models import WagePayout
        _create_wage_obligation(self.assignment())
        self.assertEqual(WagePayout.objects.count(), 1)  # paid through the reserved balance as before
        cycle.tick(self.week.closes_at + H)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.CLOSED)
        self.assertFalse(ReserveWeek.objects.filter(week_start__gt=self.start).exists())  # no new week
        refund = closing.request_refund(self.p, self.members[0], self.members[0].user)
        self.assertEqual(refund.amount, self.seats[0].share - SHARE_PER_DAY + 1_000)
