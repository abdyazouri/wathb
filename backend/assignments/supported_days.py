"""Supported days never stay open because the worker did not press «أتممت يوم عملي».

At the end of each supported work day (the opportunity's end time, Gaza time), the server opens the completion
itself, as if the worker had pressed, and tells the business. The usual rule then confirms it 24 hours later unless
the business answers «لم يتم العمل» (on a day under the reserved balance: RESERVE_CONFIRM_HOURS after the day ends).
Regular (unsupported) opportunities keep today's behaviour. Run from the scheduled cycle (yawmiyati.cycle).
"""
import datetime
import logging

from django.db import transaction
from django.utils import timezone

from assignments.models import Assignment, AssignmentStatus, CompletionRecord

logger = logging.getLogger(__name__)

def _gaza():
    from zoneinfo import ZoneInfo
    return ZoneInfo("Asia/Gaza")


def day_end(job):
    return datetime.datetime.combine(job.work_date, job.end_time or datetime.time(23, 59), tzinfo=_gaza())


def due(now=None):
    """Accepted assignments on supported opportunities whose work day has ended, with no completion yet."""
    now = now or timezone.now()
    today = timezone.localtime(now, _gaza()).date()
    rows = Assignment.objects.filter(
        job__programme__isnull=False, job__work_date__lte=today,
        status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE], completion_record__isnull=True,
    ).exclude(fund_absence__isnull=False).exclude(placement_absence__isnull=False).select_related("job__business__user", "worker")
    # a generated placement day with no attendance is absent (placements.absence), never opened for completion
    from placements.absence import is_unattended_placement_day
    return [a for a in rows if day_end(a.job) <= now and not is_unattended_placement_day(a)]


def open_completions(now=None):
    """Opens each due completion in its own transaction; returns how many were opened."""
    opened = 0
    for assignment in due(now):
        try:
            if _open(assignment.pk):
                opened += 1
        except Exception:
            logger.exception("Opening the completion of assignment %s failed; retried on the next run", assignment.pk)
    return opened


def _open(pk):
    from assignments.views import _audit, _notify
    from yawmiyati.money import format_money
    with transaction.atomic():
        assignment = Assignment.objects.select_for_update().select_related("job__business__user", "worker").get(pk=pk)
        if assignment.status not in (AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE) or \
                CompletionRecord.objects.filter(assignment=assignment).exists():
            return False
        CompletionRecord.objects.create(assignment=assignment, submitted_by=assignment.worker,
                                        notes="فُتح تلقائيًا عند نهاية يوم العمل المدعوم.")
        assignment.status = AssignmentStatus.ACTIVE
        assignment.save(update_fields=["status"])
        _audit(None, "completion_auto_opened", "Assignment", assignment.pk,
               {"work_date": str(assignment.job.work_date)})
        amount = format_money(assignment.terms_snapshot.get("wage_amount", assignment.job.wage_amount))
        _notify(assignment.job.business.user, "COMPLETION_SUBMITTED",
                f"انتهى يوم العمل: {assignment.job.title}",
                f"انتهى يوم العمل المدعوم، فسجّلنا إتمامه عن العامل، وأجره {amount}. اختر «تأكيد ودفع الأجر» "
                "أو «لم يتم العمل». إن لم تردّ يتأكد الإتمام تلقائيًا.",
                "Assignment", str(assignment.pk))
    return True


def auto_confirm_all(now=None):
    """The 24-hour auto-confirm for every attendance and completion waiting for it (all opportunities), from the
    scheduled cycle, not only when a screen loads. Reserved days use their own window inside _auto_confirm_pending."""
    from assignments.models import AttendanceRecord, AttendanceStatus, CompletionStatus
    from assignments.views import _auto_confirm_pending
    now = now or timezone.now()
    cutoff = now - datetime.timedelta(hours=24)
    pks = set(AttendanceRecord.objects.filter(status=AttendanceStatus.SUBMITTED, submitted_at__lte=cutoff)
              .values_list("assignment_id", flat=True))
    pks |= set(CompletionRecord.objects.filter(status=CompletionStatus.SUBMITTED, submitted_at__lte=cutoff)
               .values_list("assignment_id", flat=True))
    for assignment in Assignment.objects.filter(pk__in=pks).select_related("job__business", "worker"):
        _auto_confirm_pending(assignment, now=now)
