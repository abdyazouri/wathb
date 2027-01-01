"""Placements, phase 3 (docs/PLACEMENTS.md, section 9): absent days and excuses.

A generated day whose hours ended (the placement's end time, Gaza time) with no act of the worker (attended) becomes
ABSENT: a PlacementAbsence row, once, from the scheduled cycle (yawmiyati.cycle, before the supported-day step that
opens completions, so an absent day never gets a completion or a wage). The seat goes on. The worker may add one
excuse from their phone; the host and the institution see it. The termination threshold counts the latest run of
consecutive absent days without an excuse (unexcused_streak). Nothing here touches a money state.

A placement day is never recorded by the host alone: a completion the host submits is a request the worker must
confirm (no 24-hour auto-confirmation of it), and it does not keep the day from becoming absent. When the day turns
absent, that pending request is dropped (and a host-submitted attendance still unconfirmed is cancelled), so an absent
day never holds a completion or a wage (inconsistent_days). An absent or excused day refuses attendance, completion
and confirmation from everyone (refused_absent).
"""
import logging

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from placements.models import ExcuseKind, PlacementAbsence
from programmes.services import audit

logger = logging.getLogger(__name__)

MESSAGES = {
    "not_absent": "هذا اليوم ليس يوم غياب.",
    "already_excused": "أُضيف عذر لهذا اليوم مسبقًا.",
    "excuse_kind": "اختر نوع العذر.",
    "excuse_note": "اكتب العذر باختصار (حتى ٣٠٠ حرف).",
}
WORKER_ABSENT_TITLE = "لم يُسجَّل حضورك يوم {day}"
WORKER_ABSENT_BODY = ("انتهت ساعات يوم العمل في «{title}» دون تسجيل حضورك، فسُجِّل اليوم غيابًا ولا أجر له. "
                      "إن كان لك عذر (مرض، ظرف عائلي، ظرف أمني أو إغلاق طريق) أضفه من صفحة المقعد؛ يراه المنشأة والمؤسسة.")
HOST_ABSENT_TITLE = "غياب العامل يوم {day}"
HOST_ABSENT_BODY = "لم يسجّل العامل حضوره في «{title}» يوم {day}، فسُجِّل اليوم غيابًا ولا أجر له. يستمر المقعد."
HOST_EXCUSE_TITLE = "عذر عن غياب يوم {day}"
HOST_EXCUSE_BODY = "أضاف العامل عذرًا عن غيابه في «{title}» يوم {day}: {kind}. {note}"
HOST_ABSENT_DROPPED = " لم يؤكد العامل تسجيلك لإتمام اليوم، فلم يُسجَّل."
# an absent or excused day refuses attendance, completion and confirmation, by the caller's role
ABSENT_REFUSED = {
    "WORKER": "سُجِّل هذا اليوم غيابًا، فلا يُسجَّل حضوره ولا إتمامه. إن كان لك عذر فأضفه من صفحة المقعد.",
    "BUSINESS": "سُجِّل هذا اليوم غيابًا، ولا يُسجَّل إتمامه. للعامل أن يضيف عذرًا من صفحة مقعده.",
    "ADMIN": "سُجِّل هذا اليوم غيابًا، ولا يُسجَّل حضوره ولا إتمامه.",
}
# the host's record of a placement day: on the work day only, and only a request until the worker confirms it
HOST_RECORD_ON_THE_DAY = "تسجّل الجهة المستضيفة اليوم في يوم العمل نفسه فقط، ويؤكده العامل."
HOST_RECORD_WAITING = "سجّلت إتمام هذا اليوم، وهو بانتظار تأكيد العامل. لا يُسجَّل اليوم إلا بتأكيده."
WORKER_HOST_RECORDED_TITLE = "تسجيل إتمام اليوم: {title}"
WORKER_HOST_RECORDED_BODY = "سجّلت الجهة المستضيفة إتمام اليوم. هل هذا صحيح؟ أكّده من صفحة اليوم؛ لا يُسجَّل اليوم من دون تأكيدك."


class AbsenceError(Exception):
    def __init__(self, code, field=None):
        self.code, self.field = code, field
        self.detail = MESSAGES[code]
        super().__init__(self.detail)


def attended(assignment):
    """The worker's own act on the day: an attendance record the worker submitted (or confirmed, when the host
    submitted it), or a completion the worker submitted or confirmed. A record the host alone made, or a 24-hour
    auto-confirmation, never counts: a placement day is never recorded by the host alone."""
    from assignments.models import AttendanceStatus, CompletionRecord
    mine = Q(submitted_by_id=assignment.worker_id) | Q(confirmed_by_id=assignment.worker_id)
    if assignment.attendance_records.filter(status__in=[AttendanceStatus.SUBMITTED, AttendanceStatus.CONFIRMED]).filter(mine).exists():
        return True
    return CompletionRecord.objects.filter(assignment=assignment).filter(mine).exists()


def absence_of(assignment):
    """The day's PlacementAbsence row, or None."""
    try:
        return assignment.placement_absence
    except Exception:
        return None


def refusal(assignment, role):
    """The sentence that refuses attendance, completion or confirmation on an absent or excused generated day, by the
    caller's role; None for an ordinary day or a day not marked absent."""
    if assignment.job.placement_seat_id is None or absence_of(assignment) is None:
        return None
    return ABSENT_REFUSED.get(role) or ABSENT_REFUSED["ADMIN"]


def refused_absent(assignment, role):
    """The 400 response for refusal(), or None."""
    from rest_framework import status
    from rest_framework.response import Response
    message = refusal(assignment, role)
    if message is None:
        return None
    return Response({"error": "placement_absent", "detail": message}, status=status.HTTP_400_BAD_REQUEST)


def inconsistent_days():
    """Generated days that hold both an absence and a completion or a wage: the repair check, always empty."""
    from assignments.models import Assignment
    rows = (Assignment.objects.filter(job__placement_seat__isnull=False, placement_absence__isnull=False)
            .filter(Q(completion_record__isnull=False) | Q(wage_obligation__isnull=False)))
    return list(rows.values_list("pk", flat=True))


def is_unattended_placement_day(assignment):
    """For assignments.supported_days: a generated day with no attendance is never opened for completion."""
    return assignment.job.placement_seat_id is not None and not attended(assignment)


def _due(now, seat=None):
    """Generated days whose hours have ended, not yet marked, with no attendance and no completion."""
    from assignments.models import Assignment, AssignmentStatus
    from assignments.supported_days import day_end
    from placements.days import GAZA
    today = timezone.localtime(now, GAZA).date()
    rows = (Assignment.objects.filter(job__placement_seat__isnull=False, job__work_date__lte=today,
                                      status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE],
                                      placement_absence__isnull=True)
            .select_related("job__placement_seat__placement", "job__business__user", "worker"))
    if seat is not None:
        rows = rows.filter(job__placement_seat=seat)
    return [a for a in rows if day_end(a.job) <= now and not attended(a)]


def mark_absences(now=None, seat=None):
    """The scheduled step (and on demand for one seat): each due day becomes ABSENT once. Returns how many were
    marked. Nothing while PLACEMENTS_ENABLED is off."""
    from placements.services import enabled
    if not enabled():
        return 0
    now = now or timezone.now()
    marked = 0
    for assignment in _due(now, seat):
        try:
            if _mark(assignment, now) is not None:
                marked += 1
        except Exception:
            logger.exception("Marking assignment %s absent failed; retried on the next run", assignment.pk)
    return marked


def _mark(assignment, now):
    from yawmiyati.money import ar_date
    seat = assignment.job.placement_seat
    day = assignment.job.work_date
    from assignments.models import AttendanceRecord, AttendanceStatus, CompletionRecord
    dropped = False
    try:
        with transaction.atomic():
            absence = PlacementAbsence.objects.create(seat=seat, assignment=assignment, work_date=day)
            # the host's pending record (the worker never confirmed it) goes with the absence, and so does a
            # host-submitted attendance the worker never confirmed: an absent day holds no completion
            for record in CompletionRecord.objects.filter(assignment=assignment):
                audit(None, "placement_host_record_dropped", "CompletionRecord", str(record.pk), seat_id=seat.pk,
                      assignment_id=str(assignment.pk), work_date=str(day), submitted_by=str(record.submitted_by_id))
                record.delete()
                dropped = True
            AttendanceRecord.objects.filter(assignment=assignment, status=AttendanceStatus.SUBMITTED) \
                .exclude(submitted_by_id=assignment.worker_id).update(status=AttendanceStatus.CANCELLED)
    except IntegrityError:  # marked by another run at the same moment
        return None
    audit(None, "placement_day_absent", "PlacementAbsence", absence.pk, seat_id=seat.pk, placement_id=seat.placement_id,
          assignment_id=str(assignment.pk), work_date=str(day))
    title = seat.placement.title
    _notify(assignment.worker, "WORKER_ABSENCE", WORKER_ABSENT_TITLE.format(day=ar_date(day)),
            WORKER_ABSENT_BODY.format(title=title), "PlacementAbsence", str(absence.pk))
    _notify(assignment.job.business.user, "WORKER_ABSENCE", HOST_ABSENT_TITLE.format(day=ar_date(day)),
            HOST_ABSENT_BODY.format(title=title, day=ar_date(day)) + (HOST_ABSENT_DROPPED if dropped else ""),
            "PlacementAbsence", str(absence.pk))
    return absence


@transaction.atomic
def excuse(absence, worker, kind, note, ip=None):
    """The worker's one excuse for an absent day."""
    from yawmiyati.money import ar_date
    absence = PlacementAbsence.objects.select_for_update(of=("self",)).select_related("seat__placement__business__user").get(pk=absence.pk)
    if absence.seat.worker_id != worker.pk:
        raise AbsenceError("not_absent")
    if absence.excused:
        raise AbsenceError("already_excused")
    if kind not in ExcuseKind.values:
        raise AbsenceError("excuse_kind", "kind")
    note = (note or "").strip()
    if len(note) > 300:
        raise AbsenceError("excuse_note", "note")
    absence.excuse_kind = kind
    absence.excuse_note = note
    absence.excused_at = timezone.now()
    absence.save(update_fields=["excuse_kind", "excuse_note", "excused_at"])
    audit(worker, "placement_day_excused", "PlacementAbsence", absence.pk, ip=ip, seat_id=absence.seat_id,
          work_date=str(absence.work_date), kind=kind)
    placement = absence.seat.placement
    _notify(placement.business.user, "WORKER_ABSENCE", HOST_EXCUSE_TITLE.format(day=ar_date(absence.work_date)),
            HOST_EXCUSE_BODY.format(title=placement.title, day=ar_date(absence.work_date),
                                    kind=absence.get_excuse_kind_display(), note=note).strip(),
            "PlacementAbsence", str(absence.pk))
    return absence


def unexcused_streak(seat, now=None):
    """The latest run of consecutive absent days without an excuse, oldest first, over the seat's days whose hours
    have ended. A day the worker attended, or an excused one, ends the run; the current day, while its hours run,
    is skipped. Days not yet marked are marked first (idempotent)."""
    from assignments.models import Assignment
    from assignments.supported_days import day_end
    now = now or timezone.now()
    mark_absences(now, seat=seat)
    absences = {a.assignment_id: a for a in seat.absences.all()}
    streak = []
    for task in Assignment.objects.filter(job__placement_seat=seat).select_related("job").order_by("-job__work_date"):
        if day_end(task.job) > now:
            continue
        absence = absences.get(task.pk)
        if absence is None or absence.excused:
            break
        streak.append(absence.work_date)
    return list(reversed(streak))


def absence_json(a):
    from placements.days import gaza_iso
    return {"id": a.pk, "seat_id": a.seat_id, "work_date": a.work_date.isoformat(), "marked_at": a.marked_at.isoformat(),
            "excused": a.excused, "excuse_kind": a.excuse_kind or None,
            "excuse_kind_display": a.get_excuse_kind_display() if a.excuse_kind else "",
            "excuse_note": a.excuse_note, "excused_at": gaza_iso(a.excused_at)}


def _notify(recipient, kind, title, body, related_model, related_id):
    from assignments.views import _notify as notify
    notify(recipient, kind, title, body, related_model, related_id)
