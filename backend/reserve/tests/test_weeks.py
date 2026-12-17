"""Supported weeks and seats: the timeline and its limits (fund: request Monday 18:00, deadline Wednesday 18:00,
replacement Thursday 18:00, week from Saturday; «وَثْب يدفع عنكم»: any start day, 4 days / 48h / 24h / 24h, 6 work
days with Friday off); the request = share − free balance (netting); a partial payment loses the seat but keeps the
money; the automatic week-only replacement with the fewest supported days; a fund week the check does not activate
does not run and the shares stay; nothing at all while the setting is off."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from fund.models import CheckTrigger, ProgrammeWeek, WeeklyCheck
from notifications.models import Notification
from programmes.models import ProgrammeBusiness
from programmes.tests.helpers import make_day, saturday_on_or_before
from reserve import cycle, ledger, weeks
from reserve.models import EntryKind, ReserveAccount, ReserveSeat, ReserveWeek, SeatStatus, WeekStatus
from reserve.tests.helpers import DAY, SHARE_PER_DAY, SUPPORT, Fixture

ON = override_settings(RESERVED_WAGES_ENABLED=True, WATHB_MERCHANT_WALLET="0599000777")
H = datetime.timedelta(hours=1)


def gaza(day, hour=0, minute=0):
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=weeks.GAZA)


class TimelineTests(Fixture, TestCase):
    def test_a_fund_week(self):
        saturday = saturday_on_or_before(timezone.localdate()) + 21 * DAY
        p = self.programme(saturday - 7 * DAY, weeks=6, fund=True)
        days = weeks.work_days(p, saturday)
        self.assertEqual((len(days), days[0], days[-1]), (6, saturday, saturday + 5 * DAY))  # Saturday–Thursday
        request, deadline, replacement, closes = weeks.timeline(p, saturday, days)
        self.assertEqual(request, gaza(saturday - 5 * DAY, 18))      # Monday 18:00
        self.assertEqual(deadline, gaza(saturday - 3 * DAY, 18))     # Wednesday 18:00, the check
        self.assertEqual(replacement, gaza(saturday - 2 * DAY, 18))  # Thursday 18:00
        self.assertEqual(closes, gaza(saturday + 7 * DAY))           # 24h after the last work day
        self.assertTrue(weeks.limits_ok(request, replacement, days[0]))

    def test_a_wathb_week_starts_any_day_with_friday_off(self):
        tuesday = timezone.localdate() + 20 * DAY
        tuesday += datetime.timedelta(days=(1 - tuesday.weekday()) % 7)
        p = self.programme(tuesday, weeks=4)
        days = weeks.work_days(p, tuesday)
        self.assertEqual(len(days), 6)
        self.assertNotIn(4, [d.weekday() for d in days])
        request, deadline, replacement, _ = weeks.timeline(p, tuesday, days)
        self.assertEqual(gaza(tuesday) - request, datetime.timedelta(days=4))
        self.assertEqual(deadline - request, 48 * H)
        self.assertEqual(replacement - deadline, 24 * H)
        self.assertEqual(gaza(tuesday) - replacement, 24 * H)

    @override_settings(RESERVE_PAY_HOURS=24)
    def test_limits_refuse_a_late_request(self):
        tuesday = timezone.localdate() + 20 * DAY
        p = self.programme(tuesday, weeks=4)
        days = weeks.work_days(p, tuesday)
        request, _, replacement, _ = weeks.timeline(p, tuesday, days)
        self.assertFalse(weeks.limits_ok(request, replacement, days[0]))  # only 3 days before


@ON
class WathbWeekTests(Fixture, TestCase):
    def setUp(self):
        self.admin = self.make_admin()
        self.start = timezone.localdate() + 20 * DAY
        self.p = self.programme(self.start, weeks=4, support_budget=10_000_000)
        self.p.wathb_funded_on = timezone.localdate()
        self.p.save(update_fields=["wathb_funded_on"])
        from programmes.models import MoneyKind, ProgrammeMoney
        ProgrammeMoney.objects.create(programme=self.p, kind=MoneyKind.INCOMING, amount=10_000_000,
                                      on_date=timezone.localdate(), reference="IN-1", recorded_by=self.admin)
        self.a, self.b = self.business("أ"), self.business("ب")
        self.join(self.p, self.a)
        self.join(self.p, self.b)
        days = weeks.work_days(self.p, self.start)
        self.request, self.deadline, self.replacement, _ = weeks.timeline(self.p, self.start, days)

    def seat(self, business):
        return ReserveSeat.objects.get(week__programme=self.p, week__week_start=self.start, business=business)

    def test_nothing_before_the_request_time_then_the_request_with_netting(self):
        self.assertEqual(weeks.open_weeks(self.request - H), [])
        with self.atomic_account(self.a) as account:
            ledger.move(account, EntryKind.TOPUP, 10_000)  # left from an earlier week
        weeks.open_weeks(self.request + H)
        share = 2 * 6 * SHARE_PER_DAY
        self.assertEqual((self.seat(self.a).share, self.seat(self.a).requested), (share, share - 10_000))
        self.assertEqual(self.seat(self.b).requested, share)
        note = Notification.objects.get(recipient=self.a.user, notification_type="RESERVE_REQUEST")
        self.assertIn("0599000777", note.body)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.REQUESTED)

    def test_a_balance_that_covers_the_share_funds_the_seat_at_once(self):
        with self.atomic_account(self.a) as account:
            ledger.move(account, EntryKind.TOPUP, 2 * 6 * SHARE_PER_DAY + 500)
        weeks.open_weeks(self.request + H)
        seat = self.seat(self.a)
        self.assertEqual((seat.status, seat.requested, seat.committed), (SeatStatus.FUNDED, 0, seat.share))
        self.assertEqual(ReserveAccount.objects.get(business=self.a).free, 500)

    def test_partial_payment_loses_the_seat_keeps_the_money_and_a_replacement_comes(self):
        weeks.open_weeks(self.request + H)
        with self.atomic_account(self.b) as account:
            ledger.move(account, EntryKind.TOPUP, 5_000)  # not enough
            weeks.try_fund(self.seat(self.b), account)
        with self.atomic_account(self.a) as account:
            ledger.move(account, EntryKind.TOPUP, 2 * 6 * SHARE_PER_DAY)
            weeks.try_fund(self.seat(self.a), account)
        busy = self.business("مشغولة")  # supported days in the category recently: after the idle one
        idle = self.business("بلا أيام")
        past = self.programme(timezone.localdate() - 60 * DAY, weeks=4, name="قديم")
        make_day(past, busy, self.worker(), timezone.localdate() - 3 * DAY, "VERIFIED_PAID", "WORKER_ACK")
        weeks.process_deadlines(self.deadline + H)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.RUNNING)
        self.assertEqual(self.seat(self.a).status, SeatStatus.FUNDED)
        self.assertEqual(self.seat(self.b).status, SeatStatus.EXPIRED)
        self.assertEqual(ReserveAccount.objects.get(business=self.b).free, 5_000)  # stays for next week
        self.assertTrue(ProgrammeBusiness.objects.filter(programme=self.p, business=self.b).exists())  # still a member
        replacement = ReserveSeat.objects.get(replaces=self.seat(self.b))
        self.assertEqual((replacement.business, replacement.deadline), (idle, self.replacement))
        self.assertFalse(ProgrammeBusiness.objects.filter(business=idle).exists())  # that week only
        weeks.process_deadlines(self.replacement + H)  # it did not pay: lost, no further replacement
        replacement.refresh_from_db()
        self.assertEqual(replacement.status, SeatStatus.EXPIRED)
        self.assertEqual(ReserveSeat.objects.filter(replaces=replacement).count(), 0)
        self.assertTrue(Notification.objects.filter(recipient=self.b.user, notification_type="RESERVE_SEAT_LOST"))

    def test_a_week_the_money_does_not_cover_does_not_run(self):
        from programmes.models import ProgrammeMoney
        ProgrammeMoney.objects.filter(programme=self.p).update(amount=1_000)  # far below the week's support
        weeks.open_weeks(self.request + H)
        with self.atomic_account(self.a) as account:
            ledger.move(account, EntryKind.TOPUP, 2 * 6 * SHARE_PER_DAY)
            weeks.try_fund(self.seat(self.a), account)
        weeks.process_deadlines(self.deadline + H)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.NOT_RUNNING)
        a = ReserveAccount.objects.get(business=self.a)
        self.assertEqual((a.free, a.committed), (2 * 6 * SHARE_PER_DAY, 0))  # the share stays in the balance
        self.assertEqual(self.seat(self.a).status, SeatStatus.CANCELLED)

    def atomic_account(self, business):
        from contextlib import contextmanager
        from django.db import transaction

        @contextmanager
        def ctx():
            with transaction.atomic():
                yield ledger.account_for(self.p, business)
        return ctx()


@ON
class FundWeekTests(Fixture, TestCase):
    def setUp(self):
        self.admin = self.make_admin()
        self.saturday = saturday_on_or_before(timezone.localdate()) + 21 * DAY
        self.p = self.programme(self.saturday - 7 * DAY, weeks=6, fund=True)
        self.a = self.business("أ")
        self.join(self.p, self.a)
        days = weeks.work_days(self.p, self.saturday)
        self.request, self.deadline, _, _ = weeks.timeline(self.p, self.saturday, days)

    def check(self, activated):
        check = WeeklyCheck.objects.create(target_week=self.saturday, trigger=CheckTrigger.SCHEDULE)
        if activated:
            ProgrammeWeek.objects.create(programme=self.p, week_start=self.saturday, reserved=2 * 6 * SUPPORT,
                                         weekly_check=check)

    def test_waits_for_the_check_then_runs_with_its_reserve(self):
        weeks.open_weeks(self.request + H)
        week = ReserveWeek.objects.get()
        self.assertEqual(week.request_at, self.request)
        weeks.process_deadlines(self.deadline + H)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.REQUESTED)  # the check has not run
        self.check(activated=True)
        weeks.process_deadlines(self.deadline + H)
        week.refresh_from_db()
        self.assertEqual((week.status, week.support_reserved), (WeekStatus.RUNNING, 2 * 6 * SUPPORT))

    def test_donations_do_not_cover_the_week_so_it_does_not_run(self):
        weeks.open_weeks(self.request + H)
        self.check(activated=False)
        weeks.process_deadlines(self.deadline + H)
        self.assertEqual(ReserveWeek.objects.get().status, WeekStatus.NOT_RUNNING)
        self.assertTrue(Notification.objects.filter(notification_type="RESERVE_WEEK_NOT_RUNNING").exists())


class OffTests(Fixture, TestCase):
    def test_nothing_while_off(self):
        start = timezone.localdate() + 20 * DAY
        p = self.programme(start)
        p.wathb_funded_on = timezone.localdate()
        p.save(update_fields=["wathb_funded_on"])
        self.join(p, self.business())
        days = weeks.work_days(p, start)
        request, *_ = weeks.timeline(p, start, days)
        cycle.tick(request + H)
        self.assertFalse(ReserveWeek.objects.exists())
