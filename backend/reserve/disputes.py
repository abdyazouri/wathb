"""A dispute holds only its own day: the payout of that assignment becomes HELD (not sendable; its money stays held,
both shares) for as long as the dispute is open, with no time limit. The business's other days are paid as usual.
Once no dispute is open on it, the admin decides:
- pay: back to the queue (due within RESERVE_MANUAL_PAYOUT_HOURS from now);
- release: the day is not paid; the business share goes back to the free balance, the support share back to the
  week's support (a RELEASED payout takes none), and the wage is cancelled.
"""
import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger
from reserve.models import EntryKind, PayoutStatus, ReserveSeat, WagePayout
from reserve.payouts import _open_dispute

ERRORS = {
    "not_held": "هذه الدفعة ليست معلّقة.",
    "dispute_open": "على هذا اليوم اعتراض ما زال مفتوحًا: احسمه أولًا.",
    "decision": "القرار: pay أو release.",
    "note": "اكتب سبب القرار.",
}


class DecisionError(Exception):
    pass


def hold_for(assignment, actor=None):
    """A dispute was opened on the assignment: its queued payout (if any) becomes HELD."""
    from programmes.services import audit
    with transaction.atomic():
        for payout in WagePayout.objects.select_for_update().filter(obligation__assignment=assignment,
                                                                    status=PayoutStatus.QUEUED):
            payout.status = PayoutStatus.HELD
            payout.save(update_fields=["status"])
            audit(actor, "reserve_payout_held", "WagePayout", payout.pk, reason="open dispute")


def sync_holds(now=None, actor=None):
    """The cycle's backstop for disputes opened elsewhere (sending refuses them anyway)."""
    from disputes.models import Dispute, DisputeStatus
    open_on = Dispute.objects.filter(status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW]).values("assignment_id")
    for payout in WagePayout.objects.filter(status=PayoutStatus.QUEUED, obligation__assignment__in=open_on) \
            .select_related("obligation__assignment"):
        hold_for(payout.obligation.assignment, actor)


def decide(payout, decision, note, actor):
    from programmes.services import audit
    from wages.models import WageObligation, WageObligationStatus
    if decision not in ("pay", "release"):
        raise DecisionError("decision")
    note = (note or "").strip()[:300]
    if not note:
        raise DecisionError("note")
    with transaction.atomic():
        first = WagePayout.objects.select_related("week__programme", "seat").get(pk=payout.pk)
        account = ledger.account_for(first.week.programme, first.seat.business)
        payout = WagePayout.objects.select_for_update().select_related("obligation__assignment").get(pk=payout.pk)
        if payout.status != PayoutStatus.HELD:
            raise DecisionError("not_held")
        if _open_dispute(payout.obligation.assignment):
            raise DecisionError("dispute_open")
        payout.decision_note = note
        if decision == "pay":
            payout.status = PayoutStatus.QUEUED
            payout.due_at = timezone.now() + datetime.timedelta(hours=settings.RESERVE_MANUAL_PAYOUT_HOURS)
            payout.save(update_fields=["status", "due_at", "decision_note"])
        else:
            if payout.business_share:
                ledger.move(account, EntryKind.RELEASE, payout.business_share, actor, note=note, payout=payout)
                seat = ReserveSeat.objects.select_for_update().get(pk=payout.seat_id)
                seat.used -= payout.business_share
                seat.save(update_fields=["used"])
            payout.status = PayoutStatus.RELEASED
            payout.released_at = timezone.now()
            payout.save(update_fields=["status", "released_at", "decision_note"])
            WageObligation.objects.filter(pk=payout.obligation_id).update(status=WageObligationStatus.CANCELLED)
        audit(actor, f"reserve_payout_{decision}", "WagePayout", payout.pk, note=note,
              business_share=payout.business_share, support_share=payout.support_share)
        if decision == "release":
            transaction.on_commit(lambda: _tell_released(payout, note), robust=True)
    return payout


def _tell_released(payout, note):
    from notifications.models import Notification
    from programmes.views import Fmt
    from yawmiyati.money import format_money
    assignment = payout.obligation.assignment
    business = payout.seat.business
    Notification.objects.create(
        recipient=business.user, notification_type="RESERVE_TOPUP", title="عاد مبلغ إلى رصيدكم المحجوز",
        body=(f"بعد حسم الاعتراض على يوم {Fmt('ar').date(payout.work_date)} لم يُصرف الأجر، وعاد {format_money(payout.business_share)} "
              f"إلى رصيدكم المحجوز. {note}"),
        related_model="WagePayout", related_id=str(payout.pk))
    Notification.objects.create(
        recipient=assignment.worker, notification_type="DISPUTE_STATUS_CHANGED", title="حُسم الاعتراض",
        body=f"حُسم الاعتراض على يوم {Fmt('ar').date(payout.work_date)} ولن يُصرف أجره. {note}",
        related_model="Assignment", related_id=str(assignment.pk))
