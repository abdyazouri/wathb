"""Wage payouts on supported days under the reserved balance.

When a work day's completion is confirmed (by the business, by the worker on the business's submission, or
automatically RESERVE_CONFIRM_HOURS after the work day ends), the wage is created as today, and in the same
transaction its WagePayout: the business share is held from the business's reserved balance (its seat's committed
part first) and the support share is taken from the week's support (the fund's reserve or the «وَثْب يدفع عنكم»
balance). The payout is then QUEUED for the admin (due within RESERVE_MANUAL_PAYOUT_HOURS in manual mode), HELD if a
dispute is open on that assignment, or SHORT if either side cannot cover it (the admins are told; retried each cycle).
One payout per wage, created under the account and programme locks: never twice, never below zero.
"""
import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger, support, weeks
from reserve.models import (
    EntryKind, PayoutStatus, ReserveSeat, ReserveWeek, SeatStatus, WagePayout, WeekStatus,
)


def week_for(job):
    """The running or closed reserved week the job's supported day belongs to, or None."""
    if job.programme_id is None:
        return None
    return ReserveWeek.objects.filter(programme_id=job.programme_id, first_day__lte=job.work_date,
                                      last_day__gte=job.work_date,
                                      status__in=[WeekStatus.RUNNING, WeekStatus.CLOSED]).first()


def day_end(job):
    end = job.end_time or datetime.time(23, 59)
    return datetime.datetime.combine(job.work_date, end, tzinfo=weeks.GAZA)


def confirm_cutoff(job, submitted_at):
    """Reserved days: the completion auto-confirms RESERVE_CONFIRM_HOURS after the work day ends (or after a later
    submission)."""
    return max(day_end(job), submitted_at) + datetime.timedelta(hours=settings.RESERVE_CONFIRM_HOURS)


def _open_dispute(assignment):
    from disputes.models import Dispute, DisputeStatus
    return Dispute.objects.filter(assignment=assignment, status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW]) \
        .exists()


def create_for(obligation, actor=None):
    """The payout of a newly created wage on a reserved day (idempotent: the existing one). None otherwise."""
    from programmes.models import Programme
    from programmes.services import audit
    from accounts import wage_wallet
    assignment = obligation.assignment
    job = assignment.job
    week = week_for(job)
    if week is None:
        return None
    with transaction.atomic():
        account = ledger.account_for(week.programme, job.business)
        Programme.objects.select_for_update().get(pk=week.programme_id)
        week = ReserveWeek.objects.select_for_update().get(pk=week.pk)
        existing = WagePayout.objects.filter(obligation=obligation).first()
        if existing is not None:
            return existing
        seat = ReserveSeat.objects.select_for_update().filter(
            week=week, business=job.business, status__in=[SeatStatus.FUNDED, SeatStatus.CLOSED]).first()
        if seat is None:
            return None  # not a seat holder: the current rules apply
        wage = obligation.amount
        support_share = min(week.programme.support_rate, wage)
        payee, provider = wage_wallet.frozen(assignment)
        payout = WagePayout.objects.create(
            obligation=obligation, week=week, seat=seat, work_date=job.work_date, wage=wage,
            business_share=wage - support_share, support_share=support_share, payee_wallet=payee,
            payee_provider=provider, status=PayoutStatus.SHORT,
            due_at=timezone.now() + datetime.timedelta(hours=settings.RESERVE_MANUAL_PAYOUT_HOURS))
        audit(actor, "reserve_payout_created", "WagePayout", payout.pk, obligation_id=str(obligation.pk), wage=wage,
              business_share=payout.business_share, support_share=support_share, week_id=week.pk)
        _take(payout, account, seat, week, actor)
    return payout


def _take(payout, account, seat, week, actor):
    """Holds both shares, or leaves the payout SHORT (and tells the admins once)."""
    from programmes.services import audit
    short = ""
    if support.used(week) + payout.support_share > week.support_reserved:
        short = "support"
    elif seat.committed + account.free < payout.business_share:
        short = "business"
    if short:
        if payout.short_reason != short:
            payout.short_reason = short
            payout.save(update_fields=["short_reason"])
            _tell_admins(payout, short)
        return False
    if payout.business_share:
        from_committed = min(seat.committed, payout.business_share)
        if from_committed:
            ledger.move(account, EntryKind.HOLD, from_committed, actor, note=f"payout {payout.pk}", seat=seat,
                        payout=payout)
        if payout.business_share - from_committed:
            ledger.move(account, EntryKind.HOLD, payout.business_share - from_committed, actor,
                        note=f"payout {payout.pk}", source="free", seat=seat, payout=payout)
        seat.committed -= from_committed
        seat.used += payout.business_share
        seat.save(update_fields=["committed", "used"])
    payout.status = PayoutStatus.HELD if _open_dispute(payout.obligation.assignment) else PayoutStatus.QUEUED
    payout.short_reason = ""
    payout.save(update_fields=["status", "short_reason"])
    audit(actor, "reserve_payout_held_money", "WagePayout", payout.pk, status=payout.status)
    return True


def retry_short(now=None, actor=None):
    """SHORT payouts are tried again each cycle (a top-up, or support freed)."""
    for pk in list(WagePayout.objects.filter(status=PayoutStatus.SHORT).values_list("pk", flat=True)):
        with transaction.atomic():
            payout = WagePayout.objects.select_related("week__programme", "seat").get(pk=pk)
            account = ledger.account_for(payout.week.programme, payout.seat.business)
            from programmes.models import Programme
            Programme.objects.select_for_update().get(pk=payout.week.programme_id)
            payout = WagePayout.objects.select_for_update().get(pk=pk)
            if payout.status != PayoutStatus.SHORT:
                continue
            _take(payout, account, ReserveSeat.objects.select_for_update().get(pk=payout.seat_id),
                  ReserveWeek.objects.get(pk=payout.week_id), actor)


def auto_confirm(now=None):
    """The cron's part: completions submitted on reserved days whose confirmation window has passed."""
    from assignments.models import Assignment, CompletionRecord, CompletionStatus
    from assignments.views import _auto_confirm_pending
    now = now or timezone.now()
    ids = CompletionRecord.objects.filter(status=CompletionStatus.SUBMITTED,
                                          assignment__job__programme__isnull=False).values_list("assignment_id",
                                                                                               flat=True)
    for assignment in Assignment.objects.filter(pk__in=list(ids)).select_related("job__business", "worker"):
        if week_for(assignment.job) is not None:
            _auto_confirm_pending(assignment, now=now)


def _tell_admins(payout, short):
    from accounts.models import Role, User
    from programmes.views import Fmt
    from notifications.models import Notification
    from yawmiyati.money import format_money
    side = "رصيد المنشأة المحجوز" if short == "business" else "دعم البرنامج لهذا الأسبوع"
    for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
        Notification.objects.create(
            recipient=admin, notification_type="RESERVE_SHORT", title="أجر لا يكفيه الرصيد",
            body=(f"أجر {format_money(payout.wage)} ليوم {Fmt('ar').date(payout.work_date)} في «{payout.week.programme.name}» لا "
                  f"يكفيه {side}. يُعاد المحاولة تلقائيًا عند وصول مال."),
            related_model="WagePayout", related_id=str(payout.pk))
