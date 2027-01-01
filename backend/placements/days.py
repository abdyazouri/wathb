"""Placements, phase 2 (docs/PLACEMENTS.md, section 8): the days of a seat.

Each work day of an active seat is a real JobListing + JobApplication + Assignment, created by the server in the
accepted state and linked to the seat through JobListing.placement_seat. Days are generated one day ahead: the
scheduled cycle (yawmiyati.cycle, every 15 minutes) generates tomorrow's days once Gaza time has passed
GENERATE_AFTER_HOUR, today's days whenever they are missing (a seat accepted today, a run that was missed), and the
same function runs on demand when a seat is accepted on a working day. Idempotent: the unique constraint
(seat, work date) makes a second run create nothing.

Generated days never appear in a browse or search list (exclude_generated); the ledger, the day log and the reports
count them like any supported day. On confirmation their wage is recorded with a due date at the end of the pay
period plus the grace (wage_terms), in status PENDING: paying it is phase 4.
"""
import calendar
import datetime
import logging
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone

from placements.models import Placement, PlacementSeat, PlacementStatus, SeatStatus
from programmes.services import audit

logger = logging.getLogger(__name__)
GAZA = ZoneInfo("Asia/Gaza")


def gaza_date(dt):
    """The Gaza calendar date of an aware moment (a decision at 00:37 on the 1st is the 1st, never the UTC 31st)."""
    return timezone.localtime(dt, GAZA).date() if dt else None


def gaza_iso(dt):
    """An aware moment for the apps, written in Gaza time (its first ten characters are the Gaza date)."""
    return timezone.localtime(dt, GAZA).isoformat() if dt else None
GENERATE_AFTER_HOUR = 20  # Gaza time: tomorrow's days exist from eight in the evening
GENERATED_NOTE = "يوم عمل ضمن فرصة عمل ممتدة، أنشأه التطبيق للمقعد."


def enabled():
    from placements.services import enabled as on
    return on()


def exclude_generated(qs, prefix=""):
    """Leaves the generated days out of a queryset of opportunities (prefix "" ), applications or tasks
    (prefix "job__"), or wages (prefix "assignment__job__")."""
    return qs.filter(**{f"{prefix}placement_seat__isnull": True})


def is_placement_day(assignment):
    return assignment.job.placement_seat_id is not None


# ── a generated day is never cancelled or edited one by one ──────────────────────
# A seat ends through «الانسحاب من المقعد» (the worker) or «طلب إنهاء المقعد» (the host, decided by the programme);
# a missed day is an absence with its excuse rule. Cancelling one day would leave it neither recorded nor absent, reopen
# its listing through refresh_fill_status and skip the absence counter, so every daily endpoint that changes a task
# or its opportunity refuses a generated day (refusal), for the worker, the host and the admin alike.
NO_CANCEL = {
    "WORKER": "لا يُلغى يوم من فرصة عمل ممتدة. إن تعذّر حضورك فأضف عذرًا من صفحة المقعد، وللخروج من الفرصة استخدم "
              "«الانسحاب من المقعد».",
    "BUSINESS": "لا يُلغى يوم من فرصة عمل ممتدة. إن لم يحضر العامل يُسجَّل غيابه تلقائيًا، ولإنهاء المقعد استخدم "
                "«طلب إنهاء المقعد».",
    "ADMIN": "لا يُلغى يوم من فرصة عمل ممتدة. يُنهى المقعد بطلب إنهاء من الجهة المستضيفة يقرر فيه مدير البرنامج، "
             "أو بانسحاب العامل.",
}
NO_EDIT = {
    "BUSINESS": "لا يُعدَّل يوم من فرصة عمل ممتدة: شروطه هي شروط المقعد. لإنهاء المقعد استخدم «طلب إنهاء المقعد».",
    "ADMIN": "لا يُعدَّل يوم من فرصة عمل ممتدة: شروطه هي شروط المقعد.",
}


def refusal(job, role, change="cancel"):
    """The Arabic sentence that refuses cancelling (change="cancel") or editing (change="edit") one generated day, by
    the caller's role; None for an ordinary opportunity."""
    if job.placement_seat_id is None:
        return None
    table = NO_EDIT if change == "edit" else NO_CANCEL
    return table.get(role) or table["ADMIN"]


def refused(job, role, change="cancel"):
    """The 400 response for refusal(), or None."""
    from rest_framework import status
    from rest_framework.response import Response
    message = refusal(job, role, change)
    if message is None:
        return None
    return Response({"error": "placement_day", "detail": message}, status=status.HTTP_400_BAD_REQUEST)


# ── the pay period and the recorded wage ─────────────────────────────────────────

def period_end(programme, day):
    """The last day of the pay period that holds day: the calendar week (Saturday to Friday) or the month."""
    from programmes.models import PayPeriod
    if programme.pay_period == PayPeriod.WEEK:
        from programmes.ledger import week_start
        return week_start(day) + datetime.timedelta(days=6)
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def wage_terms(assignment):
    """For a generated day: (due date, status) of its wage, the «recorded» state. None for an ordinary day."""
    seat = assignment.job.placement_seat
    if seat is None:
        return None
    from wages.models import WageObligationStatus
    programme = seat.placement.programme
    due = period_end(programme, assignment.job.work_date) + datetime.timedelta(days=programme.pay_grace_days)
    return due, WageObligationStatus.PENDING


# ── generation ───────────────────────────────────────────────────────────────────

def _today(now):
    return timezone.localtime(now, GAZA).date()


def day_terms(seat):
    """What a generated day copies from the seat: the terms frozen at acceptance."""
    return seat.terms_snapshot or {}


def ensure_day(seat, day, now=None):
    """The day's records for the seat, created once. Returns (listing, created). The seat must be ACTIVE and the
    day a working day of the placement; otherwise nothing is created and None is returned."""
    from assignments.models import Assignment, AssignmentStatus
    from jobs.models import ApplicationStatus, JobApplication, JobListing, JobListingStatus
    placement = seat.placement
    if seat.status != SeatStatus.ACTIVE or not placement.is_working_day(day) \
            or placement.status not in (PlacementStatus.PUBLISHED, PlacementStatus.RUNNING) \
            or (seat.generate_from is not None and day < seat.generate_from):  # missed during a pause: never created
        return None, False
    now = now or timezone.now()
    terms = day_terms(seat)
    try:
        with transaction.atomic():
            listing, created = JobListing.objects.get_or_create(
                placement_seat=seat, work_date=day,
                defaults=dict(
                    business=placement.business, category=terms.get("category") or placement.category,
                    title=terms.get("title") or placement.title, description=GENERATED_NOTE,
                    location_address=terms.get("location_address") or placement.location_address or "",
                    location_city=terms.get("location_city") or placement.location_city or "",
                    start_time=placement.start_time, end_time=placement.end_time, num_workers_needed=1,
                    wage_amount=int(terms.get("daily_wage") or placement.daily_wage), status=JobListingStatus.FILLED,
                    programme=placement.programme, published_at=now))
            if not created:
                return listing, False
            application = JobApplication.objects.create(job=listing, worker=seat.worker,
                                                        status=ApplicationStatus.ACCEPTED,
                                                        terms_at_apply=listing.material_terms_snapshot())
            Assignment.objects.create(job=listing, worker=seat.worker, application=application,
                                      terms_snapshot=listing.material_terms_snapshot(),
                                      payee_wallet=seat.payee_wallet, payee_wallet_provider=seat.payee_wallet_provider,
                                      status=AssignmentStatus.ACCEPTED, accepted_at=now)
    except IntegrityError:  # the same day, created at the same moment by another run
        return JobListing.objects.filter(placement_seat=seat, work_date=day).first(), False
    audit(None, "placement_day_generated", "JobListing", listing.pk, seat_id=seat.pk, placement_id=placement.pk,
          work_date=str(day))
    return listing, True


def _advance_states(today):
    """Seats whose start day has come become ACTIVE; placements start and end with their dates; seats of an ended
    placement are COMPLETED. Each change is audited."""
    for placement in Placement.objects.filter(status=PlacementStatus.PUBLISHED, start_date__lte=today):
        placement.status = PlacementStatus.RUNNING
        placement.save(update_fields=["status"])
        audit(None, "placement_started", "Placement", placement.pk)
    for seat in PlacementSeat.objects.filter(status=SeatStatus.ACCEPTED, placement__start_date__lte=today,
                                             placement__status__in=[PlacementStatus.PUBLISHED, PlacementStatus.RUNNING]):
        seat.status = SeatStatus.ACTIVE
        seat.save(update_fields=["status"])
        audit(None, "seat_activated", "PlacementSeat", seat.pk, placement_id=seat.placement_id)
    for placement in Placement.objects.filter(status=PlacementStatus.RUNNING, end_date__lt=today):
        placement.status = PlacementStatus.ENDED
        placement.save(update_fields=["status"])
        audit(None, "placement_ended", "Placement", placement.pk)
        for seat in placement.seats.filter(status__in=[SeatStatus.ACCEPTED, SeatStatus.ACTIVE, SeatStatus.PAUSED_UNPAID]):
            seat.status = SeatStatus.COMPLETED
            seat.ended_at = timezone.now()
            seat.save(update_fields=["status", "ended_at"])
            audit(None, "seat_completed", "PlacementSeat", seat.pk, placement_id=placement.pk)
    for placement in Placement.objects.filter(status=PlacementStatus.PUBLISHED, end_date__lt=today):
        placement.status = PlacementStatus.ENDED  # never started: nobody was seated before its last day
        placement.save(update_fields=["status"])
        audit(None, "placement_ended", "Placement", placement.pk)


def generate(now=None):
    """The scheduled step: today's missing days for every active seat, and tomorrow's once Gaza time has passed
    GENERATE_AFTER_HOUR. Returns how many days were created. Nothing while PLACEMENTS_ENABLED is off."""
    if not enabled():
        return 0
    now = now or timezone.now()
    today = _today(now)
    targets = [today]
    if timezone.localtime(now, GAZA).hour >= GENERATE_AFTER_HOUR:
        targets.append(today + datetime.timedelta(days=1))
    created = 0
    try:
        _advance_states(today)
    except Exception:
        logger.exception("Advancing placement states failed; retried on the next run")
    seats = PlacementSeat.objects.filter(status=SeatStatus.ACTIVE).select_related("placement__programme", "worker")
    for seat in seats:
        for day in targets:
            try:
                _, was_created = ensure_day(seat, day, now)
                created += int(was_created)
            except Exception:
                logger.exception("Generating the day %s of seat %s failed; retried on the next run", day, seat.pk)
    return created


def generate_on_accept(seat, now=None):
    """When a seat is accepted on a working day, today's day exists at once (and tomorrow's after the hour)."""
    now = now or timezone.now()
    today = _today(now)
    created = 0
    targets = [today]
    if timezone.localtime(now, GAZA).hour >= GENERATE_AFTER_HOUR:
        targets.append(today + datetime.timedelta(days=1))
    for day in targets:
        _, was_created = ensure_day(seat, day, now)
        created += int(was_created)
    return created


# ── what a day is at ─────────────────────────────────────────────────────────────

UPCOMING, ATTENDED, DONE, RECORDED, VERIFIED = "UPCOMING", "ATTENDED", "DONE", "RECORDED", "VERIFIED"
ABSENT, EXCUSED = "ABSENT", "EXCUSED"  # phase 3 (section 9): no attendance by the end of the hours; with an excuse
DAY_LABELS = {UPCOMING: "قادم", ATTENDED: "حضر", DONE: "أتمّ", RECORDED: "مسجَّل", VERIFIED: "موثّق",
              ABSENT: "غائب", EXCUSED: "غائب بعذر"}


def day_state(assignment):
    """UPCOMING until the worker confirms attendance, ATTENDED, DONE when the day is marked done, RECORDED once the
    host confirmed it (its wage exists), VERIFIED when that wage was paid and acknowledged (phase 4); ABSENT or
    EXCUSED when its hours ended with no attendance (phase 3)."""
    from assignments.models import AttendanceStatus, CompletionStatus
    wage = getattr(assignment, "wage_obligation", None)
    if wage is not None and wage.status == "VERIFIED_PAID":
        return VERIFIED
    absence = _absence(assignment)
    if absence is not None:
        return EXCUSED if absence.excused else ABSENT
    completion = getattr(assignment, "completion_record", None) if hasattr(assignment, "completion_record") else None
    try:
        completion = assignment.completion_record
    except Exception:
        completion = None
    if completion is not None and completion.status == CompletionStatus.CONFIRMED:
        return RECORDED
    if completion is not None and completion.status == CompletionStatus.SUBMITTED:
        return DONE
    if assignment.attendance_records.filter(status__in=[AttendanceStatus.SUBMITTED, AttendanceStatus.CONFIRMED]).exists():
        return ATTENDED
    return UPCOMING


def _absence(assignment):
    try:
        return assignment.placement_absence
    except Exception:
        return None


def seat_days(seat):
    """The generated days of a seat, oldest first, each with its assignment, state and, for an absent day, its
    excuse (placements.absence)."""
    from assignments.models import Assignment
    from placements.absence import absence_json
    rows = (Assignment.objects.filter(job__placement_seat=seat).select_related("job", "wage_obligation", "placement_absence")
            .order_by("job__work_date"))
    out = []
    for task in rows:
        state = day_state(task)
        absence = _absence(task)
        out.append({"work_date": task.job.work_date.isoformat(), "job_id": str(task.job_id), "assignment_id": str(task.pk),
                    "assignment_status": task.status, "state": state, "state_display": DAY_LABELS[state],
                    "wage_due_date": task.wage_obligation.due_date.isoformat() if getattr(task, "wage_obligation", None) else None,
                    "absence": absence_json(absence) if absence is not None else None})
    return out


def next_working_day(placement, after):
    day = after + datetime.timedelta(days=1)
    while day <= placement.end_date:
        if placement.is_working_day(day):
            return day
        day += datetime.timedelta(days=1)
    return None
