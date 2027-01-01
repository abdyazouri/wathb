"""Placements, phase 4 (docs/PLACEMENTS.md, section 10): paying by period.

The first placements module that touches wage states, and only those of generated days (JobListing.placement_seat):
an ordinary day's wage never passes through here. Every wage still becomes VERIFIED_PAID only through
WageObligation.mark_verified_paid, with the proof level the worker's own confirmation gives (WORKER_ACK), or the
admin's phone follow-up and dispute settlement exactly as today.

- tick (the scheduled cycle, yawmiyati.cycle): recorded days are attached to the seat's PeriodPay of their period
  (OPEN while the period runs, a running total); at the period's end the pay closes (DUE, due_date = period_end plus
  the programme's grace); past the due date with no payment recorded it is LATE and the seat pauses (no new days;
  the worker, the host, the institution's members and the Wathb admin are told the same day); reminders as today
  (the host before the due date, the worker 1 and 3 days after a declaration). Idempotent: unique per seat and
  period, one row per wage, each transition from one status only.
- declare: the host records one transfer with one transaction number to the seat's frozen wallet; one
  PaymentDeclaration per covered wage (so the admin's phone follow-up and dispute settlement work per day as today);
  every covered wage AWAITING_ACK; a pause is lifted, and days missed during it are never created (generate_from).
- confirm: the worker confirms once; every covered wage is marked VERIFIED_PAID (WORKER_ACK) in one transaction.
  No partial confirmation: if any covered wage cannot be confirmed, nothing changes.
- report: the worker says the amount was short or did not arrive: every covered day is disputed through the
  existing dispute records; the Wathb admin settles them as today (per wage through the existing endpoint, or all
  at once through settle, which applies the same settlement to each covered wage).
- extend_due_date: the phase 5 hook. An approved extension moves the effective due date; nothing else is built.
A recorded day that arrives after its period's pay was declared joins the pay of the current period instead.
"""
import datetime
import logging

from django.db import IntegrityError, transaction
from django.utils import timezone

from placements.models import (
    HELD_SEAT_STATUSES, UNPAID_PERIOD_STATUSES, PeriodPay, PeriodPayDay, PeriodPayStatus, Placement, PlacementSeat, PlacementStatus,
    SeatStatus,
)
from programmes.models import MemberRole, PayPeriod
from programmes.services import audit
from yawmiyati.money import ar_date, format_money

logger = logging.getLogger(__name__)

MESSAGES = {
    "not_payable": "لا يمكن إعلان الدفع لفترة حالتها «{status}».",
    "nothing_covered": "لا أيام مسجَّلة في هذه الفترة بعد.",
    "reference_required": "أدخل رقم العملية في Jawwal Pay.",
    "not_awaiting": "لا يوجد إعلان دفع بانتظار تأكيدك لهذه الفترة.",
    "partial": "لا يمكن تأكيد جزء من الفترة. تأكيد الاستلام يشمل أيام الفترة كلها أو لا يشملها.",
    "not_disputed": "لا نزاع مفتوحًا على هذه الفترة.",
    "notes_required": "يجب كتابة ملاحظات المراجعة.",
    "bad_action": "الإجراء غير صالح. الخيارات: verify أو reject.",
    "bad_category": "نوع البلاغ غير صالح. الخيارات: PAYMENT_NOT_RECEIVED أو WAGE_DISPUTED.",
}
REPORT_CATEGORIES = ("PAYMENT_NOT_RECEIVED", "WAGE_DISPUTED")
NOT_VERIFIED = ("PENDING", "DUE", "REJECTED", "AWAITING_ACK", "DISPUTED", "UNDER_REVIEW")

LATE_MESSAGE = ("تأخر أجر الفترة {period} عن موعده ({due}) منذ {since}. أُبلغت المؤسسة ووَثْب، وتوقفت أيام العمل حتى يُسجَّل "
                "الدفع. حين تعلن الجهة المستضيفة الدفع يصلك إشعار لتأكيد الاستلام؛ وإن كان المبلغ ناقصًا أو لم يصل فاضغط "
                "«أبلغ عن مشكلة في الأجر» من صفحة الفترة.")
REPORT_HINT = "إن وصلك المبلغ كاملًا أكّده مرة واحدة عن الفترة كلها. إن كان ناقصًا أو لم يصل فأبلغ من هنا، ويحسم المشرف الأمر."
# The same two moments in the host's and the admin's words (period_pay_json picks by the viewer's role): the host is
# told what to do, never what the worker reads.
# On the period card the due date already stands in the line above it, so these say «منذ» only.
WORKER_LATE_CARD = ("تأخر أجر الفترة {period} عن موعده منذ {since}. أُبلغت المؤسسة ووَثْب، وتوقفت أيام العمل حتى يُسجَّل الدفع. "
                    "حين تعلن الجهة المستضيفة الدفع يصلك إشعار لتأكيد الاستلام؛ وإن كان المبلغ ناقصًا أو لم يصل فاضغط "
                    "«أبلغ عن مشكلة في الأجر» من صفحة الفترة.")
HOST_LATE_MESSAGE = ("تأخر أجر الفترة {period} عن موعده منذ {since}. المقعد متوقف: سجّل الدفع ليستأنف العامل عمله، "
                     "والأيام الفائتة أثناء التوقف لا تُحتسب. أُبلغت المؤسسة ووَثْب.")
ADMIN_LATE_MESSAGE = ("تأخر أجر الفترة {period} عن موعده منذ {since}. المقعد متوقف حتى تسجّل {host} الدفع، "
                      "وأُبلغت المؤسسة.")
HOST_DECLARED_HINT = "سُجِّل الدفع برقم العملية {reference}. بانتظار تأكيد العامل مرة واحدة عن الفترة كلها."
ADMIN_DECLARED_HINT = "سجّلت {host} الدفع برقم العملية {reference}، وبانتظار تأكيد العامل مرة واحدة عن الفترة كلها."
# A recorded day's wage on the period screen, in the placement's words (never the day-work «قيد الانتظار»).
DAY_WAGE_LABELS = {"PENDING": "مسجَّل", "DUE": "مسجَّل", "DECLARED": "بانتظار تأكيد العامل", "AWAITING_ACK": "بانتظار تأكيد العامل",
                   "UNDER_REVIEW": "متنازَع عليه", "DISPUTED": "متنازَع عليه", "VERIFIED_PAID": "موثّق",
                   "REJECTED": "لم يثبت الدفع", "CANCELLED": "ملغى"}


def isolated(text):
    """A transaction number inside an Arabic sentence: Latin digits, left to right, never reordered (U+2066 … U+2069)."""
    return f"\u2066{text}\u2069" if text else ""

N = {  # notifications; the institution's members get emails (EMAILS)
    "closed_host": ("مستحق: أجر فترة {period}",
                    "أُغلقت فترة {period} في «{title}»: {n} يوم عمل مسجَّل بمبلغ {amount}. حوّل المبلغ كاملًا إلى محفظة العامل "
                    "وسجّل رقم العملية قبل {due}."),
    "closed_worker": ("أُغلقت فترة {period} من عملك",
                      "سُجِّل لك في فترة {period} من «{title}» {n} يوم عمل بمبلغ {amount}. موعد الدفع {due}. حين تعلن الجهة "
                      "المستضيفة الدفع يصلك إشعار لتأكيد الاستلام مرة واحدة."),
    "due_soon_host": ("تذكير: أجر فترة {period} يُدفع قبل {due}",
                      "لم يُسجَّل بعد دفع {amount} عن فترة {period} في «{title}». موعد الدفع {due}؛ بعده يتوقف المقعد ويُبلَّغ البرنامج."),
    "late_host": ("تأخر أجر فترة {period}",
                  "لم يُسجَّل دفع {amount} عن فترة {period} في «{title}» حتى موعده {due}. توقف المقعد، وأُبلغت المؤسسة ووَثْب. "
                  "سجّل الدفع ليستأنف العامل عمله؛ الأيام الفائتة أثناء التوقف لا تُحتسب."),
    "late_worker": ("تأخر أجر فترة {period}", LATE_MESSAGE),
    "late_admin": ("أجر فترة متأخر: {host}",
                   "لم تسجّل {host} دفع {amount} عن فترة {period} للعامل في «{title}» (برنامج {programme}) حتى {due}. "
                   "توقف المقعد وأُبلغت المؤسسة."),
    "declared_worker": ("أعلنت الجهة المستضيفة دفع أجر فترة {period}",
                        "أعلنت {host} تحويل {amount} عن {n} يوم عمل في فترة {period} إلى محفظتك، رقم العملية {reference}. "
                        "أكّد الاستلام مرة واحدة عن الفترة كلها، أو أبلغ إن كان المبلغ ناقصًا أو لم يصل."),
    "resumed_worker": ("استؤنف مقعدك في «{title}»", "سُجِّل دفع أجر الفترة المتأخرة، فاستؤنفت أيام عملك من {since}."),
    "confirmed_host": ("أكّد العامل استلام أجر فترة {period}",
                       "أكّد العامل استلام {amount} عن فترة {period} في «{title}». أيام الفترة الآن موثّقة."),
    "reported_host": ("أبلغ العامل عن مشكلة في أجر فترة {period}",
                      "قال العامل إن أجر فترة {period} في «{title}» ({amount}) {what}. فُتح نزاع على أيام الفترة ويحسمه مشرف وَثْب."),
    "settled_verified_worker": ("تم التحقق من دفع أجر فترة {period}",
                                "راجع المشرف النزاع وتحقّق من دفع {amount} عن فترة {period} في «{title}».{note}"),
    "settled_verified_host": ("تم التحقق من دفع أجر فترة {period}",
                              "راجع المشرف النزاع وتحقّق من دفعك {amount} عن فترة {period} للعامل.{note}"),
    "settled_rejected_worker": ("لم يثبت دفع أجر فترة {period}",
                                "راجع المشرف النزاع ولم يثبت دفع {amount} عن فترة {period}. أجرك مستحق وعلى الجهة المستضيفة أن تدفعه من جديد.{note}"),
    "settled_rejected_host": ("مطلوب دفع أجر فترة {period} من جديد",
                              "راجع المشرف النزاع ولم يثبت دفع {amount} عن فترة {period}. ادفع المبلغ للعامل ثم سجّل الدفع من جديد.{note}"),
    "remind_worker_1d": ("تذكير: لم تؤكد استلام أجر فترة {period}",
                         "أعلنت الجهة المستضيفة دفع {amount} عن فترة {period}. أكّد الاستلام أو أبلغ عن مشكلة."),
    "remind_worker_3d": ("تذكير: لم تؤكد استلام أجر فترة {period} منذ ٣ أيام",
                         "أعلنت الجهة المستضيفة دفع {amount} عن فترة {period}. أكّد الاستلام أو أبلغ عن مشكلة."),
}
EMAILS = {
    "late": {"ar": ("تأخر أجر فترة في «{programme}»",
                    "لم تسجّل الجهة المستضيفة {host} دفع {amount} عن فترة {period} للعامل {worker} في فرصة العمل الممتدة "
                    "«{title}» حتى موعده {due}. توقف المقعد ولا تُنشأ له أيام حتى يُسجَّل الدفع. أُبلغ مشرف وَثْب أيضًا."),
             "en": ("Late period pay in «{programme}»",
                    "The host {host} has not recorded the payment of {amount} for the period {period} to worker {worker} in "
                    "the placement «{title}» by its due date {due}. The seat is paused and gets no new days until the payment "
                    "is recorded. The Wathb admin was told as well.")},
}


class PeriodError(Exception):
    def __init__(self, code, field=None, **fmt):
        self.code, self.field = code, field
        self.detail = MESSAGES[code].format(**fmt)
        super().__init__(self.detail)


# ── periods ──────────────────────────────────────────────────────────────────────

def period_bounds(programme, day):
    """(first day, last day) of the pay period that holds day: the week (Saturday to Friday) or the month."""
    from placements.days import period_end
    end = period_end(programme, day)
    start = end - datetime.timedelta(days=6) if programme.pay_period == PayPeriod.WEEK else day.replace(day=1)
    return start, end


def period_label(pp):
    return f"{ar_date(pp.period_start)} إلى {ar_date(pp.period_end)}"


def _today(now):
    from placements.days import GAZA
    return timezone.localtime(now, GAZA).date()


def covered_wages(pp):
    from wages.models import WageObligation
    return WageObligation.objects.filter(period_pay_day__period_pay=pp).select_related("assignment__job", "assignment__worker")


def _recompute_total(pp):
    from django.db.models import Sum
    pp.total_amount = pp.days.aggregate(s=Sum("amount"))["s"] or 0
    pp.save(update_fields=["total_amount", "updated_at"])


# ── the scheduled step ───────────────────────────────────────────────────────────

def tick(now=None):
    """Attach, close, mark late, refresh, remind. Nothing while PLACEMENTS_ENABLED is off."""
    from placements.services import enabled
    if not enabled():
        return 0
    now = now or timezone.now()
    today = _today(now)
    changed = 0
    for step in (_attach_recorded_days, _close, _refresh_all, _mark_late, _remind):
        try:
            changed += step(now, today) or 0
        except Exception:
            logger.exception("Period pay step %s failed; retried on the next run", step.__name__)
    return changed


def _attach_recorded_days(now, today):
    """Every recorded day (a wage of a generated day, not yet paid) joins a period pay: its own period's while that
    pay has no declaration yet, otherwise the current period's."""
    attached = 0
    for wage in _loose_wages():
        try:
            with transaction.atomic():
                if _attach(wage, today, now):
                    attached += 1
        except Exception:
            logger.exception("Attaching wage %s to a period pay failed; retried on the next run", wage.pk)
    return attached


def _loose_wages():
    """The recorded wages of generated days with no period pay day yet, oldest work date first, each with its
    assignment, job, seat, placement and programme already loaded. Flat id lists and lookups by primary key, never a
    five-table join: on a freshly built database (the test one) the planner has no statistics and turns such a join
    into a cross product of nested loops that runs for minutes."""
    from assignments.models import Assignment
    from jobs.models import JobListing
    from programmes.models import Programme
    from wages.models import WageObligation
    jobs = {j.pk: j for j in JobListing.objects.filter(placement_seat__isnull=False)}
    tasks = {t.pk: t for t in Assignment.objects.filter(job_id__in=list(jobs), placement_absence__isnull=True)}
    wages = list(WageObligation.objects.filter(assignment_id__in=list(tasks), period_pay_day__isnull=True)
                 .exclude(status__in=["VERIFIED_PAID", "CANCELLED"]))
    seats = {s.pk: s for s in PlacementSeat.objects.filter(pk__in={jobs[tasks[w.assignment_id].job_id].placement_seat_id
                                                                    for w in wages})}
    placements = {p.pk: p for p in Placement.objects.filter(pk__in={s.placement_id for s in seats.values()})}
    programmes = {p.pk: p for p in Programme.objects.filter(pk__in={p.programme_id for p in placements.values()})}
    for placement in placements.values():
        placement.programme = programmes[placement.programme_id]
    for seat in seats.values():
        seat.placement = placements[seat.placement_id]
    for wage in wages:
        task = tasks[wage.assignment_id]
        job = jobs[task.job_id]
        job.placement_seat = seats[job.placement_seat_id]
        task.job = job
        wage.assignment = task
    return sorted(wages, key=lambda w: (w.assignment.job.work_date, w.pk))


def _attach(wage, today, now):
    seat = wage.assignment.job.placement_seat
    programme = seat.placement.programme
    day = wage.assignment.job.work_date
    pp = _pay_for(seat, programme, day, today, now)
    if pp.status not in UNPAID_PERIOD_STATUSES:  # already declared: the day goes to the current period
        pp = _pay_for(seat, programme, today, today, now)
        if pp.status not in UNPAID_PERIOD_STATUSES:
            return False
    try:
        PeriodPayDay.objects.create(period_pay=pp, wage_obligation=wage, work_date=day, amount=wage.amount)
    except IntegrityError:
        return False
    _recompute_total(pp)
    audit(None, "period_pay_day_attached", "PeriodPay", pp.pk, seat_id=seat.pk, wage_id=str(wage.pk), work_date=str(day),
          amount=wage.amount)
    return True


def _pay_for(seat, programme, day, today, now):
    start, end = period_bounds(programme, day)
    pp = PeriodPay.objects.filter(seat=seat, period_start=start).first()
    if pp is not None:
        return pp
    due = end + datetime.timedelta(days=programme.pay_grace_days)
    status = PeriodPayStatus.OPEN if end >= today else PeriodPayStatus.DUE
    try:
        with transaction.atomic():
            pp = PeriodPay.objects.create(seat=seat, period_start=start, period_end=end, due_date=due, status=status,
                                          closed_at=now if status == PeriodPayStatus.DUE else None)
    except IntegrityError:
        return PeriodPay.objects.get(seat=seat, period_start=start)
    audit(None, "period_pay_opened", "PeriodPay", pp.pk, seat_id=seat.pk, period_start=str(start), period_end=str(end),
          due_date=str(due), status=status)
    return pp


def _close(now, today):
    """An OPEN pay whose period has ended closes once: DUE, with its amount and due date told to both parties."""
    closed = 0
    for pp in PeriodPay.objects.filter(status=PeriodPayStatus.OPEN, period_end__lt=today).select_related(
            "seat__placement__business__user", "seat__worker"):
        try:
            with transaction.atomic():
                pp = PeriodPay.objects.select_for_update(of=("self",)).select_related(
                    "seat__placement__business__user", "seat__worker").get(pk=pp.pk)
                if pp.status != PeriodPayStatus.OPEN:
                    continue
                _close_one(pp, now)
            closed += 1
        except Exception:
            logger.exception("Closing period pay %s failed; retried on the next run", pp.pk)
    return closed


def _close_one(pp, now):
    _recompute_total(pp)
    pp.status = PeriodPayStatus.DUE
    pp.closed_at = now
    pp.save(update_fields=["status", "closed_at", "updated_at"])
    audit(None, "period_pay_closed", "PeriodPay", pp.pk, seat_id=pp.seat_id, days=pp.days.count(),
          total_amount=pp.total_amount, due_date=str(pp.effective_due_date))
    _notify(pp.seat.placement.business.user, "WAGE_DUE", "closed_host", pp)
    _notify(pp.seat.worker, "WAGE_DUE", "closed_worker", pp)


def _refresh_all(now, today):
    n = 0
    for pp in PeriodPay.objects.filter(status__in=[PeriodPayStatus.AWAITING_ACK, PeriodPayStatus.DISPUTED, PeriodPayStatus.DECLARED]):
        try:
            n += int(refresh_status(pp, now) is not None)
        except Exception:
            logger.exception("Refreshing period pay %s failed; retried on the next run", pp.pk)
    return n


def refresh_status(pp, now=None):
    """After the admin settled covered days one by one (as today): VERIFIED when every covered wage is VERIFIED_PAID,
    DISPUTED while any is disputed, AWAITING_ACK while any waits for the worker, else back to DUE or LATE (a rejected
    declaration: the host pays those days again). Returns the new status when it changed."""
    with transaction.atomic():
        return _refresh(pp, now or timezone.now())


def _refresh(pp, now):
    today = _today(now)
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__programme__institution",
                                                                          "seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    statuses = list(covered_wages(pp).values_list("status", flat=True))
    if not statuses or (pp.status == PeriodPayStatus.OPEN and pp.period_end >= today):
        return None
    if all(s == "VERIFIED_PAID" for s in statuses):
        new = PeriodPayStatus.VERIFIED
    elif any(s == "DISPUTED" for s in statuses):
        new = PeriodPayStatus.DISPUTED
    elif any(s == "AWAITING_ACK" for s in statuses):
        new = PeriodPayStatus.AWAITING_ACK
    elif pp.status in (PeriodPayStatus.OPEN, PeriodPayStatus.DUE, PeriodPayStatus.LATE):
        return None  # unpaid as it was: the cycle's steps close it and mark it late with their own clock
    else:
        new = PeriodPayStatus.LATE if today > pp.effective_due_date else PeriodPayStatus.DUE
    if new == pp.status:
        return None
    old = pp.status
    pp.status = new
    fields = ["status", "updated_at"]
    if new == PeriodPayStatus.VERIFIED and pp.verified_at is None:
        pp.verified_at = now
        fields.append("verified_at")
    if new == PeriodPayStatus.LATE and pp.late_since is None:
        pp.late_since = today
        fields.append("late_since")
    pp.save(update_fields=fields)
    audit(None, "period_pay_status", "PeriodPay", pp.pk, seat_id=pp.seat_id, from_status=old, to_status=new)
    if new == PeriodPayStatus.LATE:
        _pause(pp, now, today)
    return new


def _mark_late(now, today):
    """Past the due date with no payment recorded: LATE once; the seat pauses; everyone is told the same day."""
    late = 0
    for pp in PeriodPay.objects.filter(status=PeriodPayStatus.DUE).select_related("seat__placement__programme__institution",
                                                                                  "seat__placement__business__user", "seat__worker"):
        if today <= pp.effective_due_date:
            continue
        try:
            with transaction.atomic():
                pp = PeriodPay.objects.select_for_update(of=("self",)).select_related(
                    "seat__placement__programme__institution", "seat__placement__business__user", "seat__worker").get(pk=pp.pk)
                if pp.status != PeriodPayStatus.DUE:
                    continue
                pp.status = PeriodPayStatus.LATE
                pp.late_since = today
                pp.save(update_fields=["status", "late_since", "updated_at"])
                audit(None, "period_pay_late", "PeriodPay", pp.pk, seat_id=pp.seat_id, due_date=str(pp.effective_due_date),
                      total_amount=pp.total_amount)
                _pause(pp, now, today)
            late += 1
        except Exception:
            logger.exception("Marking period pay %s late failed; retried on the next run", pp.pk)
    return late


def _pause(pp, now, today):
    """The seat stops generating days; the worker, the host, the institution's members and the Wathb admin are told."""
    from accounts.models import Role, User
    seat = PlacementSeat.objects.select_for_update(of=("self",)).select_related("placement__programme__institution",
                                                                                 "placement__business__user", "worker").get(pk=pp.seat_id)
    if seat.status == SeatStatus.ACTIVE:
        seat.status = SeatStatus.PAUSED_UNPAID
        seat.paused_at = now
        seat.save(update_fields=["status", "paused_at"])
        audit(None, "seat_paused_unpaid", "PlacementSeat", seat.pk, placement_id=seat.placement_id, period_pay_id=pp.pk)
    pp.seat = seat
    _notify(seat.placement.business.user, "WAGE_DUE", "late_host", pp)
    _notify(seat.worker, "WAGE_DUE", "late_worker", pp)
    for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
        _notify(admin, "WAGE_DUE", "late_admin", pp)
    _email_members(pp, "late", (MemberRole.MANAGER, MemberRole.ME, MemberRole.FINANCE))


def _lift_pause(seat, now, today):
    """Recording the payment lifts the pause when no other period pay of the seat is late. Days missed during the
    pause are never created: generation starts today if the work day has not begun, else tomorrow."""
    if seat.status != SeatStatus.PAUSED_UNPAID:
        return False
    if seat.period_pays.filter(status=PeriodPayStatus.LATE).exists():
        return False
    placement = seat.placement
    if placement.status not in (PlacementStatus.PUBLISHED, PlacementStatus.RUNNING):
        return False
    from placements.days import GAZA
    local = timezone.localtime(now, GAZA)
    start = today if local.time() < placement.start_time else today + datetime.timedelta(days=1)
    seat.status = SeatStatus.ACTIVE
    seat.generate_from = start
    seat.save(update_fields=["status", "generate_from"])
    audit(None, "seat_resumed", "PlacementSeat", seat.pk, placement_id=seat.placement_id, generate_from=str(start))
    from assignments.views import _notify as notify
    title, body = N["resumed_worker"]
    notify(seat.worker, "WAGE_DUE", title.format(title=placement.title), body.format(since=ar_date(start)), "PlacementSeat", str(seat.pk))
    return True


def _remind(now, today):
    """As today: the host the day before the due date while nothing is recorded; the worker 1 and 3 days after a
    declaration while it is not confirmed. One reminder per kind per period pay."""
    sent = 0
    for pp in PeriodPay.objects.filter(status=PeriodPayStatus.DUE).select_related("seat__placement__business__user"):
        if today >= pp.effective_due_date - datetime.timedelta(days=1) and not _already(pp, "due_soon_host"):
            _notify(pp.seat.placement.business.user, "WAGE_UNPAID_1D", "due_soon_host", pp)
            sent += 1
    for pp in PeriodPay.objects.filter(status=PeriodPayStatus.AWAITING_ACK, declared_at__isnull=False).select_related("seat__worker"):
        age = now - pp.declared_at
        if age >= datetime.timedelta(days=3) and not _already(pp, "remind_worker_3d"):
            _notify(pp.seat.worker, "WAGE_REMINDER_3D", "remind_worker_3d", pp)
            sent += 1
        elif age >= datetime.timedelta(days=1) and not _already(pp, "remind_worker_1d"):
            _notify(pp.seat.worker, "WAGE_REMINDER_1D", "remind_worker_1d", pp)
            sent += 1
    return sent


def _already(pp, key):
    from notifications.models import Notification
    title = N[key][0].format(**_values(pp))[:200]
    return Notification.objects.filter(related_model="PeriodPay", related_id=str(pp.pk), title=title).exists()


# ── the host records one transfer ────────────────────────────────────────────────

@transaction.atomic
def declare(pp, host_user, transaction_reference, payment_date=None, ip=None, now=None):
    from accounts import wage_wallet
    from wages.models import PaymentDeclaration, WageObligationStatus
    now = now or timezone.now()
    today = _today(now)
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    if pp.status == PeriodPayStatus.OPEN and pp.period_end < today:
        _close_one(pp, now)
    if pp.status not in (PeriodPayStatus.DUE, PeriodPayStatus.LATE):
        raise PeriodError("not_payable", status=pp.get_status_display())
    reference = (transaction_reference or "").strip()
    if not reference:
        raise PeriodError("reference_required", "transaction_reference")
    wages = list(covered_wages(pp).select_for_update(of=("self",)).filter(
        status__in=[WageObligationStatus.PENDING, WageObligationStatus.DUE, WageObligationStatus.REJECTED]))
    if not wages:
        raise PeriodError("nothing_covered")
    for wage in wages:
        payee, provider = wage_wallet.frozen(wage.assignment)
        declaration = PaymentDeclaration.objects.create(
            wage_obligation=wage, declared_by=host_user, declared_amount=wage.amount, currency=wage.currency,
            payment_method=provider, payee_wallet=payee, transaction_reference=reference[:200],
            payment_date=payment_date or today)
        wage.status = WageObligationStatus.AWAITING_ACK
        wage.save(update_fields=["status"])
        audit(host_user, "payment_declared", "PaymentDeclaration", str(declaration.pk), ip=ip, amount=wage.amount,
              mode="period", period_pay_id=pp.pk)
    pp.status = PeriodPayStatus.AWAITING_ACK
    pp.declared_at = now
    pp.transaction_reference = reference[:200]
    pp.save(update_fields=["status", "declared_at", "transaction_reference", "updated_at"])
    audit(host_user, "period_pay_declared", "PeriodPay", pp.pk, ip=ip, days=len(wages), total_amount=pp.total_amount,
          reference_last4=reference[-4:])
    _notify(pp.seat.worker, "PAYMENT_DECLARED", "declared_worker", pp, reference=isolated(reference[:200]))
    _lift_pause(pp.seat, now, today)
    return pp


# ── the worker confirms once, or reports ─────────────────────────────────────────

@transaction.atomic
def confirm(pp, worker, ip=None, confirmed_with="device", now=None):
    """One confirmation for the whole period: every covered wage VERIFIED_PAID with WORKER_ACK through
    mark_verified_paid, in this one transaction. Any failure rolls all of it back."""
    from wages.models import PaymentDeclarationStatus, ProofLevel, WageObligationStatus
    now = now or timezone.now()
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    if pp.seat.worker_id != worker.pk or pp.status != PeriodPayStatus.AWAITING_ACK:
        raise PeriodError("not_awaiting")
    wages = list(covered_wages(pp).select_for_update(of=("self",)).exclude(status=WageObligationStatus.VERIFIED_PAID))
    if not wages:
        raise PeriodError("not_awaiting")
    if any(w.status != WageObligationStatus.AWAITING_ACK for w in wages):
        raise PeriodError("partial")
    for wage in wages:
        declaration = wage.declarations.filter(status=PaymentDeclarationStatus.SUBMITTED).order_by("-declared_at").first()
        if declaration is not None:
            declaration.status = PaymentDeclarationStatus.ACKNOWLEDGED
            declaration.save(update_fields=["status"])
        wage.mark_verified_paid(ProofLevel.WORKER_ACK)
        audit(worker, "payment_acknowledged", "WageObligation", str(wage.pk), ip=ip, confirmed_with=confirmed_with,
              period_pay_id=pp.pk)
    pp.status = PeriodPayStatus.VERIFIED
    pp.verified_at = now
    pp.save(update_fields=["status", "verified_at", "updated_at"])
    audit(worker, "period_pay_confirmed", "PeriodPay", pp.pk, ip=ip, days=len(wages), total_amount=pp.total_amount,
          confirmed_with=confirmed_with)
    _notify(pp.seat.placement.business.user, "PAYMENT_VERIFIED", "confirmed_host", pp)
    return pp


@transaction.atomic
def report(pp, worker, category="PAYMENT_NOT_RECEIVED", description="", ip=None, now=None):
    """Short or not arrived: every covered day becomes disputed through the existing dispute records; the Wathb
    admin settles them as today. No partial report either."""
    from wages.models import PaymentDeclarationStatus, WageObligationStatus
    from wages.views import _create_dispute
    now = now or timezone.now()
    if category not in REPORT_CATEGORIES:
        raise PeriodError("bad_category", "category")
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    if pp.seat.worker_id != worker.pk or pp.status != PeriodPayStatus.AWAITING_ACK:
        raise PeriodError("not_awaiting")
    wages = list(covered_wages(pp).select_for_update(of=("self",)).filter(status=WageObligationStatus.AWAITING_ACK))
    if not wages:
        raise PeriodError("not_awaiting")
    text = (description or "").strip()[:2000]
    for wage in wages:
        declaration = wage.declarations.filter(status=PaymentDeclarationStatus.SUBMITTED).order_by("-declared_at").first()
        if declaration is not None:
            declaration.status = PaymentDeclarationStatus.DISPUTED
            declaration.save(update_fields=["status"])
        wage.status = WageObligationStatus.DISPUTED
        wage.save(update_fields=["status"])
        _create_dispute(raised_by=worker, assignment=wage.assignment, wage_obligation=wage, category=category,
                        description=f"[أجر فترة {period_label(pp)}] {text}".strip())
        audit(worker, "payment_disputed", "WageObligation", str(wage.pk), ip=ip, period_pay_id=pp.pk,
              declaration_id=str(declaration.pk) if declaration else None)
    pp.status = PeriodPayStatus.DISPUTED
    pp.disputed_at = now
    pp.save(update_fields=["status", "disputed_at", "updated_at"])
    audit(worker, "period_pay_reported", "PeriodPay", pp.pk, ip=ip, category=category, days=len(wages))
    what = "لم يصل" if category == "PAYMENT_NOT_RECEIVED" else "ناقص"
    _notify(pp.seat.placement.business.user, "PAYMENT_REJECTED", "reported_host", pp, what=what)
    return pp


# ── the admin settles the whole period as it settles one day ─────────────────────

@transaction.atomic
def settle(pp, admin, action, review_notes, ip=None, now=None):
    """The same settlement AdminVerifyPaymentView applies to one disputed wage, applied to every covered disputed wage
    in one transaction: verify (VERIFIED_PAID, DISPUTE_RESOLVED) or reject (back to DUE: the host pays again)."""
    from wages.models import PaymentDeclarationStatus, ProofLevel, WageObligationStatus
    from wages.views import _resolve_wage_disputes
    now = now or timezone.now()
    if action not in ("verify", "reject"):
        raise PeriodError("bad_action", "action")
    notes = (review_notes or "").strip()
    if not notes:
        raise PeriodError("notes_required", "review_notes")
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    if pp.status != PeriodPayStatus.DISPUTED:
        raise PeriodError("not_disputed")
    wages = list(covered_wages(pp).select_for_update(of=("self",)).filter(status=WageObligationStatus.DISPUTED))
    if not wages:
        raise PeriodError("not_disputed")
    verified = action == "verify"
    for wage in wages:
        declaration = wage.declarations.filter(status=PaymentDeclarationStatus.DISPUTED).order_by("-declared_at").first()
        if declaration is not None:
            declaration.status = PaymentDeclarationStatus.VERIFIED if verified else PaymentDeclarationStatus.REJECTED
            declaration.reviewed_by = admin
            declaration.reviewed_at = now
            declaration.review_notes = notes
            declaration.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_notes"])
        if verified:
            wage.mark_verified_paid(ProofLevel.DISPUTE_RESOLVED)
        else:
            wage.status = WageObligationStatus.DUE
            wage.save(update_fields=["status"])
        _resolve_wage_disputes(wage, admin, notes)
        audit(admin, "payment_verified" if verified else "payment_rejected", "PaymentDeclaration",
              str(declaration.pk) if declaration else str(wage.pk), ip=ip, notes=notes, period_pay_id=pp.pk)
    audit(admin, "period_pay_settled", "PeriodPay", pp.pk, ip=ip, decision=action, days=len(wages), notes=notes)
    note = f" ملاحظة المشرف: {notes[:100]}"
    key = "settled_verified" if verified else "settled_rejected"
    _notify(pp.seat.worker, "PAYMENT_VERIFIED" if verified else "PAYMENT_REJECTED", f"{key}_worker", pp, note=note)
    _notify(pp.seat.placement.business.user, "PAYMENT_VERIFIED" if verified else "PAYMENT_REJECTED", f"{key}_host", pp, note=note)
    refresh_status(pp, now)
    return pp


# ── the phase 5 hook ─────────────────────────────────────────────────────────────

@transaction.atomic
def extend_due_date(pp, until, actor, ip=None, now=None):
    """An approved extension (phase 5) moves the effective due date to `until`: the covered wages follow, a LATE pay
    that is no longer past due goes back to DUE and the seat resumes. Nothing else about extensions lives here."""
    now = now or timezone.now()
    today = _today(now)
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement").get(pk=pp.pk)
    pp.extended_until = until
    fields = ["extended_until", "updated_at"]
    if pp.status == PeriodPayStatus.LATE and today <= until:
        pp.status = PeriodPayStatus.DUE
        fields.append("status")
    pp.save(update_fields=fields)
    covered_wages(pp).exclude(status="VERIFIED_PAID").update(due_date=until)
    audit(actor, "period_pay_extended", "PeriodPay", pp.pk, ip=ip, until=str(until), from_due_date=str(pp.due_date))
    if pp.status == PeriodPayStatus.DUE:
        _lift_pause(pp.seat, now, today)
    return pp


# ── telling people ───────────────────────────────────────────────────────────────

def _values(pp, **extra):
    seat = pp.seat
    placement = seat.placement
    v = {"period": period_label(pp), "title": placement.title, "n": pp.days.count(), "amount": format_money(pp.total_amount),
         "due": ar_date(pp.effective_due_date), "since": ar_date(pp.late_since) if pp.late_since else "",
         "host": placement.business.legal_name, "programme": placement.programme.name}
    v.update(extra)
    return v


def _notify(recipient, kind, key, pp, **extra):
    from assignments.views import _notify as notify
    title, body = N[key]
    values = _values(pp, **extra)
    notify(recipient, kind, title.format(**values)[:200], body.format(**values), "PeriodPay", str(pp.pk))


def _email_members(pp, key, roles):
    from fund import mailer
    from fund.models import OutboxEmail
    from placements.ending import _worker_label
    from programmes.views import Fmt
    from programmes.wathb import SENDER
    programme = pp.seat.placement.programme
    members = programme.institution.members.filter(role__in=roles, user__is_active=True).select_related("user")
    for member in members:
        if not member.user.email:
            continue
        lang = "en" if member.language == "en" else "ar"
        fmt = Fmt(lang)
        values = {"programme": programme.name, "host": pp.seat.placement.business.legal_name, "title": pp.seat.placement.title,
                  "amount": fmt.money(pp.total_amount), "period": fmt.period(pp.period_start, pp.period_end),
                  "due": fmt.date(pp.effective_due_date), "worker": _worker_label(pp.seat, lang)}
        subject, body = EMAILS[key][lang]
        email = OutboxEmail.objects.create(to_email=member.user.email, subject=subject.format(**values)[:200],
                                           body=body.format(**values), kind="placements", from_name=SENDER[lang], language=lang)
        mailer.queue(email)


# ── JSON ─────────────────────────────────────────────────────────────────────────

def dispute_summary(wage):
    from placements.days import gaza_iso
    """What everyone may read of a covered day's dispute: category, status and outcome, never the text."""
    from disputes.models import Dispute
    d = Dispute.objects.filter(wage_obligation=wage).order_by("-created_at").first()
    if d is None:
        return None
    outcome = None
    if d.status in ("RESOLVED", "CLOSED"):
        outcome = "verified" if wage.status == "VERIFIED_PAID" else "rejected"
    return {"id": str(d.pk), "category": d.category, "category_display": d.get_category_display(), "status": d.status,
            "status_display": d.get_status_display(), "opened_at": gaza_iso(d.created_at),
            "resolved_at": gaza_iso(d.resolved_at), "outcome": outcome}


def _message(pp, viewer, moment):
    """The late sentence or the declared hint in the viewer's own words: the worker's (the default), the host's or
    the Wathb admin's."""
    role = getattr(viewer, "role", None)
    texts = {"late": {"BUSINESS": HOST_LATE_MESSAGE, "ADMIN": ADMIN_LATE_MESSAGE},
             "declared": {"BUSINESS": HOST_DECLARED_HINT, "ADMIN": ADMIN_DECLARED_HINT}}[moment]
    if role not in texts:
        return REPORT_HINT if moment == "declared" else WORKER_LATE_CARD.format(**_values(pp))
    return texts[role].format(**_values(pp, reference=isolated(pp.transaction_reference)))


def period_pay_json(pp, with_days=False, viewer=None):
    from placements.days import gaza_iso
    seat = pp.seat
    data = {"id": pp.pk, "seat_id": seat.pk, "placement_id": seat.placement_id, "placement_title": seat.placement.title,
            "business_name": seat.placement.business.legal_name, "worker_id": str(seat.worker_id),
            "period_start": pp.period_start.isoformat(), "period_end": pp.period_end.isoformat(), "period_display": period_label(pp),
            "pay_period": seat.placement.programme.pay_period, "days_count": pp.days.count(),
            "total_amount": pp.total_amount, "total_amount_display": format_money(pp.total_amount),
            "due_date": pp.due_date.isoformat(), "extended_until": pp.extended_until.isoformat() if pp.extended_until else None,
            "effective_due_date": pp.effective_due_date.isoformat(), "status": pp.status, "status_display": pp.get_status_display(),
            "closed_at": gaza_iso(pp.closed_at), "declared_at": gaza_iso(pp.declared_at),
            "transaction_reference": pp.transaction_reference if viewer is None or viewer.role != "WORKER" else (pp.transaction_reference[-4:] if pp.transaction_reference else ""),
            "late_since": pp.late_since.isoformat() if pp.late_since else None,
            "verified_at": gaza_iso(pp.verified_at), "disputed_at": gaza_iso(pp.disputed_at),
            "payee_wallet_last4": (seat.payee_wallet or "")[-4:], "payee_wallet_provider": seat.payee_wallet_provider,
            "late_message": _message(pp, viewer, "late") if pp.status == PeriodPayStatus.LATE else "",
            "report_hint": _message(pp, viewer, "declared") if pp.status in (PeriodPayStatus.AWAITING_ACK, PeriodPayStatus.DECLARED) else ""}
    from placements import extensions
    try:
        req = pp.extension_request
    except Exception:
        req = None
    data["extension_request"] = extensions.request_json(req) if req is not None else None
    if with_days:
        rows = []
        for day in pp.days.select_related("wage_obligation"):
            wage = day.wage_obligation
            rows.append({"work_date": day.work_date.isoformat(), "wage_id": str(wage.pk), "amount": day.amount,
                         "amount_display": format_money(day.amount), "wage_status": wage.status,
                         "wage_status_display": DAY_WAGE_LABELS.get(wage.status, wage.get_status_display()),
                         "proof_level": wage.proof_level,
                         "dispute": dispute_summary(wage)})
        data["days"] = rows
    return data
