"""The message every new worker finds in the bell: what Wathb is doing now, and what comes next.

The admin writes it in the web panel («الناس», «رسالة الترحيب») and can turn it off; the apps need no update. It is an
ordinary in-app notification (ADMIN_ANNOUNCEMENT) created with the account, whether the worker registered in the app or
an admin created him. Workers who already have an account are reached with «إرسال إشعار» (notifications.announcements).
It never breaks a registration: a failure is logged, and the account stays.
"""
import logging

from django.db import transaction

from notifications.models import Notification, NotificationType, WelcomeMessage

logger = logging.getLogger(__name__)
TITLE_MAX, BODY_MAX = 80, 500


def current():
    """The one row (created with the default text the first time)."""
    return WelcomeMessage.objects.get_or_create(pk=1)[0]


def send(worker):
    """Returns the notification, or None (turned off, or it could not be created)."""
    try:
        with transaction.atomic():  # its own savepoint: the registration around it is not undone
            message = current()
            if not message.enabled:
                return None
            return Notification.objects.create(
                recipient=worker, notification_type=NotificationType.ADMIN_ANNOUNCEMENT,
                title=message.title, body=message.body)
    except Exception:
        logger.exception("Welcome message not created for worker %s", worker.pk)
        return None


@transaction.atomic
def change(admin, enabled, title, body, ip=None):
    """Saves what changed; returns the changes ({field: [old, new]}, empty when nothing did). Audited."""
    from audit.models import AuditEvent
    current()
    message = WelcomeMessage.objects.select_for_update().get(pk=1)
    changes = {field: [getattr(message, field), value]
               for field, value in (("enabled", enabled), ("title", title), ("body", body))
               if getattr(message, field) != value}
    if changes:
        message.enabled, message.title, message.body, message.updated_by = enabled, title, body, admin
        message.save()
        AuditEvent.objects.create(actor=admin, action="welcome_message_changed", model_name="WelcomeMessage",
                                  object_id="1", details={"changes": changes}, ip_address=ip)
    return changes
