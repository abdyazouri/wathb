"""The reserved wage balance's part of the lazy cycle (fund.weekly.lazy, every 15 minutes through the cron). While
RESERVED_WAGES_ENABLED is off no new week is requested, but weeks already requested or running go on to their close
(deadlines, payouts, disputes, refunds). Each step is safe to run twice."""
import logging

from django.utils import timezone

from reserve import weeks

logger = logging.getLogger(__name__)


def tick(now=None):
    from reserve.models import ReserveSeat, ReserveWeek, SeatStatus, WeekStatus
    on = weeks.enabled()
    if not on and not ReserveWeek.objects.exclude(status__in=[WeekStatus.CLOSED, WeekStatus.NOT_RUNNING]).exists() \
            and not ReserveSeat.objects.filter(status=SeatStatus.CLOSED, committed__gt=0).exists():
        return
    now = now or timezone.now()
    for step in _steps() if on else _steps()[1:]:
        try:
            step(now)
        except Exception:
            logger.exception("Reserved wages: %s failed; retried on the next run", step.__name__)


def _steps():
    from reserve import payouts
    from reserve import closing, disputes
    return [weeks.open_weeks, weeks.process_deadlines, payouts.auto_confirm, payouts.retry_short,
            disputes.sync_holds, closing.close_weeks, closing.release_settled]
