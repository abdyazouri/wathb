"""Automatic actions that run lazily while a list or screen loads (24-hour auto-confirm of
attendance and completion, automatic acknowledgement of provider-confirmed transfers)."""
import logging

from django.db import transaction

logger = logging.getLogger(__name__)


def run_item(label, item_id, action):
    """Run one item's automatic action in its own transaction (a savepoint inside an outer one).

    If it fails, that item alone is rolled back and logged, the request goes on serving its
    list, and the item is retried on the next request. Returns whether it succeeded.
    """
    try:
        with transaction.atomic():
            action()
        return True
    except Exception as exc:
        logger.exception("Automatic %s failed for %s; it will be retried on the next request", label, item_id)
        from wages.not_created import tell_admins
        tell_admins(exc)  # after the rollback: kept
        return False
