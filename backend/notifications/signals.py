from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from notifications.models import Notification


@receiver(post_save, sender=Notification)
def push_new_notification(sender, instance, created, **kwargs):
    """Every new in-app notification is pushed to the recipient's devices once it is committed."""
    if created:
        from notifications.push import push_notification
        transaction.on_commit(lambda: push_notification(instance), robust=True)
