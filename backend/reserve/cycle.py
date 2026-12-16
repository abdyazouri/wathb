"""The reserved wage balance's part of the lazy cycle (fund.weekly.lazy, every 15 minutes through the cron). Does
nothing while RESERVED_WAGES_ENABLED is off. Each step is safe to run twice."""
import logging

from django.utils import timezone

from reserve import weeks

logger = logging.getLogger(__name__)


def tick(now=None):
    if not weeks.enabled():
        return
    now = now or timezone.now()
    for step in _steps():
        try:
            step(now)
        except Exception:
            logger.exception("Reserved wages: %s failed; retried on the next run", step.__name__)


def _steps():
    from reserve import payouts
    from reserve import closing, disputes
    return [weeks.open_weeks, weeks.process_deadlines, payouts.auto_confirm, payouts.retry_short,
            disputes.sync_holds, closing.close_weeks]
