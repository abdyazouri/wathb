"""The demo service only (settings.DEMO_MODE): walk a «وَثْب يدفع عنكم» programme's reserve cycle in one sitting.

seed() creates the programme (in seed_org_demo): running, funded, «مخبز السنابل» a member, open to every verified
worker, its first week starting in six days. advance() moves the programme's clock (DemoClock) to the next point of
its cycle and runs the real cycle at that moment: the request; the transfer deadline; the end of the next work day;
24 hours later (after a week's last day this is also its close, 24 hours after the last work day). As in production,
the next week's request and deadline come while the current week runs (four and two days before its first day). Nothing is faked but the moment the
cycle is told it is: the same code as production runs (reserve.cycle.tick, the opening and the auto-confirm of
supported days). Each move is in the audit log. Refused unless DEMO_MODE; the endpoint exists only then.
"""
import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import weeks
from reserve.models import DemoClock, PayoutStatus, RefundStatus, ReserveWeek, WagePayout, WeekStatus

PROGRAMME_NAME = "وَثْب يدفع عنكم: مخبز السنابل (عرض)"
STEP = datetime.timedelta(minutes=1)
LABELS = {"request": "موعد طلب الأسبوع", "deadline": "موعد التحويل", "day_end": "نهاية يوم العمل",
          "next_day": "بعد ٢٤ ساعة", "close": "إغلاق الأسبوع"}


class DemoError(Exception):
    pass


def check():
    if not getattr(settings, "DEMO_MODE", False):
        raise DemoError("متاح في الخدمة التجريبية فقط.")
    if not weeks.enabled():
        raise DemoError("شغّل RESERVED_WAGES_ENABLED على خادم العرض أولًا.")


def seed(institution, business, admin, today=None):
    """The demo «وَثْب يدفع عنكم» programme (start in six days, three weeks), funded, with the business a member."""
    from programmes import services
    from programmes.models import MoneyKind, ProgrammeMoney
    today = today or timezone.localdate()
    start = today + datetime.timedelta(days=6)
    reference, support = 4000, 2000  # 40 ILS a day, of which 20 ILS support: the business's share is 20 ILS
    capacity = business.capacity or 2
    budget = 3 * 6 * capacity * support + 20000
    programme = services.create_programme(
        institution=institution, name=PROGRAMME_NAME, donor="", region="غزة", start_date=start,
        end_date=start + datetime.timedelta(days=20), reference_daily_wage=reference, support_per_day=support,
        support_cap_per_day=support, support_budget=budget, weekly_days_cap_per_business=None,
        share_payment_method="يدفع وَثْب الأجر كاملًا من الرصيد المحجوز", mou_signed=True, data_sharing_signed=False,
        eligibility="OPEN", payer="WATHB", category=business.category or "FOOD", actor=admin)
    ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.INCOMING, amount=budget, on_date=today,
                                  reference="DEMO-WATHB-IN-1", recorded_by=admin, note="تحويل المؤسسة (عرض)")
    programme.wathb_funded_on = today
    programme.save(update_fields=["wathb_funded_on"])
    services.add_business(programme, business, start)
    DemoClock.objects.create(programme=programme, now=timezone.now())
    return programme


def _clock(programme):
    clock, _ = DemoClock.objects.get_or_create(programme=programme, defaults={"now": timezone.now()})
    return clock


def _week(programme):
    """The week the walk is in: the earliest one not over."""
    return ReserveWeek.objects.filter(programme=programme).exclude(
        status__in=[WeekStatus.CLOSED, WeekStatus.NOT_RUNNING]).order_by("week_start").first()


def _next_week_start(programme):
    done = set(ReserveWeek.objects.filter(programme=programme).values_list("week_start", flat=True))
    start = programme.start_date
    while start <= programme.end_date:
        if start not in done and weeks.work_days(programme, start):
            return start
        start += datetime.timedelta(days=7)
    return None


def _day_end(day):
    return datetime.datetime.combine(day, datetime.time(23, 59), tzinfo=weeks.GAZA)


def next_point(programme):
    """{"step", "label", "at", "day"} the next move goes to, or None when the programme is over."""
    clock = _clock(programme)
    week = _week(programme)
    if week is None:
        start = _next_week_start(programme)
        if start is None:
            return None
        days = weeks.work_days(programme, start)
        request = weeks.timeline(programme, start, days)[0]
        return {"step": "request", "label": f"{LABELS['request']} الذي يبدأ {_ar(days[0])}", "at": request + STEP,
                "day": None}
    if week.status == WeekStatus.REQUESTED:
        return {"step": "deadline", "label": f"{LABELS['deadline']} لأسبوع {_ar(week.first_day)}",
                "at": week.deadline + STEP, "day": None}
    if clock.pending_confirm and clock.last_day:
        at = _day_end(clock.last_day) + datetime.timedelta(hours=24) + STEP
        closes = " وإغلاق الأسبوع" if at >= week.closes_at else ""  # the close is 24 hours after the last work day
        return {"step": "next_day", "label": f"{LABELS['next_day']} من نهاية يوم {_ar(clock.last_day)}{closes}",
                "at": at, "day": clock.last_day}
    left = [d for d in weeks.work_days(programme, week.week_start) if clock.last_day is None or d > clock.last_day]
    if left:
        return {"step": "day_end", "label": f"{LABELS['day_end']} {_ar(left[0])}", "at": _day_end(left[0]) + STEP,
                "day": left[0]}
    return {"step": "close", "label": f"{LABELS['close']} {_ar(week.first_day)}", "at": week.closes_at + STEP,
            "day": None}


def advance(programme, actor):
    """Moves the clock to the next point and runs the cycle there. Returns {"step", "label", **state}."""
    from assignments import supported_days
    from programmes.services import audit
    from reserve import cycle
    check()
    point = next_point(programme)
    if point is None:
        raise DemoError("انتهت أسابيع البرنامج.")
    with transaction.atomic():
        clock = DemoClock.objects.select_for_update().get(pk=_clock(programme).pk)
        moment = max(point["at"], clock.now + STEP)  # the clock never goes back
        clock.now = moment
        if point["step"] == "day_end":
            clock.last_day, clock.pending_confirm = point["day"], True
        elif point["step"] == "next_day":
            clock.pending_confirm = False
        elif point["step"] == "close":
            clock.last_day, clock.pending_confirm = None, False
        clock.save()
        audit(actor, "demo_reserve_step", "Programme", programme.pk, step=point["step"], label=point["label"],
              at=moment.isoformat())
    # The same code the scheduled cycle runs, told that it is that moment.
    supported_days.open_completions(moment)
    cycle.tick(moment)
    supported_days.auto_confirm_all(moment)
    return {"step": point["step"], "label": point["label"], **state(programme)}


def state(programme):
    from reserve.models import ReserveRefund
    clock = _clock(programme)
    week = _week(programme) or ReserveWeek.objects.filter(programme=programme).order_by("-week_start").first()
    point = next_point(programme)
    out = {"programme": {"id": programme.pk, "name": programme.name}, "now": clock.now.isoformat(),
           "now_display": _moment(clock.now), "enabled": weeks.enabled(), "next": None, "week": None}
    if point:
        out["next"] = {"step": point["step"], "label": point["label"], "at": point["at"].isoformat(),
                       "at_display": _moment(point["at"])}
    if week is not None:
        payouts = WagePayout.objects.filter(week=week)
        counts = {s.label: payouts.filter(status=s).count() for s in PayoutStatus if payouts.filter(status=s).exists()}
        out["week"] = {
            "first_day": week.first_day.isoformat(), "last_day": week.last_day.isoformat(), "status": week.status,
            "status_display": week.get_status_display(),
            "seats": [f"{s.business.legal_name}: {s.get_status_display()}" for s in week.seats.select_related("business")],
            "payouts": [f"{label}: {n}" for label, n in counts.items()],
            "refunds_due": ReserveRefund.objects.filter(account__programme=programme, status=RefundStatus.DUE).count(),
        }
    return out


def _moment(value):
    from reserve.texts import _ar as digits
    local = value.astimezone(weeks.GAZA)
    return f"{_ar(local.date())}، {digits(local.strftime('%H:%M'))}"


def _ar(day):
    from programmes.views import Fmt
    return Fmt("ar").date(day)
