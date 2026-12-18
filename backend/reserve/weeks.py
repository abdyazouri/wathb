"""Supported weeks under the reserved wage balance: their timeline, the funding request to each business, the deadline
(funded seats, lost seats, automatic week-only replacements) and whether the week runs. Run from the lazy cycle
(reserve.cycle.tick, every 15 minutes through the cron) and only while RESERVED_WAGES_ENABLED.

Timeline, relative to the week's first work day (00:00 Gaza):
- the request goes out at least RESERVE_REQUEST_DAYS before it; RESERVE_PAY_HOURS to pay; RESERVE_REPLACEMENT_HOURS
  for a replacement; at least RESERVE_MIN_GAP_HOURS between the replacement deadline and the first work day;
- a fund programme keeps the weekly check (Wednesday 18:00) as the deadline: request Monday 18:00, replacement until
  Thursday 18:00, the week starts Saturday; it runs only if the check activates it (donations cover it);
- a «وَثْب يدفع عنكم» programme has no quorum: its week starts on any day (start date + 7k), and runs if the
  programme's money still covers the week's support.
A week is 6 work days: Friday is off wherever it falls. It closes RESERVE_WEEK_CLOSE_HOURS after the last work day.

Shares: per worker-day the business pays the reference wage less the support (reference_daily_wage − support_rate);
a seat's share = its capacity × the work days its membership covers × that. Requested = share − the business's free
balance at the request (what is left from a running week is netted against the next request).
"""
import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger
from reserve.models import EntryKind, ReserveSeat, ReserveWeek, SeatStatus, WeekStatus

GAZA = ZoneInfo("Asia/Gaza")
FRIDAY = 4


def shown_to(business):
    """The business sees «الرصيد المحجوز» while the setting is on and it is in a programme whose weeks use it (a fund
    programme or «وَثْب يدفع عنكم»), or has a seat; and always while money is left in its balance."""
    from django.db.models import Q

    from programmes.models import FundingPath, ProgrammeBusiness
    from reserve.models import ReserveAccount, ReserveSeat
    if business is None:
        return False
    if ReserveAccount.objects.filter(business=business).exclude(free=0, committed=0, held=0).exists():
        return True
    if not enabled():
        return False
    today = timezone.localdate()
    member = any(m.last_day >= today for m in ProgrammeBusiness.objects.filter(
        business=business, programme__cancelled_on__isnull=True).filter(
        Q(programme__funding_path=FundingPath.FUND) | Q(programme__payer="WATHB")).select_related("programme"))
    return member or ReserveSeat.objects.filter(business=business).exists()


def in_use(programme):
    """The feature is on, or this programme already has reserved weeks: money that arrives for it is still recorded
    (and refunded) after the setting is turned off."""
    from reserve.models import ReserveWeek
    return enabled() or ReserveWeek.objects.filter(programme=programme).exists()


def enabled():
    return bool(getattr(settings, "RESERVED_WAGES_ENABLED", False))


def _hours(name):
    return datetime.timedelta(hours=getattr(settings, name))


def share_per_day(programme):
    return max(0, programme.reference_daily_wage - programme.support_rate)


def work_days(programme, week_start):
    """The week's work days within the programme: a fund week its operating days from Saturday; a «وَثْب يدفع عنكم»
    week the 7 days from week_start; never a Friday."""
    from programmes import payout
    span = 7 if payout.wathb_pays(programme) else programme.operating_days_per_week
    days = [week_start + datetime.timedelta(days=i) for i in range(span)]
    return [d for d in days if d.weekday() != FRIDAY and programme.start_date <= d <= programme.end_date]


def _midnight(day):
    return datetime.datetime.combine(day, datetime.time(0, 0), tzinfo=GAZA)


def timeline(programme, week_start, days):
    """(request_at, deadline, replacement_deadline, closes_at), aware."""
    from programmes import payout
    first = _midnight(days[0])
    if payout.wathb_pays(programme):
        replacement = first - _hours("RESERVE_MIN_GAP_HOURS")
        deadline = replacement - _hours("RESERVE_REPLACEMENT_HOURS")
    else:
        from fund import services as fund_services
        s = fund_services.fund_settings()
        check_day = week_start - datetime.timedelta(days=(week_start.weekday() - s.check_weekday) % 7 or 7)
        deadline = datetime.datetime.combine(check_day, s.check_time, tzinfo=GAZA)
        replacement = deadline + _hours("RESERVE_REPLACEMENT_HOURS")
    request = deadline - _hours("RESERVE_PAY_HOURS")
    closes = _midnight(days[-1] + datetime.timedelta(days=1)) + _hours("RESERVE_WEEK_CLOSE_HOURS")
    return request, deadline, replacement, closes


def limits_ok(request, replacement, first_day):
    first = _midnight(first_day)
    return (first - request >= datetime.timedelta(days=settings.RESERVE_REQUEST_DAYS)
            and first - replacement >= _hours("RESERVE_MIN_GAP_HOURS"))


def candidate_weeks(now):
    """(programme, week_start) whose request time has come and that have no ReserveWeek yet."""
    from fund import weekly
    from programmes import payout
    from programmes.models import FundingPath, Programme
    today = now.astimezone(GAZA).date()
    found = []
    # Fund programmes: the Saturday after the next Wednesday check.
    saturday = weekly.next_saturday(today)
    for week in (saturday, saturday + datetime.timedelta(days=7)):
        for row in weekly.waiting(week):
            found.append((row["programme"], week))
    # «وَثْب يدفع عنكم»: funded, not cancelled; weeks every 7 days from the start date.
    for p in Programme.objects.filter(payout.daily_paid_q(), end_date__gte=today).exclude(
            funding_path=FundingPath.FUND).filter(wathb_funded_on__isnull=False, cancelled_on__isnull=True):
        k = max(0, (today - p.start_date).days // 7)
        for i in (k, k + 1, k + 2):
            found.append((p, p.start_date + datetime.timedelta(days=7 * i)))
    return found


def open_weeks(now, actor=None):
    """Creates the weeks whose request time has come (within the limits) and sends the requests."""
    created = []
    for programme, week_start in candidate_weeks(now):
        if ReserveWeek.objects.filter(programme=programme, week_start=week_start).exists():
            continue
        days = work_days(programme, week_start)
        if not days:
            continue
        request, deadline, replacement, closes = timeline(programme, week_start, days)
        if now < request or now >= deadline or not limits_ok(request, replacement, days[0]):
            continue
        with transaction.atomic():
            week, made = ReserveWeek.objects.get_or_create(
                programme=programme, week_start=week_start,
                defaults=dict(first_day=days[0], last_day=days[-1], work_days=len(days), request_at=request,
                              deadline=deadline, replacement_deadline=replacement, closes_at=closes))
            if not made:
                continue
            from programmes.services import audit
            audit(actor, "reserve_week_requested", "ReserveWeek", week.pk, programme_id=programme.pk,
                  week_start=str(week_start), deadline=deadline.isoformat())
            for m in programme.memberships.select_related("business__user").filter(business__capacity__isnull=False):
                covered = [d for d in days if m.covers(d)]
                if covered:
                    invite(week, m.business, m.business.capacity, len(covered), deadline, actor=actor)
            created.append(week)
    return created


def invite(week, business, capacity, days, deadline, actor=None, replaces=None):
    """A seat and its request: share − free balance (funded at once when the free balance covers it)."""
    from programmes.services import audit
    share = capacity * days * share_per_day(week.programme)
    account = ledger.account_for(week.programme, business)
    seat = ReserveSeat.objects.create(week=week, business=business, capacity=capacity, share=share,
                                      requested=max(0, share - ledger.available(account)), deadline=deadline,
                                      replaces=replaces)
    audit(actor, "reserve_seat_invited", "ReserveSeat", seat.pk, week_id=week.pk, business_id=business.pk,
          share=share, requested=seat.requested, replaces=replaces.pk if replaces else None)
    _notify_request(seat, account)
    try_fund(seat, account, actor)
    return seat


def try_fund(seat, account=None, actor=None):
    """Commits the seat's share once the free balance covers it (before its deadline). Returns True if funded."""
    from programmes.services import audit
    if seat.status != SeatStatus.INVITED or timezone.now() >= seat.deadline:
        return False
    account = account or ledger.account_for(seat.week.programme, seat.business)
    if ledger.available(account) < seat.share:
        return False
    if seat.share:
        ledger.move(account, EntryKind.COMMIT, seat.share, actor, note=f"seat {seat.pk}", seat=seat)
    seat.status, seat.committed, seat.funded_at = SeatStatus.FUNDED, seat.share, timezone.now()
    seat.save(update_fields=["status", "committed", "funded_at"])
    audit(actor, "reserve_seat_funded", "ReserveSeat", seat.pk, share=seat.share)
    _notify(seat.business.user, "RESERVE_SEAT_FUNDED", "مقعدكم مموَّل",
            f"اكتمل تمويل حصتكم في «{seat.week.programme.name}» للأسبوع الذي يبدأ {_date(seat.week.first_day)}. "
            "فرص العمل المدعومة التي تنشرونها في أيامه يدفع وَثْب أجورها من رصيدكم.", seat)
    if seat.week.status == WeekStatus.RUNNING:
        from programmes.services import relink_open_jobs
        relink_open_jobs(seat.business, actor, reason="reserve_seat_funded")
    return True


def process_deadlines(now, actor=None):
    """Past the deadline: decide whether each requested week runs; lost seats and their replacements. Past the
    replacement deadline: the replacements that did not pay lose the seat too."""
    from fund.models import ProgrammeWeek, WeeklyCheck
    from programmes import payout
    for week in ReserveWeek.objects.filter(status=WeekStatus.REQUESTED, deadline__lte=now).select_related(
            "programme__institution"):
        with transaction.atomic():
            week = ReserveWeek.objects.select_for_update().select_related("programme__institution").get(pk=week.pk)
            if week.status != WeekStatus.REQUESTED:
                continue
            if week.programme.cancelled_on:
                runs = False  # cancelled before its start: no week runs
            elif payout.wathb_pays(week.programme):
                runs = _wathb_support_fits(week)
            else:
                if not WeeklyCheck.objects.filter(target_week=week.week_start).exists():
                    continue  # the check has not run yet
                pw = ProgrammeWeek.objects.filter(programme=week.programme, week_start=week.week_start).first()
                runs = pw is not None
                if runs:
                    week.support_reserved = pw.reserved
            _decide(week, runs, actor)
    for seat in ReserveSeat.objects.filter(status=SeatStatus.INVITED, deadline__lte=now,
                                           week__status=WeekStatus.RUNNING, replaces__isnull=False):
        with transaction.atomic():
            _lose(ReserveSeat.objects.select_for_update().get(pk=seat.pk), actor, replace=False)


def _decide(week, runs, actor):
    from programmes.services import audit, relink_open_jobs
    if not runs:
        week.status = WeekStatus.NOT_RUNNING
        week.save(update_fields=["status", "support_reserved"])
        audit(actor, "reserve_week_not_running", "ReserveWeek", week.pk, programme_id=week.programme_id)
        for seat in week.seats.select_related("business__user").exclude(status__in=[SeatStatus.CANCELLED]):
            account = ledger.account_for(week.programme, seat.business)
            if seat.status == SeatStatus.FUNDED and seat.committed:
                ledger.move(account, EntryKind.UNCOMMIT, seat.committed, actor, note="week not running", seat=seat)
            seat.status, seat.committed = SeatStatus.CANCELLED, 0
            seat.save(update_fields=["status", "committed"])
            _notify(seat.business.user, "RESERVE_WEEK_NOT_RUNNING", "لم يجرِ الأسبوع المدعوم",
                    f"لم يجرِ أسبوع «{week.programme.name}» الذي يبدأ {_date(week.first_day)}. ما حوّلتموه باقٍ في "
                    "رصيدكم للأسبوع التالي، ويمكنكم طلب إعادته.", seat)
        return
    week.status = WeekStatus.RUNNING
    week.save(update_fields=["status", "support_reserved"])
    audit(actor, "reserve_week_running", "ReserveWeek", week.pk, programme_id=week.programme_id,
          support_reserved=week.support_reserved)
    for seat in list(week.seats.select_related("business__user").filter(status=SeatStatus.INVITED)):
        _lose(seat, actor, replace=seat.replaces_id is None)
    for seat in week.seats.select_related("business").filter(status=SeatStatus.FUNDED):
        relink_open_jobs(seat.business, actor, reason="reserve_week_running")


def _lose(seat, actor, replace):
    """Not paid in full by the deadline: the seat is lost for this week (the business stays a member, and what
    arrived stays in its balance); an original seat goes to the next business of the category."""
    from programmes.services import audit
    if seat.status != SeatStatus.INVITED:
        return
    seat.status = SeatStatus.EXPIRED
    seat.save(update_fields=["status"])
    audit(actor, "reserve_seat_lost", "ReserveSeat", seat.pk, business_id=seat.business_id)
    _notify(seat.business.user, "RESERVE_SEAT_LOST", "فاتكم موعد التحويل",
            f"لم يكتمل تحويل حصتكم في «{seat.week.programme.name}» للأسبوع الذي يبدأ {_date(seat.week.first_day)} "
            "قبل الموعد، فذهب مقعد هذا الأسبوع لمنشأة أخرى. ما وصل منكم باقٍ في رصيدكم للأسبوع التالي، ويمكنكم طلب "
            "إعادته.", seat)
    if replace:
        nxt = replacement_for(seat)
        if nxt is not None:
            invite(seat.week, nxt, min(nxt.capacity, seat.capacity), seat.week.work_days,
                   seat.week.replacement_deadline, actor=actor, replaces=seat)


def replacement_for(seat):
    """The next business of the category for that week only: verified, with a capacity, in no programme that
    overlaps the week and without a seat in it; the fewest supported days in the category over 30 days first."""
    from accounts.models import BusinessProfile
    from programmes.admin_api import suggested_businesses
    week = seat.week
    taken = set(week.seats.values_list("business_id", flat=True))
    for row in suggested_businesses(week.programme.category, week.first_day, week.last_day, week.programme):
        if row["id"] not in taken and not row.get("is_test"):
            return BusinessProfile.objects.select_related("user").get(pk=row["id"])
    return None


def _wathb_support_fits(week):
    """A «وَثْب يدفع عنكم» week runs if the programme's money not yet committed covers the support of every seat
    (lost seats included, so a replacement can take them)."""
    from programmes import wathb
    days = week.work_days
    needed = sum(s.capacity * days * week.programme.support_rate for s in week.seats.all())
    totals = wathb.money(week.programme)
    available = wathb.spend_cap(week.programme, totals) - wathb.committed(week.programme, totals=totals,
                                                                          exclude_week=week)
    if needed > available:
        return False
    week.support_reserved = needed
    return True


# ── notifications ───────────────────────────────────────────────────────────────

def _date(day):
    from programmes.views import Fmt
    return Fmt("ar").date(day)


def _notify(user, kind, title, body, seat):
    from notifications.models import Notification
    Notification.objects.create(recipient=user, notification_type=kind, title=title, body=body,
                                related_model="ReserveSeat", related_id=str(seat.pk))


def _notify_request(seat, account):
    from yawmiyati.money import format_money, to_arabic_indic
    from programmes.views import Fmt
    week, p = seat.week, seat.week.programme
    days = seat.share // share_per_day(p) // seat.capacity if share_per_day(p) and seat.capacity else 0
    cost = seat.capacity * days * p.reference_daily_wage
    wallet = settings.WATHB_MERCHANT_WALLET or "—"
    local = timezone.localtime(seat.deadline, GAZA)
    when = f"{Fmt('ar').date(local.date())} الساعة {to_arabic_indic(local.strftime('%H:%M'))}"
    body = (f"كلفة أسبوعكم في «{p.name}» الذي يبدأ {_date(week.first_day)}: {format_money(cost)} "
            f"({seat.capacity} × {days} أيام × الأجر المرجعي). الدعم {format_money(cost - seat.share)}، وحصتكم "
            f"{format_money(seat.share)}.")
    if seat.requested:
        body += (f" في رصيدكم {format_money(account.free)}، فالمطلوب تحويله {format_money(seat.requested)} إلى "
                 f"المحفظة التجارية لوَثْب {wallet} قبل {when}. إن لم يكتمل قبل الموعد يذهب المقعد لمنشأة أخرى.")
    else:
        body += " رصيدكم يغطيها، فلا تحويل مطلوب."
    _notify(seat.business.user, "RESERVE_REQUEST", "طلب حصتكم للأسبوع المدعوم", body, seat)
