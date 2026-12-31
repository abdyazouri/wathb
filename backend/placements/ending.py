"""Placements, phase 3 (docs/PLACEMENTS.md, section 9): termination requests and withdrawal.

- The host may send a termination request once a seat has absence_threshold_days (the programme's) consecutive
  absent days without an excuse. The request goes to the institution; only a MANAGER of that institution approves
  or refuses it. The host can never end a seat by itself.
- The worker may withdraw from a held seat at any time with a reason.
- A seat that ends early (TERMINATED, WITHDRAWN) stops generating days; its untouched future day records are dropped;
  its recorded days stay owed (their wages are not touched). The placement then has a free seat again for another
  listed worker, within seat_count (placing.offer and placing.accept count held seats only).
The institution's MANAGER and ME members are told by email (fund.mailer, as the balance emails); every event is
audited.
"""
from django.db import transaction
from django.utils import timezone

from placements.absence import unexcused_streak
from placements.models import HELD_SEAT_STATUSES, PlacementSeat, SeatStatus, TerminationRequest, TerminationRequestStatus
from programmes.models import MemberRole
from programmes.services import audit

MESSAGES = {
    "not_held": "هذا المقعد ليس نشطًا.",
    "below_threshold": "لا يمكن طلب إنهاء المقعد قبل {n} أيام غياب متتالية بلا عذر (الغياب المتتالي الآن: {streak}).",
    "request_pending": "يوجد طلب إنهاء قيد النظر لهذا المقعد.",
    "not_pending": "هذا الطلب ليس قيد النظر.",
    "not_manager": "يقرر في طلبات الإنهاء مدير البرنامج في المؤسسة فقط.",
    "reason_required": "اكتب سبب الانسحاب.",
    "reason_long": "السبب حتى ٥٠٠ حرف.",
}
TOLD_ROLES = (MemberRole.MANAGER, MemberRole.ME)
TERMINATION_REASON = "أنهت المؤسسة المقعد بناءً على طلب الجهة المستضيفة."

HOST_REQUEST_SENT_TITLE = "أُرسل طلب إنهاء المقعد إلى المؤسسة"
HOST_REQUEST_SENT_BODY = ("أُرسل طلبك لإنهاء مقعد العامل في «{title}» إلى المؤسسة بعد {n} أيام غياب متتالية بلا عذر. "
                          "يقرر فيه مدير البرنامج، ونخبرك بالنتيجة. يستمر المقعد حتى ذلك الحين.")
HOST_APPROVED_TITLE = "وافقت المؤسسة على إنهاء المقعد"
HOST_APPROVED_BODY = "وافقت المؤسسة على طلبك، وأُنهي مقعد العامل في «{title}». الأيام المسجَّلة تبقى مستحقة وتُدفع في موعدها. {note}"
HOST_REFUSED_TITLE = "رفضت المؤسسة إنهاء المقعد"
HOST_REFUSED_BODY = "رفضت المؤسسة طلبك لإنهاء مقعد العامل في «{title}». يستمر المقعد. {note}"
WORKER_TERMINATED_TITLE = "أُنهي مقعدك في «{title}»"
WORKER_TERMINATED_BODY = ("أنهت المؤسسة مقعدك في فرصة العمل الممتدة «{title}» بعد غياب متتالٍ بلا عذر. "
                          "أيامك المسجَّلة تبقى مستحقة وتُدفع في موعدها.")
HOST_WITHDRAWN_TITLE = "انسحب العامل من «{title}»"
HOST_WITHDRAWN_BODY = "انسحب العامل من مقعده في فرصة العمل الممتدة «{title}». السبب: {reason}. الأيام المسجَّلة تبقى مستحقة. المقعد متاح الآن لعامل آخر من قائمة البرنامج."
WORKER_WITHDRAWN_TITLE = "سُجِّل انسحابك من «{title}»"
WORKER_WITHDRAWN_BODY = "سُجِّل انسحابك من مقعدك في «{title}». أيامك المسجَّلة تبقى مستحقة وتُدفع في موعد الفترة."

EMAILS = {
    "request": {
        "ar": ("طلب إنهاء مقعد في «{programme}»",
               "طلبت الجهة المستضيفة {host} إنهاء مقعد العامل {worker} في فرصة العمل الممتدة «{title}» بعد {n} أيام غياب "
               "متتالية بلا عذر ({days}). السبب: {reason}\n\nيقرر في الطلب مدير البرنامج من صفحة «طلبات الإنهاء» في حساب المؤسسة. "
               "يستمر المقعد حتى القرار."),
        "en": ("Termination request for a seat in «{programme}»",
               "The host {host} asked to end the seat of worker {worker} in the placement «{title}» after {n} consecutive "
               "absent days without an excuse ({days}). Reason: {reason}\n\nThe programme manager decides on the "
               "«Termination requests» page of the institution account. The seat continues until then."),
    },
    "withdrawal": {
        "ar": ("انسحاب عامل من مقعد في «{programme}»",
               "انسحب العامل {worker} من مقعده في فرصة العمل الممتدة «{title}» لدى {host}. السبب: {reason}\n\n"
               "أيامه المسجَّلة تبقى مستحقة وتُدفع في موعد الفترة. المقعد متاح الآن لعامل آخر من قائمة البرنامج."),
        "en": ("A worker withdrew from a seat in «{programme}»",
               "Worker {worker} withdrew from their seat in the placement «{title}» at {host}. Reason: {reason}\n\n"
               "Their recorded days stay owed and are paid at the period's close. The seat is open again for another "
               "listed worker."),
    },
}


class EndingError(Exception):
    def __init__(self, code, field=None, **fmt):
        self.code, self.field = code, field
        self.detail = MESSAGES[code].format(**fmt)
        super().__init__(self.detail)


# ── termination requests ─────────────────────────────────────────────────────────

def threshold(seat):
    return seat.placement.programme.absence_threshold_days


def may_request_termination(seat, now=None):
    """(allowed, streak dates): the host may ask once the unexcused run reaches the programme's threshold, on a held
    seat with no request pending."""
    if seat.status not in HELD_SEAT_STATUSES:
        return False, []
    streak = unexcused_streak(seat, now)
    pending = seat.termination_requests.filter(status=TerminationRequestStatus.PENDING).exists()
    return len(streak) >= threshold(seat) and not pending, streak


@transaction.atomic
def request_termination(seat, actor, reason="", ip=None, now=None):
    seat = PlacementSeat.objects.select_for_update(of=("self",)).select_related("placement__programme__institution", "placement__business__user",
                                                                     "worker__worker_profile").get(pk=seat.pk)
    if seat.status not in HELD_SEAT_STATUSES:
        raise EndingError("not_held")
    if seat.termination_requests.filter(status=TerminationRequestStatus.PENDING).exists():
        raise EndingError("request_pending")
    streak = unexcused_streak(seat, now)
    if len(streak) < threshold(seat):
        raise EndingError("below_threshold", n=threshold(seat), streak=len(streak))
    reason = (reason or "").strip()[:500]
    req = TerminationRequest.objects.create(seat=seat, requested_by=actor, reason=reason,
                                            absent_days=[d.isoformat() for d in streak])
    audit(actor, "termination_requested", "TerminationRequest", req.pk, ip=ip, seat_id=seat.pk, placement_id=seat.placement_id,
          absent_days=req.absent_days)
    placement = seat.placement
    _notify(placement.business.user, "ADMIN_ANNOUNCEMENT", HOST_REQUEST_SENT_TITLE,
            HOST_REQUEST_SENT_BODY.format(title=placement.title, n=len(streak)), "TerminationRequest", str(req.pk))
    _tell_members(placement.programme, "request", seat=seat, host=placement.business.legal_name, title=placement.title,
                  n=len(streak), days="، ".join(req.absent_days), reason=reason or "(بلا سبب مكتوب)")
    return req


def may_decide(member, req):
    """Only a MANAGER of the institution that runs the seat's programme."""
    return (member is not None and member.role == MemberRole.MANAGER
            and member.institution_id == req.seat.placement.programme.institution_id)


@transaction.atomic
def decide_termination(req, member, approve, note="", ip=None, now=None):
    req = (TerminationRequest.objects.select_for_update(of=("self",))
           .select_related("seat__placement__programme", "seat__placement__business__user", "seat__worker").get(pk=req.pk))
    if not may_decide(member, req):
        raise EndingError("not_manager")
    if req.status != TerminationRequestStatus.PENDING:
        raise EndingError("not_pending")
    note = (note or "").strip()[:300]
    req.status = TerminationRequestStatus.APPROVED if approve else TerminationRequestStatus.REFUSED
    req.decided_by = member.user
    req.decided_at = timezone.now()
    req.decision_note = note
    req.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    seat, placement = req.seat, req.seat.placement
    action = "termination_approved" if approve else "termination_refused"
    audit(member.user, action, "TerminationRequest", req.pk, ip=ip, seat_id=seat.pk, placement_id=placement.pk, note=note)
    if approve:
        _end_seat(seat, SeatStatus.TERMINATED, TERMINATION_REASON, member.user, ip, now)
        _notify(placement.business.user, "ASSIGNMENT_CANCELLED", HOST_APPROVED_TITLE,
                HOST_APPROVED_BODY.format(title=placement.title, note=note).strip(), "PlacementSeat", str(seat.pk))
        _notify(seat.worker, "ASSIGNMENT_CANCELLED", WORKER_TERMINATED_TITLE.format(title=placement.title),
                WORKER_TERMINATED_BODY.format(title=placement.title), "PlacementSeat", str(seat.pk))
    else:
        _notify(placement.business.user, "ADMIN_ANNOUNCEMENT", HOST_REFUSED_TITLE,
                HOST_REFUSED_BODY.format(title=placement.title, note=note).strip(), "TerminationRequest", str(req.pk))
    return req


# ── withdrawal ───────────────────────────────────────────────────────────────────

@transaction.atomic
def withdraw_seat(seat, worker, reason, ip=None, now=None):
    seat = PlacementSeat.objects.select_for_update(of=("self",)).select_related("placement__programme__institution",
                                                                     "placement__business__user", "worker__worker_profile").get(pk=seat.pk)
    if seat.worker_id != worker.pk or seat.status not in HELD_SEAT_STATUSES:
        raise EndingError("not_held")
    reason = (reason or "").strip()
    if not reason:
        raise EndingError("reason_required", "reason")
    if len(reason) > 500:
        raise EndingError("reason_long", "reason")
    _end_seat(seat, SeatStatus.WITHDRAWN, reason, worker, ip, now)
    placement = seat.placement
    _notify(placement.business.user, "ASSIGNMENT_CANCELLED", HOST_WITHDRAWN_TITLE.format(title=placement.title),
            HOST_WITHDRAWN_BODY.format(title=placement.title, reason=reason[:100]), "PlacementSeat", str(seat.pk))
    _notify(worker, "ASSIGNMENT_CANCELLED", WORKER_WITHDRAWN_TITLE.format(title=placement.title),
            WORKER_WITHDRAWN_BODY.format(title=placement.title), "PlacementSeat", str(seat.pk))
    _tell_members(placement.programme, "withdrawal", seat=seat, host=placement.business.legal_name, title=placement.title,
                  reason=reason)
    return seat


# ── ending a seat early ──────────────────────────────────────────────────────────

def _end_seat(seat, new_status, reason, actor, ip, now=None):
    """The seat stops: its status, when and why; its untouched day records from today on are dropped (no attendance,
    no completion, no absence, no wage: nothing happened on them); recorded days are not touched. Generation stops by
    itself (placements.days.ensure_day creates days for ACTIVE seats only). A pending termination request closes."""
    from placements.days import GAZA
    now = now or timezone.now()
    today = timezone.localtime(now, GAZA).date()
    action = "seat_withdrawn" if new_status == SeatStatus.WITHDRAWN else "seat_terminated"
    seat.status = new_status
    seat.ended_at = now
    seat.end_reason = reason[:500]
    seat.save(update_fields=["status", "ended_at", "end_reason"])
    audit(actor, action, "PlacementSeat", seat.pk, ip=ip, placement_id=seat.placement_id, reason=reason[:500])
    dropped = drop_untouched_days(seat, today, actor, ip)
    closed = seat.termination_requests.filter(status=TerminationRequestStatus.PENDING)
    for req in closed:
        req.status = TerminationRequestStatus.CLOSED
        req.decided_at = now
        req.save(update_fields=["status", "decided_at"])
        audit(actor, "termination_closed", "TerminationRequest", req.pk, ip=ip, seat_id=seat.pk)
    return dropped


def drop_untouched_days(seat, from_day, actor, ip=None):
    """Deletes the seat's generated days on or after from_day that nothing touched. Returns their dates."""
    from assignments.models import Assignment
    from jobs.models import JobApplication, JobListing
    from wages.models import WageObligation
    dropped = []
    rows = (Assignment.objects.filter(job__placement_seat=seat, job__work_date__gte=from_day)
            .select_related("job", "application").order_by("job__work_date"))
    for task in rows:
        if (task.attendance_records.exists() or hasattr(task, "completion_record")
                or hasattr(task, "placement_absence") or WageObligation.objects.filter(assignment=task).exists()):
            continue
        listing, application = task.job, task.application
        day = listing.work_date
        task.delete()
        if application is not None:
            application.delete()
        JobApplication.objects.filter(job=listing).delete()
        listing.delete()
        audit(actor, "placement_day_dropped", "JobListing", listing.pk, ip=ip, seat_id=seat.pk, work_date=str(day))
        dropped.append(day)
    return dropped


# ── telling people ───────────────────────────────────────────────────────────────

def _worker_label(seat, lang="ar"):
    """The programme pseudonym («عامل ١٢»), as every institution page shows workers; never a name or a phone."""
    from programmes.i18n import text
    from programmes.models import EligibleWorker
    from programmes.views import Fmt, worker_label
    programme = seat.placement.programme
    eligible = EligibleWorker.objects.filter(programme=programme, worker=seat.worker).first()
    return worker_label(programme, text(lang), Fmt(lang), eligible, seat.worker)


def _tell_members(programme, kind, **fmt):
    """An email to each MANAGER and ME member of the institution, in the member's language (fund.mailer, the same
    outbox the balance emails use)."""
    from fund import mailer
    from fund.models import OutboxEmail
    from programmes.wathb import SENDER
    members = programme.institution.members.filter(role__in=TOLD_ROLES, user__is_active=True).select_related("user")
    for member in members:
        if not member.user.email:
            continue
        lang = "en" if member.language == "en" else "ar"
        subject, body = EMAILS[kind][lang]
        values = dict(fmt, programme=programme.name, worker=_worker_label(fmt["seat"], lang))
        email = OutboxEmail.objects.create(to_email=member.user.email, subject=subject.format(**values)[:200],
                                           body=body.format(**values), kind="placements", from_name=SENDER[lang], language=lang)
        mailer.queue(email)


def _notify(recipient, kind, title, body, related_model, related_id):
    from assignments.views import _notify as notify
    notify(recipient, kind, title, body, related_model, related_id)


# ── JSON ─────────────────────────────────────────────────────────────────────────

def request_json(r):
    from placements.days import gaza_iso
    seat = r.seat
    return {"id": r.pk, "seat_id": seat.pk, "placement_id": seat.placement_id, "placement_title": seat.placement.title,
            "worker_id": str(seat.worker_id), "status": r.status, "status_display": r.get_status_display(),
            "reason": r.reason, "absent_days": list(r.absent_days or []), "created_at": gaza_iso(r.created_at),
            "decided_at": gaza_iso(r.decided_at), "decision_note": r.decision_note}


def seat_absences_json(seat, now=None):
    """What the parties see of a seat's absences: each absent day with its excuse, the unexcused run, the programme's
    threshold, whether the host may ask now, and the requests so far."""
    from placements.days import gaza_iso
    from placements.absence import absence_json
    allowed, streak = may_request_termination(seat, now)
    return {"seat_id": seat.pk, "status": seat.status, "status_display": seat.get_status_display(),
            "absences": [absence_json(a) for a in seat.absences.all()],
            "unexcused_streak": [d.isoformat() for d in streak], "absence_threshold_days": threshold(seat),
            "may_request_termination": allowed, "end_reason": seat.end_reason,
            "ended_at": gaza_iso(seat.ended_at),
            "termination_requests": [request_json(r) for r in seat.termination_requests.select_related("seat__placement")]}

