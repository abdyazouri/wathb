"""What a block hides. It works both ways and never touches work already agreed (accepted tasks, wages,
payment declarations, disputes and wage reminders stay as they are)."""
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from moderation.models import Block


def blocked_user_ids(user):
    """Users on the other side of a block with `user`, whoever made it."""
    pairs = Block.objects.filter(Q(blocker=user) | Q(blocked=user)).values_list("blocker_id", "blocked_id")
    return {blocked if blocker == user.pk else blocker for blocker, blocked in pairs}


def is_blocked(a, b):
    return Block.objects.filter(Q(blocker=a, blocked=b) | Q(blocker=b, blocked=a)).exists()


def exclude_blocked_jobs(qs, worker):
    """Work opportunities a worker sees (list, map, detail, apply)."""
    ids = blocked_user_ids(worker)
    return qs.exclude(business__user_id__in=ids) if ids else qs


def exclude_blocked_applicants(qs, business_user):
    """Applications a business sees."""
    ids = blocked_user_ids(business_user)
    return qs.exclude(worker_id__in=ids) if ids else qs


def exclude_blocked_job_notifications(qs, worker):
    """A worker's notifications about a blocked business's opportunities, unless he has agreed work on them."""
    from assignments.models import AssignmentStatus
    from jobs.models import JobListing
    ids = blocked_user_ids(worker)
    if not ids:
        return qs
    hidden = (JobListing.objects.filter(business__user_id__in=ids)
              .exclude(assignments__worker=worker, assignments__status__in=[
                  AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED])
              .values_list("id", flat=True))
    return qs.exclude(related_model="JobListing", related_id__in=[str(i) for i in hidden])


def close_open_applications(block):
    """The worker's applications to the business that are still open end: withdrawn and the pending offer
    declined when the worker blocked; rejected and the pending offer cancelled when the business did.
    Accepted tasks are not touched. No notification is sent about it."""
    from accounts.models import Role
    from jobs.models import ApplicationStatus, JobApplication
    from jobs.views import _close_open_offer

    by_worker = block.blocker.role == Role.WORKER
    worker, business_user = (block.blocker, block.blocked) if by_worker else (block.blocked, block.blocker)
    open_apps = JobApplication.objects.filter(worker=worker, job__business__user=business_user,
                                              status__in=[ApplicationStatus.PENDING, ApplicationStatus.OFFERED])
    with transaction.atomic():
        for app in open_apps.select_related("job"):
            if by_worker:
                app.status = ApplicationStatus.WITHDRAWN
                app.save(update_fields=["status"])
                _close_open_offer(app, "DECLINED")
            else:
                app.status = ApplicationStatus.REJECTED
                app.reviewed_at = timezone.now()
                app.save(update_fields=["status", "reviewed_at"])
                _close_open_offer(app, "CANCELLED", "سحب صاحب العمل العرض.")
