"""The support side of reserved weeks: what a week set aside and what its payouts took (support_share)."""
from django.db.models import Sum

from reserve.models import PayoutStatus, ReserveWeek, WagePayout, WeekStatus

TAKING = (PayoutStatus.QUEUED, PayoutStatus.HELD, PayoutStatus.SENT)


def used(week):
    """The support its payouts took (queued, held or sent)."""
    return WagePayout.objects.filter(week=week, status__in=TAKING).aggregate(s=Sum("support_share"))["s"] or 0


def sent(programme):
    """Support already paid out to workers for the programme (money that left)."""
    return WagePayout.objects.filter(week__programme=programme, status=PayoutStatus.SENT).aggregate(
        s=Sum("support_share"))["s"] or 0


def wathb_committed(programme, exclude=None):
    """«وَثْب يدفع عنكم»: what reserved weeks still need from the programme's money: the unused part of a running
    week's support, and the queued or held support of any week (not yet sent)."""
    total = 0
    for week in ReserveWeek.objects.filter(programme=programme, status__in=[WeekStatus.RUNNING, WeekStatus.CLOSED]):
        if exclude is not None and week.pk == exclude.pk:
            continue
        pending = WagePayout.objects.filter(week=week, status__in=(PayoutStatus.QUEUED, PayoutStatus.HELD)).aggregate(
            s=Sum("support_share"))["s"] or 0
        if week.status == WeekStatus.RUNNING:
            total += max(0, week.support_reserved - used(week)) + pending
        else:
            total += pending
    return total


def taken_between(programme, start, end):
    """The support payouts took for work days start–end (queued, held or sent): what the fund owes for them."""
    return WagePayout.objects.filter(week__programme=programme, work_date__gte=start, work_date__lte=end,
                                     status__in=TAKING).aggregate(s=Sum("support_share"))["s"] or 0


def sent_between(programme, start=None, end=None):
    rows = WagePayout.objects.filter(week__programme=programme, status=PayoutStatus.SENT)
    if start is not None:
        rows = rows.filter(work_date__gte=start, work_date__lte=end)
    return rows.aggregate(s=Sum("support_share"))["s"] or 0


def held_for_disputes(programme):
    return WagePayout.objects.filter(week__programme=programme, status=PayoutStatus.HELD).aggregate(
        s=Sum("support_share"))["s"] or 0
