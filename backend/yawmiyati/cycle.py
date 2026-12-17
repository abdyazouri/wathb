"""The scheduled cycle: everything that must happen on time, whether or not anyone opens the app.

Run every 15 minutes by the scheduler (`python manage.py run_cycle`, fund/management/commands, a Render Cron Job); app/config also runs it, at
most once a minute, as a backup. Steps, each one isolated (a failure is logged and retried on the next run):
1. fund.weekly.lazy: the fund's deadlines, weekly check and settlement, reminders, emails, SMS, and at its end the
   reserved wage balance (reserve.cycle.tick: requests, deadlines, replacements, reserved-day auto-confirm, SHORT
   retries, dispute holds, week close and refunds);
2. assignments.supported_days.open_completions: a supported day's completion opens when the day ends;
3. assignments.supported_days.auto_confirm_all: the 24-hour auto-confirm of attendance and completion;
4. audit.client_errors.purge: the apps' unreadable-answer reports older than 30 days are deleted.
"""
import logging

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)
LOCK = "yawmiyati-cycle"


def run(now=None, scheduled=False):
    """scheduled: from manage.py run_cycle (the check recorded as SCHEDULE; the SMS sent here, not on a thread)."""
    from assignments import supported_days
    from fund import weekly
    now = now or timezone.now()
    weekly.lazy(now, scheduled=scheduled)
    from audit import client_errors
    for step in (supported_days.open_completions, supported_days.auto_confirm_all, client_errors.purge):
        try:
            step(now)
        except Exception:
            logger.exception("Cycle step %s failed; retried on the next run", step.__name__)


def run_throttled():
    """From app/config: at most once a minute, never breaking the request."""
    try:
        if not cache.add(LOCK, 1, 60):
            return
        run()
    except Exception:
        logger.exception("The cycle failed from app/config; retried on the next run")
