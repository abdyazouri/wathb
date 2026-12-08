import logging

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


@receiver(post_save, sender="assignments.Assignment")
def pseudonym_on_first_task(sender, instance, **kwargs):
    """OPEN programmes: a worker gets their pseudonym at their first accepted task. Never breaks acceptance."""
    from assignments.models import AssignmentStatus
    if instance.status not in (AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED):
        return
    from programmes.models import Eligibility, Programme
    programme = Programme.objects.filter(jobs__pk=instance.job_id, eligibility=Eligibility.OPEN).first()
    if programme is None:
        return
    from django.db import transaction
    from programmes.services import ensure_pseudonym
    try:
        with transaction.atomic():
            ensure_pseudonym(programme, instance.worker)
    except Exception:
        logger.exception("Programme pseudonym failed for a task")


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def link_eligible_worker(sender, instance, created, **kwargs):
    """A new worker whose number is on a programme list is linked to it. Never breaks registration."""
    if not created:
        return
    from programmes.services import match_new_worker
    try:
        match_new_worker(instance)
    except Exception:
        logger.exception("Programme list matching failed for a new user")
