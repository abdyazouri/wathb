"""«فرصة عمل جديدة»: workers hear about an opportunity when it is published, by its business or by an admin.

Who: an active, verified worker (the others cannot apply yet) on the opportunity's side (test or real), with no block
between him and the business and, in a programme for a list only, on that list. At most one every EVERY hours, counting
the fund's weekly «فرص عمل مدعومة»: ten opportunities published in a row ring once, and tapping opens the list, where all
of them are. The type is the one the apps already open the list for (SUPPORTED_OPPORTUNITIES), so no update is needed.
"""
import datetime
import logging

from django.db import transaction
from django.utils import timezone

from yawmiyati.money import ar_date

logger = logging.getLogger(__name__)
EVERY = datetime.timedelta(hours=6)


def recipients(job, now=None):
    from accounts.models import Role, User
    from moderation.blocking import blocked_user_ids
    from notifications.models import Notification, NotificationType
    from programmes.models import Eligibility, EligibleWorker
    now = now or timezone.now()
    told = Notification.objects.filter(notification_type=NotificationType.SUPPORTED_OPPORTUNITIES,
                                       created_at__gt=now - EVERY)
    workers = (User.objects.filter(role=Role.WORKER, is_verified=True, is_active=True, deleted_at__isnull=True,
                                   worker_profile__is_test=job.business.is_test)
               .exclude(pk__in=told.values("recipient_id")).exclude(pk__in=blocked_user_ids(job.business.user)))
    if job.programme_id and job.programme.eligibility == Eligibility.LIST:
        workers = workers.filter(pk__in=EligibleWorker.objects.filter(
            programme_id=job.programme_id, via_task=False, worker__isnull=False).values("worker_id"))
    return workers.order_by("pk")


def announce(job):
    """Called once the opportunity is published. Returns how many workers were told; never undoes the publishing."""
    from notifications.models import Notification, NotificationType
    try:
        with transaction.atomic():
            workers = list(recipients(job))
            for worker in workers:  # one by one, so each is pushed (notifications.signals)
                Notification.objects.create(
                    recipient=worker, notification_type=NotificationType.SUPPORTED_OPPORTUNITIES,
                    title="فرصة عمل جديدة",
                    body=f"نُشرت فرصة عمل في {job.location_city} يوم {ar_date(job.work_date)}. "
                         "افتح «الرئيسية» لترى الفرص المتاحة وتتقدّم.",
                    related_model="JobListing", related_id=str(job.pk))
        return len(workers)
    except Exception:
        logger.exception("Workers not told about opportunity %s", job.pk)
        return 0
