"""Supported or not, said before publishing and shown on the opportunity (reserve.linking.why_not).

A member business's opportunity on a reserved day that will not be supported is refused once (409
"unsupported_opportunity") with the reason in one Arabic sentence: the form stays open to fix it. Pressing the same
button again with the same date, wage and workers within CONFIRM_MINUTES publishes it unsupported on purpose (the
apps need no new screen); newer apps may send "publish_unsupported": true. Each warning and each confirmation is
audited, and the audit log is where the warning is remembered."""
import datetime

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from yawmiyati.money import to_arabic_indic

CONFIRM_MINUTES = 30
WARNED = "job_unsupported_warned"


def _key(business, day, wage, workers):
    return {"business": business.pk, "work_date": str(day), "wage": int(wage), "workers": int(workers)}


def guard(request, business, day, wage, workers, exclude_pk=None, job=None):
    """None to go on; otherwise the 409 to return."""
    from audit.models import AuditEvent
    from reserve.linking import why_not
    if day is None or wage is None or workers is None:
        return None
    found = why_not(business, day, int(wage), int(workers), exclude_pk=exclude_pk)
    if found is None or found[0] != "no":
        return None
    key = _key(business, day, wage, workers)
    since = timezone.now() - datetime.timedelta(minutes=CONFIRM_MINUTES)
    warned = AuditEvent.objects.filter(action=WARNED, model_name="BusinessProfile", object_id=str(business.pk),
                                       timestamp__gte=since, details__work_date=key["work_date"],
                                       details__wage=key["wage"], details__workers=key["workers"]).exists()
    if warned or str(request.data.get("publish_unsupported", "")).lower() in ("1", "true"):
        AuditEvent.objects.create(actor=request.user, action="job_unsupported_confirmed", model_name="BusinessProfile",
                                  object_id=str(business.pk), details={**key, "reason": found[1],
                                                                       "job": str(job.pk) if job else None})
        return None
    AuditEvent.objects.create(actor=request.user, action=WARNED, model_name="BusinessProfile",
                              object_id=str(business.pk), details={**key, "reason": found[1]})
    return Response({
        "error": "unsupported_opportunity", "reason": found[1],
        "detail": (f"لن تكون هذه الفرصة مدعومة لأن {found[1]}، فيدفع أجرها صاحب العمل كاملًا: صحّح ذلك، أو اضغط زر "
                   f"النشر مرة أخرى خلال {to_arabic_indic(CONFIRM_MINUTES)} دقيقة لنشرها غير مدعومة."),
    }, status=status.HTTP_409_CONFLICT)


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
