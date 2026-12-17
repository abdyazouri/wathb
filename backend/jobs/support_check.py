"""Supported or not, said before publishing and shown on the opportunity (reserve.linking.why_not).

A member business's opportunity on a reserved day that will not be supported is refused once (409
"unsupported_opportunity") with the reason in one Arabic sentence: the form stays open to fix it. Pressing the same
button again with the same date, wage and workers within CONFIRM_MINUTES publishes that one opportunity unsupported
on purpose (the apps need no new screen; the next one, even with the same values, is warned again); newer apps may
send "publish_unsupported": true. Each warning and each confirmation is
audited, and the audit log is where the warning is remembered."""
import datetime

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from yawmiyati.money import to_arabic_indic

CONFIRM_MINUTES = 30
WARNED = "job_unsupported_warned"
CONFIRMED = "job_unsupported_confirmed"


def _key(business, day, wage, workers):
    return {"business": business.pk, "work_date": str(day), "wage": int(wage), "workers": int(workers)}


def guard(request, business, day, wage, workers, exclude_pk=None, job=None):
    """None to go on; otherwise the 409 to return. A warning confirms one opportunity only: the confirmation names the
    warning it used and the opportunity it published (bind() for one not created yet), and the next unsupported
    opportunity, even with the same values, is warned again."""
    from audit.models import AuditEvent
    from reserve.linking import why_not
    if day is None or wage is None or workers is None:
        return None
    found = why_not(business, day, int(wage), int(workers), exclude_pk=exclude_pk)
    if found is None or found[0] != "no":
        return None
    key = _key(business, day, wage, workers)
    if job is not None and AuditEvent.objects.filter(
            action=CONFIRMED, model_name="BusinessProfile", object_id=str(business.pk), details__job=str(job.pk),
            details__work_date=key["work_date"], details__wage=key["wage"], details__workers=key["workers"]).exists():
        return None  # this opportunity was confirmed with these terms (created, then submitted and published)
    with transaction.atomic():
        warning = _unused_warning(business, key)
        if warning is not None or str(request.data.get("publish_unsupported", "")).lower() in ("1", "true"):
            details = {**key, "reason": found[1], "warning": str(warning.pk) if warning else None}
            if job is None:  # written by bind() once the opportunity is saved, in the caller's transaction
                request._unsupported_confirmation = (business, details)
            else:
                _confirm(request, business, details, job)
            return None
        AuditEvent.objects.create(actor=request.user, action=WARNED, model_name="BusinessProfile",
                                  object_id=str(business.pk), details={**key, "reason": found[1]})
    return Response({
        "error": "unsupported_opportunity", "reason": found[1],
        "detail": (f"لن تكون هذه الفرصة مدعومة لأن {found[1]}، فيدفع أجرها صاحب العمل كاملًا: صحّح ذلك، أو اضغط زر "
                   f"النشر مرة أخرى خلال {to_arabic_indic(CONFIRM_MINUTES)} دقيقة لنشرها غير مدعومة."),
    }, status=status.HTTP_409_CONFLICT)


def _unused_warning(business, key):
    """The latest warning for these terms within CONFIRM_MINUTES that no confirmation used yet. Locked until the
    caller's transaction ends (the opportunity saved and the confirmation written), so two presses at once cannot both
    use it."""
    from audit.models import AuditEvent
    since = timezone.now() - datetime.timedelta(minutes=CONFIRM_MINUTES)
    used = {str(v) for v in AuditEvent.objects.filter(action=CONFIRMED, model_name="BusinessProfile",
                                                       object_id=str(business.pk), timestamp__gte=since)
            .values_list("details__warning", flat=True) if v}
    for warning in AuditEvent.objects.select_for_update().filter(
            action=WARNED, model_name="BusinessProfile", object_id=str(business.pk), timestamp__gte=since,
            details__work_date=key["work_date"], details__wage=key["wage"], details__workers=key["workers"]) \
            .order_by("-timestamp"):
        if str(warning.pk) not in used:
            return warning
    return None


def bind(request, job):
    """After a new opportunity is saved: the confirmation guard() allowed it with names it."""
    pending = getattr(request, "_unsupported_confirmation", None)
    if pending is not None:
        request._unsupported_confirmation = None
        _confirm(request, pending[0], pending[1], job)


def _confirm(request, business, details, job):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=request.user, action=CONFIRMED, model_name="BusinessProfile",
                              object_id=str(business.pk), details={**details, "job": str(job.pk)})


def guard_job(request, job, **changes):
    values = {"day": job.work_date, "wage": job.wage_amount, "workers": job.num_workers_needed}
    values.update({k: v for k, v in changes.items() if v is not None})
    return guard(request, job.business, values["day"], values["wage"], values["workers"], exclude_pk=job.pk, job=job)


def label(job):
    """{"supported": bool, "text"} for the business and the admins, or None for an opportunity no programme concerns."""
    from programmes.models import ProgrammeBusiness
    from programmes.services import supported_note
    from reserve.linking import why_not
    if job.programme_id:
        return {"supported": True, "text": supported_note(job) or f"مدعومة من «{job.programme.name}»."}
    found = why_not(job.business, job.work_date, job.wage_amount, job.num_workers_needed, exclude_pk=job.pk)
    if found is not None:
        if found[0] == "later":
            return {"supported": False, "text": f"غير مدعومة بعد: {found[1]}."}
        return {"supported": False, "text": f"غير مدعومة: {found[1]}، فيدفع أجرها صاحب العمل كاملًا."}
    if any(m.covers(job.work_date) for m in ProgrammeBusiness.objects.filter(business=job.business)):
        return {"supported": False, "text": "غير مدعومة: يدفع أجرها صاحب العمل كاملًا."}
    return None
