"""Supported opportunities in a reserved week: only with a funded seat (a member, or a week-only replacement), on the
week's work days, at the reference wage, within the seat's capacity for the day; never in a week that does not run;
days no reserved week concerns keep the current rules; fund.daily leaves the reserved days to the payouts."""
import datetime

from django.test import TestCase

from fund import daily
from programmes.tests.helpers import make_day
from reserve import linking
from reserve.models import ReserveSeat, WeekStatus
from reserve.tests.helpers import DAY, WAGE, WeekFixture
from reserve.tests.test_weeks import ON


@ON
class LinkingTests(WeekFixture, TestCase):
    def setUp(self):
        self.wathb_setup(members=2)

    def workday(self, offset=0):
        day = self.start + datetime.timedelta(days=offset)
        return day + DAY if day.weekday() == 4 else day

    def test_only_with_a_funded_seat_at_the_reference_wage_within_capacity(self):
        a, b = self.members
        week = self.run_week(funded=[a])
        self.assertEqual(week.status, WeekStatus.RUNNING)
        day = self.workday()
        self.assertEqual(self.job(a, day, workers=2).programme, self.p)
        self.assertIsNone(self.job(a, day, workers=1).programme)  # capacity 2 already taken that day
        self.assertIsNone(self.job(a, self.workday(1), wage=WAGE + 500).programme)  # above the reference wage
        self.assertIsNone(self.job(a, self.workday(1), workers=3).programme)
        self.assertIsNone(self.job(b, day).programme)  # a member whose seat is not funded
        friday = next(self.start + DAY * i for i in range(7) if (self.start + DAY * i).weekday() == 4)
        self.assertIsNone(self.job(a, friday).programme)

    def test_a_week_only_replacement_is_supported_that_week(self):
        a, b = self.members
        idle = self.business("بديلة")
        week = self.run_week(funded=[a])
        seat = ReserveSeat.objects.get(week=week, replaces__business=b)
        self.assertEqual(seat.business, idle)
        from reserve import ledger
        from reserve.models import EntryKind
        from django.db import transaction
        from reserve import weeks
        with transaction.atomic():
            account = ledger.account_for(self.p, idle)
            ledger.move(account, EntryKind.TOPUP, seat.requested, self.admin)
            self.assertTrue(weeks.try_fund(seat, account, self.admin))
        self.assertEqual(self.job(idle, self.workday()).programme, self.p)
        self.assertIsNone(self.job(idle, self.start + 8 * DAY).programme)  # not in the next week

    def test_never_in_a_week_that_does_not_run(self):
        from programmes.models import ProgrammeMoney
        ProgrammeMoney.objects.filter(programme=self.p).update(amount=1)
        week = self.run_week()
        self.assertEqual(week.status, WeekStatus.NOT_RUNNING)
        self.assertEqual(linking.decide(self.members[0], self.workday()), linking.NO)
        self.assertIsNone(self.job(self.members[0], self.workday()).programme)

    def test_days_no_reserved_week_concerns_keep_the_current_rules(self):
        self.assertIsNone(linking.decide(self.members[0], self.start - 30 * DAY))

    def test_fund_daily_leaves_the_reserved_days(self):
        a = self.members[0]
        self.run_week(funded=[a])
        day = self.workday()
        make_day(self.p, a, self.worker(), day, "VERIFIED_PAID", "WORKER_ACK")
        self.assertEqual(daily.business_days([self.p], day, day), [])


class OffTests(WeekFixture, TestCase):
    def test_nothing_decided_while_off(self):
        self.wathb_setup(members=1)
        self.assertIsNone(linking.decide(self.members[0], self.start))


