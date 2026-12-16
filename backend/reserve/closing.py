"""Closing a reserved week, and refunds.

- close_weeks(): RESERVE_WEEK_CLOSE_HOURS after the last work day, a running week closes. What each funded seat did not
  use goes back to the free balance (UNCOMMIT): a business that continues in the programme sees it netted in its
  next request; a business that leaves (its membership ends, the programme ends, or it was a week-only replacement)
  gets a refund of its whole free balance, due within RESERVE_REFUND_DAYS. Held days (disputes) stay held.
- request_refund(): a business asks for its free balance back (after a partial payment, or any leftover).
- A refund goes to the last wallet the business paid from, in one transfer; the fee is taken from it by default
  (RESERVE_REFUND_FEE_BEARER=business), or borne by Wathb's operating account. While due, its amount is not used to
  fund a seat (ledger.available). The admin records it sent (idempotent on the same reference) or cancels it with a
  reason (the business came back before it was sent).
"""
import datetime

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger
from reserve.models import (
    EntryKind, OperatingEntry, OperatingKind, RefundStatus, ReserveAccount, ReserveRefund, ReserveSeat, ReserveWeek,
    SeatStatus, WeekStatus,
)

ERRORS = {
    "nothing": "لا رصيد متاحًا للإعادة.",
    "not_due": "هذه الإعادة ليست مستحقة.",
    "already_sent": "أُعيدت هذه الإعادة برقم آخر.",
    "reference": "اكتب رقم التحويل.",
    "duplicate_reference": "رقم التحويل هذا مسجّل لإعادة أخرى.",
    "fee": "الرسوم بالأغورة، من صفر فأكثر وأقل من المبلغ.",
    "destination": "لا محفظة معروفة للإعادة: اكتب رقم المحفظة.",
    "changed": "تغيّر الرصيد المتاح منذ إنشاء الإعادة: ألغِها واطلب إعادة جديدة.",
    "note": "اكتب السبب.",
    "disabled": "الرصيد المحجوز غير مفعّل.",
}


class RefundError(Exception):
    pass


def continues(programme, business, after):
    """The business is a member of the programme on some day after `after` (and the programme goes on)."""
    from programmes.models import ProgrammeBusiness
    if programme.cancelled_on is not None or programme.end_date <= after:
        return False
    return any(m.last_day > after for m in ProgrammeBusiness.objects.filter(programme=programme, business=business))


def close_weeks(now=None, actor=None):
    from programmes.services import audit
    now = now or timezone.now()
    closed = []
    for pk in list(ReserveWeek.objects.filter(status=WeekStatus.RUNNING, closes_at__lte=now).values_list("pk",
                                                                                                         flat=True)):
        with transaction.atomic():
            week = ReserveWeek.objects.select_related("programme").get(pk=pk)
            leaving = []
            for seat_pk in list(week.seats.values_list("pk", flat=True)):
                first = ReserveSeat.objects.select_related("business").get(pk=seat_pk)
                account = ledger.account_for(week.programme, first.business)
                seat = ReserveSeat.objects.select_for_update().get(pk=seat_pk)
                if seat.status == SeatStatus.FUNDED:
                    if seat.committed:
                        ledger.move(account, EntryKind.UNCOMMIT, seat.committed, actor,
                                    note=f"week {week.pk} closed", seat=seat)
                    seat.status, seat.committed, seat.closed_at = SeatStatus.CLOSED, 0, now
                    seat.save(update_fields=["status", "committed", "closed_at"])
                if not continues(week.programme, seat.business, week.last_day):
                    leaving.append(account)
            week = ReserveWeek.objects.select_for_update().get(pk=pk)
            if week.status != WeekStatus.RUNNING:
                continue
            week.status, week.closed_at = WeekStatus.CLOSED, now
            week.save(update_fields=["status", "closed_at"])
            audit(actor, "reserve_week_closed", "ReserveWeek", week.pk)
            for account in leaving:
                _create(account, "leaving", week.closes_at + datetime.timedelta(days=settings.RESERVE_REFUND_DAYS),
                        actor)
            closed.append(week)
    return closed


def request_refund(programme, business, actor):
    """The business asks for its free balance back (one due refund at a time: asking again returns it)."""
    from reserve import weeks
    if not weeks.enabled():
        raise RefundError("disabled")
    with transaction.atomic():
        account = ledger.account_for(programme, business)
        refund = _create(account, "requested", timezone.now() + datetime.timedelta(days=settings.RESERVE_REFUND_DAYS),
                         actor)
    if refund is None:
        raise RefundError("nothing")
    return refund


def _create(account, reason, due_by, actor):
    """A due refund of the free balance not yet promised (the account is locked). None when there is nothing."""
    from programmes.services import audit
    existing = account.refunds.filter(status=RefundStatus.DUE).first()
    amount = ledger.available(account)
    if existing is not None and not amount:
        return existing
    if not amount:
        return None
    if existing is not None:  # one transfer: the due refund grows
        existing.amount += amount
        existing.save(update_fields=["amount"])
        refund = existing
    else:
        refund = ReserveRefund.objects.create(
            account=account, amount=amount, destination_wallet=account.last_source_wallet,
            destination_provider=account.last_source_provider, due_by=due_by, reason=reason)
    audit(actor, "reserve_refund_due", "ReserveRefund", refund.pk, amount=refund.amount, reason=reason)
    transaction.on_commit(lambda: _tell(refund, sent=False), robust=True)
    return refund


def sent(refund, reference, fee, actor, destination_wallet=""):
    from programmes.services import audit
    reference = (reference or "").strip()[:100]
    if not reference:
        raise RefundError("reference")
    if not isinstance(fee, int) or isinstance(fee, bool) or fee < 0:
        raise RefundError("fee")
    with transaction.atomic():
        first = ReserveRefund.objects.select_related("account__programme", "account__business").get(pk=refund.pk)
        account = ledger.account_for(first.account.programme, first.account.business)
        refund = ReserveRefund.objects.select_for_update().get(pk=refund.pk)
        if refund.status == RefundStatus.SENT:
            if (refund.reference or "").lower() == reference.lower():
                return refund
            raise RefundError("already_sent")
        if refund.status != RefundStatus.DUE:
            raise RefundError("not_due")
        if fee >= refund.amount:
            raise RefundError("fee")
        refund.destination_wallet = (destination_wallet or "").strip()[:30] or refund.destination_wallet
        if not refund.destination_wallet:
            raise RefundError("destination")
        if ReserveRefund.objects.filter(reference__iexact=reference).exclude(pk=refund.pk).exists():
            raise RefundError("duplicate_reference")
        if account.free < refund.amount:
            raise RefundError("changed")
        business_pays = settings.RESERVE_REFUND_FEE_BEARER == "business"
        out = refund.amount - fee if business_pays else refund.amount
        ledger.move(account, EntryKind.REFUND, out, actor, note=reference, refund=refund)
        if fee and business_pays:
            ledger.move(account, EntryKind.REFUND_FEE, fee, actor, note=reference, refund=refund)
        elif fee:
            OperatingEntry.objects.create(kind=OperatingKind.PAYOUT_FEE, amount=-fee, reference=reference, actor=actor,
                                          note="رسوم إعادة رصيد")
        refund.status, refund.reference, refund.fee = RefundStatus.SENT, reference, fee
        refund.sent_at, refund.sent_by = timezone.now(), actor
        refund.save(update_fields=["status", "reference", "fee", "sent_at", "sent_by", "destination_wallet"])
        audit(actor, "reserve_refund_sent", "ReserveRefund", refund.pk, amount=refund.amount, fee=fee,
              reference=reference)
        transaction.on_commit(lambda: _tell(refund, sent=True), robust=True)
    return refund


def cancel(refund, reason, actor):
    from programmes.services import audit
    reason = (reason or "").strip()[:300]
    if not reason:
        raise RefundError("note")
    with transaction.atomic():
        refund = ReserveRefund.objects.select_for_update().get(pk=refund.pk)
        if refund.status != RefundStatus.DUE:
            raise RefundError("not_due")
        refund.status = RefundStatus.CANCELLED
        refund.save(update_fields=["status"])
        audit(actor, "reserve_refund_cancelled", "ReserveRefund", refund.pk, reason=reason)
    return refund


def _tell(refund, sent):
    from notifications.models import Notification
    from yawmiyati.money import format_money
    account = ReserveAccount.objects.select_related("business__user", "programme").get(pk=refund.account_id)
    business_pays = settings.RESERVE_REFUND_FEE_BEARER == "business"
    if sent:
        title = "أُعيد رصيدكم"
        body = (f"أعاد وَثْب {format_money(refund.amount - (refund.fee if business_pays else 0))} من رصيدكم المحجوز "
                f"في «{account.programme.name}» إلى المحفظة {refund.destination_wallet}. رقم التحويل: {refund.reference}.")
    else:
        title = "إعادة رصيدكم قيد التنفيذ"
        body = (f"سيعيد وَثْب {format_money(refund.amount)} من رصيدكم المحجوز في «{account.programme.name}» إلى آخر "
                f"محفظة حوّلتم منها، في موعد أقصاه {timezone.localtime(refund.due_by):%Y-%m-%d}."
                + (" تُخصم رسوم التحويل من المبلغ إن وُجدت." if business_pays else ""))
    Notification.objects.create(recipient=account.business.user, notification_type="RESERVE_REFUND", title=title,
                                body=body, related_model="ReserveRefund", related_id=str(refund.pk))
