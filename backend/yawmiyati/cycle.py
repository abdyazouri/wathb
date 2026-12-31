"""The scheduled cycle: everything that must happen on time, whether or not anyone opens the app.

Run every 15 minutes by the scheduler (`python manage.py run_cycle`, fund/management/commands, a Render Cron Job); app/config also runs it, at
most once a minute, as a backup. Steps, each one isolated (a failure is logged and retried on the next run):
1. fund.weekly.lazy: the fund's deadlines, weekly check and settlement, reminders, emails, SMS, and at its end the
   reserved wage balance (reserve.cycle.tick: requests, deadlines, replacements, reserved-day auto-confirm, SHORT
   retries, dispute holds, week close and refunds);
2. placements.absence.mark_absences: a placement day whose hours ended with no attendance becomes absent, once
   (nothing while PLACEMENTS_ENABLED is off), before the next step so it never gets a completion;
3. assignments.supported_days.open_completions: a supported day's completion opens when the day ends;
4. assignments.supported_days.auto_confirm_all: the 24-hour auto-confirm of attendance and completion;
5. audit.client_errors.purge: the apps' unreadable-answer reports older than 30 days are deleted;
6. placements.days.generate: the day records of active placement seats, one day ahead (nothing while
   PLACEMENTS_ENABLED is off);
7. placements.periods.tick: period pays of placement seats close, fall late (the seat pauses) and remind (nothing
   while PLACEMENTS_ENABLED is off).

A scheduled run writes its heartbeat (audit.SchedulerHeartbeat "run_cycle") at its start and its end, whether or not it
did anything: the admin web panel's overview reads it, so a stopped scheduler shows within about half an hour.
"""
import logging

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)
LOCK = "yawmiyati-cycle"
HEARTBEAT = "run_cycle"


def run(now=None, scheduled=False):
    """scheduled: from manage.py run_cycle (the check recorded as SCHEDULE; the SMS sent here, not on a thread; the
    heartbeat written)."""
    from assignments import supported_days
    from audit import client_errors
    from fund import weekly
    from placements import absence as placement_absence
    from placements import days as placement_days
    from placements import periods as placement_periods
    now = now or timezone.now()
    if scheduled:
        _beat(started_at=now, finished_at=None)

    def fund_lazy(when):
        weekly.lazy(when, scheduled=scheduled)

    failed = 0
    for step in (fund_lazy, placement_absence.mark_absences, supported_days.open_completions, supported_days.auto_confirm_all,
                 client_errors.purge, placement_days.generate, placement_periods.tick):
        try:
            step(now)
        except Exception:
            failed += 1
            logger.exception("Cycle step %s failed; retried on the next run", getattr(step, "__name__", step))
    if scheduled:
        _beat(finished_at=timezone.now(), steps_failed=failed)


def _beat(**fields):
    """The scheduler's heartbeat; never breaks the run."""
    try:
        from audit.models import SchedulerHeartbeat
        if "started_at" in fields:
            SchedulerHeartbeat.objects.update_or_create(name=HEARTBEAT, defaults=fields)
        else:
            SchedulerHeartbeat.objects.filter(name=HEARTBEAT).update(**fields)
    except Exception:
        logger.exception("The scheduler's heartbeat could not be written")


def heartbeat():
    """The scheduler's last heartbeat (audit.SchedulerHeartbeat), or None before its first run."""
    from audit.models import SchedulerHeartbeat
    return SchedulerHeartbeat.objects.filter(name=HEARTBEAT).first()


def run_throttled():
    """From app/config: at most once a minute, never breaking the request."""
    try:
        if not cache.add(LOCK, 1, 60):
            return
        run()
    except Exception:
        logger.exception("The cycle failed from app/config; retried on the next run")
