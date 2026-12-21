"""The scheduled cycle: everything that must happen on time, whether or not anyone opens the app.

Run every 15 minutes by the scheduler (`python manage.py run_cycle`, fund/management/commands, a Render Cron Job); app/config also runs it, at
most once a minute, as a backup. Steps, each one isolated (a failure is logged and retried on the next run):
1. fund.weekly.lazy: the fund's deadlines, weekly check and settlement, reminders, emails, SMS, and at its end the
   reserved wage balance (reserve.cycle.tick: requests, deadlines, replacements, reserved-day auto-confirm, SHORT
   retries, dispute holds, week close and refunds);
2. assignments.supported_days.open_completions: a supported day's completion opens when the day ends;
3. assignments.supported_days.auto_confirm_all: the 24-hour auto-confirm of attendance and completion;
4. audit.client_errors.purge: the apps' unreadable-answer reports older than 30 days are deleted.

Every run writes its heartbeat (audit.SchedulerHeartbeat) at its start and its end, whether or not it did anything, on
the row of its trigger: "run_cycle" (manage.py run_cycle, scheduled) or "app_config" (on demand, from app/config, which
the Render scheduler opens every 15 minutes today). The admin web panel's overview reads the newest of them, so a cycle
that stopped running of any kind shows within about half an hour, and the rows still tell scheduled runs from on-demand
ones.
"""
import logging

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)
LOCK = "yawmiyati-cycle"
SCHEDULED, ON_DEMAND = "run_cycle", "app_config"  # the heartbeat rows, one per trigger


def run(now=None, scheduled=False):
    """scheduled: from manage.py run_cycle (the check recorded as SCHEDULE; the SMS sent here, not on a thread). Every
    run writes the heartbeat of its trigger."""
    from assignments import supported_days
    from audit import client_errors
    from fund import weekly
    now = now or timezone.now()
    trigger = SCHEDULED if scheduled else ON_DEMAND
    _beat(trigger, started_at=now, finished_at=None)

    def fund_lazy(when):
        weekly.lazy(when, scheduled=scheduled)

    failed = 0
    for step in (fund_lazy, supported_days.open_completions, supported_days.auto_confirm_all, client_errors.purge):
        try:
            step(now)
        except Exception:
            failed += 1
            logger.exception("Cycle step %s failed; retried on the next run", getattr(step, "__name__", step))
    _beat(trigger, finished_at=timezone.now(), steps_failed=failed)


def _beat(trigger, **fields):
    """The cycle's heartbeat on its trigger's row; never breaks the run."""
    try:
        from audit.models import SchedulerHeartbeat
        if "started_at" in fields:
            SchedulerHeartbeat.objects.update_or_create(name=trigger, defaults=fields)
        else:
            SchedulerHeartbeat.objects.filter(name=trigger).update(**fields)
    except Exception:
        logger.exception("The cycle's heartbeat could not be written")


def heartbeats():
    """{trigger: its last heartbeat} for the triggers that have run (audit.SchedulerHeartbeat)."""
    from audit.models import SchedulerHeartbeat
    return {b.name: b for b in SchedulerHeartbeat.objects.filter(name__in=(SCHEDULED, ON_DEMAND))}


def latest_heartbeat():
    """The most recently started run of any trigger, or None before the first one."""
    return max(heartbeats().values(), key=lambda b: b.started_at, default=None)


def run_throttled():
    """From app/config: at most once a minute, never breaking the request."""
    try:
        if not cache.add(LOCK, 1, 60):
            return
        run()
    except Exception:
        logger.exception("The cycle failed from app/config; retried on the next run")
