"""The fund's weekly check (default: Wednesday 18:00, Asia/Gaza).

For the target week (the next Saturday), per category: programmes that waited N or more checks go first (longest
waiting first, while each fits the pool); then the set of the other waiting programmes with the largest total quorum
that still fits (every combination up to 15 programmes; above that, longest waiting first). Each chosen programme
gets an ACTIVE ProgrammeWeek and a RESERVE of its quorum from the pool; its businesses and the category's recent
workers are told. Seven days after a week ends it is settled: what was not due goes back (RELEASE); a day verified
after that takes a new RESERVE, or raises a shortfall alert when the pool lacks it.

There is no cron on the free service: run_check runs from the command run_fund_check, lazily on the first admin
fund API or app-config call after the check time, or from the admin. Production needs a real scheduler.
Integers in agorot; every money write is audited.
"""
import datetime
import itertools
import logging
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from fund import services
from fund.models import (
    CheckTrigger, EntryKind, ProgrammeQueue, ProgrammeWeek, ShortfallAlert, WeeklyCheck, WeekStatus,
)
from programmes import ledger as L
from yawmiyati.money import workers_count

logger = logging.getLogger(__name__)
GAZA = ZoneInfo("Asia/Gaza")
EXHAUSTIVE_LIMIT = 15
SETTLE_AFTER_DAYS = 7


# ── quorum and waiting ──────────────────────────────────────────────────────────

def operating_days(programme, week):
    """The week's operating days (the first operating_days_per_week days from Saturday) inside the programme."""
    return [week + datetime.timedelta(days=i) for i in range(programme.operating_days_per_week)
            if programme.covers(week + datetime.timedelta(days=i))]


def quorum(programme, week):
    """support per verified day × Σ over participating businesses with a capacity of capacity × their operating
    days inside the programme (and their membership) that week. Returns (amount, details)."""
    days = operating_days(programme, week)
    rows, total_days = [], 0
    for m in programme.memberships.select_related("business").order_by("business__legal_name"):
        capacity = m.business.capacity
        if not capacity:
            continue
        own = sum(1 for d in days if m.covers(d))
        if own:
            rows.append({"business_id": m.business_id, "name": m.business.legal_name, "capacity": capacity,
                         "days": own, "worker_days": capacity * own})
            total_days += capacity * own
    return programme.support_rate * total_days, {
        "support_per_day": programme.support_rate, "operating_days": len(days), "worker_days": total_days,
        "businesses": rows}


def checks_waited(programme):
    row = ProgrammeQueue.objects.filter(programme=programme).first()
    return row.checks_waited if row else 0


def waiting(week, category=None):
    """FUND programmes waiting for the week: they cover it, have a business with a capacity, and no week yet. A
    programme cancelled before its start never waits."""
    from programmes.models import FundingPath, Programme
    end = week + datetime.timedelta(days=6)
    rows = Programme.objects.filter(funding_path=FundingPath.FUND, start_date__lte=end, end_date__gte=week,
                                    cancelled_on__isnull=True) \
        .exclude(fund_weeks__week_start=week).select_related("institution")
    if category is not None:
        rows = rows.filter(category=category)
    result = []
    for p in rows.order_by("pk"):
        amount, _ = quorum(p, week)
        if amount > 0:
            result.append({"programme": p, "quorum": amount, "waited": checks_waited(p)})
    return result


def choose(candidates, pool, priority_after):
    """(chosen candidates, note). Priority first, then the best-fitting set of the rest."""
    remaining, chosen, note = pool, [], ""
    order = sorted(candidates, key=lambda c: (-c["waited"], c["programme"].pk))
    for c in [c for c in order if c["waited"] >= priority_after]:
        if c["quorum"] <= remaining:
            chosen.append(c)
            remaining -= c["quorum"]
    rest = [c for c in order if c["waited"] < priority_after]
    if len(rest) > EXHAUSTIVE_LIMIT:
        note = f"more than {EXHAUSTIVE_LIMIT} waiting programmes: longest waiting first, not every combination"
        for c in rest:
            if c["quorum"] <= remaining:
                chosen.append(c)
                remaining -= c["quorum"]
        return chosen, note
    best, best_key = (), (0, -1, ())
    for r in range(1, len(rest) + 1):
        for combo in itertools.combinations(rest, r):
            total = sum(c["quorum"] for c in combo)
            if total > remaining:
                continue
            # largest total; on a tie, the set with the longest-waiting programme; then the earliest programmes
            key = (total, max(c["waited"] for c in combo), tuple(-c["programme"].pk for c in combo))
            if key > best_key:
                best, best_key = combo, key
    return chosen + list(best), note


# ── the check ───────────────────────────────────────────────────────────────────

def next_saturday(day):
    return day + datetime.timedelta(days=(5 - day.weekday()) % 7 or 7)


def check_moment(now=None):
    """The latest scheduled check time at or before now (aware), and its target week."""
    s = services.fund_settings()
    local = (now or timezone.now()).astimezone(GAZA)
    day = local.date() - datetime.timedelta(days=(local.date().weekday() - s.check_weekday) % 7)
    moment = datetime.datetime.combine(day, s.check_time, tzinfo=GAZA)
    if moment > local:
        day -= datetime.timedelta(days=7)
        moment = datetime.datetime.combine(day, s.check_time, tzinfo=GAZA)
    return moment, next_saturday(day)


def due_check(now=None):
    """The target week whose check time has passed and that has not run yet, or None."""
    _, target = check_moment(now)
    return None if WeeklyCheck.objects.filter(target_week=target).exists() else target


def run_check(target_week, trigger, actor=None):
    """Runs the check for target_week once. Returns (check, created)."""
    if target_week.weekday() != 5:
        raise services.FundError("target_not_saturday")
    existing = WeeklyCheck.objects.filter(target_week=target_week).first()
    if existing:
        return existing, False
    services.apply_fallbacks()  # donations past the category deadline reach their pools before any selection
    settle_due(actor=actor)
    try:
        with transaction.atomic():
            check = WeeklyCheck.objects.create(target_week=target_week, trigger=trigger)
            check.log = _run(check, actor)
            check.save(update_fields=["log"])
    except IntegrityError:  # another request ran it at the same moment
        return WeeklyCheck.objects.get(target_week=target_week), False
    services.audit(actor, "fund_check_run", "WeeklyCheck", check.pk, target_week=str(target_week), trigger=trigger,
                   activated=sum(len(c["chosen"]) for c in check.log["categories"]))
    return check, True


def _run(check, actor):
    week = check.target_week
    s = services.fund_settings()
    candidates = waiting(week)
    log = {"target_week": week.isoformat(), "categories": []}
    for category in sorted({c["programme"].category for c in candidates}):
        group = [c for c in candidates if c["programme"].category == category]
        balance = services.balance(category)
        chosen, note = choose(group, balance, s.priority_after_checks)
        chosen_ids = {c["programme"].pk for c in chosen}
        for c in chosen:
            _activate(c["programme"], week, c["quorum"], check, actor)
        for c in group:
            if c["programme"].pk not in chosen_ids:
                queue, _ = ProgrammeQueue.objects.get_or_create(programme=c["programme"])
                queue.checks_waited += 1
                queue.save(update_fields=["checks_waited"])
        reserved = sum(c["quorum"] for c in chosen)
        log["categories"].append({
            "category": category, "balance_before": balance, "note": note,
            "waiting": [{"programme_id": c["programme"].pk, "name": c["programme"].name, "quorum": c["quorum"],
                         "checks_waited": c["waited"]} for c in group],
            "chosen": sorted(chosen_ids), "reserved": reserved, "balance_after": balance - reserved})
        if chosen:
            _notify_workers(category, check)
    return log


def _activate(programme, week, amount, check, actor):
    pw = ProgrammeWeek.objects.create(programme=programme, week_start=week, reserved=amount, weekly_check=check)
    services.append_entry(programme.category, EntryKind.RESERVE, -amount, programme=programme,
                          note=f"week {week.isoformat()}", programme_week=pw)
    ProgrammeQueue.objects.update_or_create(programme=programme, defaults={"checks_waited": 0})
    services.audit(actor, "fund_week_activated", "ProgrammeWeek", pw.pk, programme_id=programme.pk,
                   week_start=str(week), reserved=amount)
    from programmes.services import relink_open_jobs
    for m in programme.memberships.select_related("business"):
        relink_open_jobs(m.business, actor, reason="fund_week_activated")
    _notify_businesses(programme, week)
    return pw


# ── notifications ───────────────────────────────────────────────────────────────

def _notify_businesses(programme, week):
    from notifications.models import Notification, NotificationType
    from programmes.views import Fmt
    from yawmiyati.money import format_amount
    fmt = Fmt("ar")
    share = programme.support_rate
    share_text = format_amount(share, arabic=True)
    for m in programme.memberships.select_related("business__user"):
        if not m.business.capacity or not any(m.covers(d) for d in operating_days(programme, week)):
            continue
        Notification.objects.create(
            recipient=m.business.user, notification_type=NotificationType.FUND_WEEK_ACTIVATED,
            title=f"برنامج مدعوم: {programme.name}",
            body=(f"تفعّل برنامج {programme.name} للأسبوع الذي يبدأ السبت {fmt.date(week)}. يمكنك تشغيل حتى "
                  f"{workers_count(m.business.capacity)} يوميًا، بدعم {share_text} ₪ عن كل يوم موثّق. "
                  f"انشر فرص عمل الأسبوع من التطبيق. {supported_days_text(programme)} "
                  "حصتكم تُصرف يوميًا بعد أن يؤكد كل عمالكم استلام أجورهم."),
            related_model="Programme", related_id=str(programme.pk))


DAY_NAMES = ["السبت", "الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة"]


def supported_days_text(programme):
    """«الأيام المدعومة: من السبت إلى الخميس.» (the operating days, from Saturday)."""
    n = programme.operating_days_per_week
    days = DAY_NAMES[0] if n == 1 else f"من {DAY_NAMES[0]} إلى {DAY_NAMES[n - 1]}"
    return f"الأيام المدعومة: {days}."


def _notify_workers(category, check):
    """Verified workers who applied to or worked in the category in the last 60 days: once per category per check."""
    from accounts.models import Role, User
    from jobs import categories
    from jobs.models import JobApplication
    from notifications.models import Notification, NotificationType
    since = timezone.now() - datetime.timedelta(days=60)
    ids = JobApplication.objects.filter(job__category=category, applied_at__gte=since,
                                        job__placement_seat__isnull=True).values("worker_id")  # never a generated placement day
    label = categories.label(category)
    for worker in User.objects.filter(pk__in=ids, role=Role.WORKER, is_verified=True, is_active=True,
                                      deleted_at__isnull=True):
        Notification.objects.create(
            recipient=worker, notification_type=NotificationType.SUPPORTED_OPPORTUNITIES,
            title="فرص عمل مدعومة", body=f"فرص عمل مدعومة في {label} هذا الأسبوع.",
            related_model="WeeklyCheck", related_id=str(check.pk))


# ── settlement ──────────────────────────────────────────────────────────────────

def week_due(pw, ledger=None):
    """What the fund owes for the week: its daily business-days that are paid or ready to pay (fund.daily)."""
    from fund import daily
    return daily.week_due(pw.programme, pw.week_start)


def held(pw):
    """What the pool holds for the week: its reserves minus its releases."""
    return -(pw.entries.aggregate(s=Sum("amount"))["s"] or 0)


def _cover(pw, need, actor, reason):
    """Reserve `need` more for the week, or raise (or update) a shortfall alert when the pool lacks it."""
    category = pw.programme.category
    if services.balance(category) >= need:
        services.append_entry(category, EntryKind.RESERVE, -need, programme=pw.programme,
                              note=f"week {pw.week_start.isoformat()} ({reason})", programme_week=pw)
        services.audit(actor, "fund_extra_reserve", "ProgrammeWeek", pw.pk, amount=need, reason=reason)
        ShortfallAlert.objects.filter(programme_week=pw, resolved_at__isnull=True).update(resolved_at=timezone.now())
        return True
    alert = ShortfallAlert.objects.filter(programme_week=pw, resolved_at__isnull=True).first()
    if alert is None:
        ShortfallAlert.objects.create(programme_week=pw, amount=need)
        services.audit(actor, "fund_shortfall", "ProgrammeWeek", pw.pk, amount=need, reason=reason)
    elif alert.amount != need:
        alert.amount = need
        alert.save(update_fields=["amount"])
    return False


@transaction.atomic
def settle(pw, actor=None, today=None):
    """final_due = the week's paid and ready daily business-days; RELEASE what was reserved and not due (never
    negative). Days that become payable later take a new reserve (reconcile_settled)."""
    if pw.status == WeekStatus.SETTLED:
        return pw
    due = week_due(pw)
    have = held(pw)
    released = max(have - due, 0)
    if released:
        services.append_entry(pw.programme.category, EntryKind.RELEASE, released, programme=pw.programme,
                              note=f"week {pw.week_start.isoformat()} settled", programme_week=pw)
    pw.final_due, pw.released, pw.status, pw.settled_at = due, released, WeekStatus.SETTLED, timezone.now()
    pw.save(update_fields=["final_due", "released", "status", "settled_at"])
    if due > have:
        _cover(pw, due - have, actor, "settlement")
    services.audit(actor, "fund_week_settled", "ProgrammeWeek", pw.pk, final_due=due, released=released,
                   reserved=pw.reserved)
    return pw


def settle_due(today=None, actor=None):
    """Weeks that ended seven days ago or more are settled (and at least seven days after their activation, which
    only matters for a past week activated on the demo service); settled weeks with days verified later are
    covered."""
    today = today or timezone.localdate()
    cutoff = today - datetime.timedelta(days=6 + SETTLE_AFTER_DAYS)
    done = 0
    for pw in ProgrammeWeek.objects.filter(status=WeekStatus.ACTIVE, week_start__lte=cutoff).select_related("programme"):
        if timezone.localdate(pw.activated_at) + datetime.timedelta(days=SETTLE_AFTER_DAYS) > today:
            continue
        settle(pw, actor, today)
        done += 1
    reconcile_settled(actor)
    return done


def reconcile_settled(actor=None):
    """A day verified after its week was settled: a new RESERVE for it, or a shortfall alert."""
    for pw in ProgrammeWeek.objects.filter(status=WeekStatus.SETTLED).select_related("programme"):
        need = week_due(pw) - held(pw)
        if need > 0:
            _cover(pw, need, actor, "late_day")


def lazy(now=None, scheduled=False):
    """From the scheduler (yawmiyati.cycle.run, manage.py run_cycle: scheduled=True) and, as a backup, admin fund API
    and app-config calls: give a category to donations past the deadline, settle what is due, run a check whose time
    has passed, send the evening reminders (wages, and support payments not answered a day later), the reserved wage
    balance, retry the outbox and send the SMS. Scheduled, the check is recorded as SCHEDULE and the SMS are sent here,
    synchronously, with the HotSMS account check (the command ends when it returns, so no background thread); from a
    request they go on a background thread. Never breaks the request it runs in."""
    try:
        services.apply_fallbacks(now)
    except Exception:
        logger.exception("Fund category fallback failed; it will be retried on the next request")
    try:
        target = due_check(now)
        if target is not None:
            run_check(target, CheckTrigger.SCHEDULE if scheduled else CheckTrigger.LAZY)
        else:
            settle_due()
    except Exception:
        logger.exception("Lazy fund check failed; it will be retried on the next request")
    try:
        from fund import daily
        daily.send_reminders(now)
    except Exception:
        logger.exception("Daily support reminders failed; they will be retried on the next request")
    try:
        from programmes import support_reminders
        support_reminders.send(now)
    except Exception:
        logger.exception("Support payment reminders failed; they will be retried on the next request")
    try:
        from programmes import wathb
        wathb.send_reminders(now)
    except Exception:
        logger.exception("Programme balance reminders failed; they will be retried on the next request")
    from reserve import cycle
    cycle.tick(now)  # the reserved wage balance (nothing while RESERVED_WAGES_ENABLED is off); never raises
    from fund import mailer
    mailer.send_due()  # never raises
    from sms import outbox
    if not scheduled:
        outbox.send_due()  # on a background thread; never waits for HotSMS, never raises
        return
    try:
        outbox.run_due()
        from sms import monitor
        monitor.check_due()
    except Exception:
        logger.exception("Scheduled SMS run failed; it will be retried on the next run")


# ── preview ─────────────────────────────────────────────────────────────────────

def preview(now=None):
    s = services.fund_settings()
    moment, target = check_moment(now)
    upcoming = next_saturday((now or timezone.now()).astimezone(GAZA).date())
    week = target if not WeeklyCheck.objects.filter(target_week=target).exists() else upcoming
    candidates = waiting(week)
    categories = []
    for category in sorted({c["programme"].category for c in candidates}):
        group = [c for c in candidates if c["programme"].category == category]
        balance = services.balance(category)
        chosen, note = choose(group, balance, s.priority_after_checks)
        ids = {c["programme"].pk for c in chosen}
        categories.append({
            "category": category, "balance": balance, "note": note,
            "waiting": [{"programme_id": c["programme"].pk, "name": c["programme"].name,
                         "institution": c["programme"].institution.name, "quorum": c["quorum"],
                         "checks_waited": c["waited"], "coverage_percent": min(balance * 100 // c["quorum"], 999),
                         "would_activate": c["programme"].pk in ids} for c in group],
            "would_reserve": sum(c["quorum"] for c in chosen),
            "balance_after": balance - sum(c["quorum"] for c in chosen)})
    return {"target_week": week.isoformat(), "last_check_moment": moment.isoformat(),
            "can_run_now": due_check(now) is not None, "categories": categories,
            "check_weekday": s.check_weekday, "check_time": s.check_time.strftime("%H:%M")}
