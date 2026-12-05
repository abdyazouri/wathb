import logging

from django.conf import settings
from django.db.models.signals import post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)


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
