"""Sending a payout to the worker (manual mode: the admin pays from the merchant wallet and records the reference).

- sent(): only from QUEUED; the same reference again returns the same result (a retry or a double tap); another
  reference for a sent payout is refused; never while a dispute is open on the assignment (it becomes HELD). The
  business share leaves the held balance (PAYOUT), the transfer is recorded with its fee (Wathb's operating account
  bears it by default: the worker always gets the full wage), a PaymentDeclaration is made in Wathb's name and the
  wage waits for the worker's acknowledgement, as today.
- failed(): the last transfer did not reach the worker (or the admin rejected it on the worker's «لم أستلم أجري»):
  it stays in the record, marked; the money is held again and the payout is queued for a new transfer. Never a second
  transfer without this explicit step.
The automatic mode (the Phoenix adapter, wages.payments) comes later: payout_mode() is "manual" until then.
"""
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger
from reserve.models import EntryKind, OperatingEntry, OperatingKind, PayoutStatus, PayoutTransfer, WagePayout

ERRORS = {
    "not_queued": "هذه الدفعة ليست بانتظار التحويل.",
    "already_sent": "حُوّلت هذه الدفعة برقم آخر.",
    "reference": "اكتب رقم التحويل.",
    "duplicate_reference": "رقم التحويل هذا مسجّل لدفعة أخرى.",
    "failed_reference": "هذا رقم التحويل الذي لم يصل. اكتب رقم التحويل الجديد.",
    "fee": "الرسوم بالأغورة، من صفر فأكثر.",
    "held": "على هذا اليوم اعتراض مفتوح، فالمبلغ معلّق حتى يُحسم.",
    "not_sent": "لم تُحوَّل هذه الدفعة بعد.",
    "note": "اكتب السبب.",
}


class SendError(Exception):
    pass


def payout_mode():
    return "manual"


def _lock(pk):
    payout = WagePayout.objects.select_related("week__programme", "seat__business").get(pk=pk)
    account = ledger.account_for(payout.week.programme, payout.seat.business)
    payout = WagePayout.objects.select_for_update().select_related(
        "obligation__assignment__worker", "week__programme", "seat__business").get(pk=pk)
    return payout, account


def sent(payout, reference, fee, actor, entered=True):
    """entered=False: reference is our own record id for a transfer through Jawwal Pay's code recorded without the
    number from its message. It stays on the transfer for the admin; the worker's payment record carries none."""
    from programmes.services import audit
    from wages.models import PaymentDeclaration, WageObligationStatus
    from reserve.payouts import _open_dispute
    reference = (reference or "").strip()[:100]
    if not reference:
        raise SendError("reference")
    if not isinstance(fee, int) or isinstance(fee, bool) or fee < 0:
        raise SendError("fee")
    with transaction.atomic():
        payout, account = _lock(payout.pk)
        if payout.status == PayoutStatus.QUEUED and _open_dispute(payout.obligation.assignment):
            payout.status = PayoutStatus.HELD
            payout.save(update_fields=["status"])
            audit(actor, "reserve_payout_held", "WagePayout", payout.pk, reason="open dispute")
            held = True
        else:
            held = False
    if held:
        raise SendError("held")
    with transaction.atomic():
        payout, account = _lock(payout.pk)
        if payout.status == PayoutStatus.SENT:
            last = payout.transfers.filter(failed_at__isnull=True).order_by("-pk").first()
            if last is not None and last.reference.lower() == reference.lower():
                return payout  # the same transfer recorded again: nothing changes
            raise SendError("already_sent")
        if payout.status != PayoutStatus.QUEUED or _open_dispute(payout.obligation.assignment):
            raise SendError("not_queued")
        if payout.transfers.filter(reference__iexact=reference, failed_at__isnull=False).exists():
            raise SendError("failed_reference")  # this payout's own transfer that did not arrive
        if PayoutTransfer.objects.filter(reference__iexact=reference).exists():
            raise SendError("duplicate_reference")
        transfer = PayoutTransfer.objects.create(payout=payout, reference=reference, reference_entered=entered, fee=fee,
                                                 sent_by=actor)
        if payout.business_share:
            ledger.move(account, EntryKind.PAYOUT, payout.business_share, actor, note=f"payout {payout.pk}",
                        payout=payout)
        if fee:
            if settings.RESERVE_PAYOUT_FEE_BEARER == "business" and account.free >= fee:
                ledger.move(account, EntryKind.REFUND_FEE, fee, actor, note=f"payout fee {payout.pk}", payout=payout)
            else:
                OperatingEntry.objects.create(kind=OperatingKind.PAYOUT_FEE, amount=-fee, reference=reference,
                                              payout_transfer=transfer, actor=actor, note="رسوم تحويل أجر")
        payout.status = PayoutStatus.SENT
        payout.save(update_fields=["status"])
        obligation = payout.obligation
        PaymentDeclaration.objects.create(
            wage_obligation=obligation, declared_amount=payout.wage, currency=obligation.currency,
            payment_date=timezone.localdate(), payment_method=payout.payee_provider, payee_wallet=payout.payee_wallet,
            transaction_reference=reference if entered else "", declared_by=actor, provider_confirmed=False)
        obligation.status = WageObligationStatus.AWAITING_ACK
        obligation.save(update_fields=["status"])
        audit(actor, "reserve_payout_sent", "WagePayout", payout.pk, reference=reference, fee=fee, wage=payout.wage)
        transaction.on_commit(lambda: _tell_worker(payout), robust=True)
    return payout


def failed(payout, reason, actor, declaration_done=False):
    """The last transfer did not arrive: marked, money held again, queued for a new transfer. declaration_done: the
    admin's «reject» already set the declaration and the wage (wages.views.AdminVerifyPaymentView)."""
    from programmes.services import audit
    from wages.models import PaymentDeclarationStatus, WageObligationStatus
    reason = (reason or "").strip()[:300]
    if not reason:
        raise SendError("note")
    with transaction.atomic():
        payout, account = _lock(payout.pk)
        if payout.status != PayoutStatus.SENT:
            raise SendError("not_sent")
        transfer = payout.transfers.select_for_update().filter(failed_at__isnull=True).order_by("-pk").first()
        transfer.failed_at, transfer.failed_by, transfer.failed_reason = timezone.now(), actor, reason
        transfer.save(update_fields=["failed_at", "failed_by", "failed_reason"])
        if payout.business_share:
            ledger.move(account, EntryKind.PAYOUT_FAILED, payout.business_share, actor, note=reason, payout=payout)
        payout.status = PayoutStatus.QUEUED
        payout.save(update_fields=["status"])
        if not declaration_done:
            obligation = payout.obligation
            obligation.declarations.filter(
                transaction_reference=transfer.reference if transfer.reference_entered else "").exclude(
                status=PaymentDeclarationStatus.REJECTED).update(
                status=PaymentDeclarationStatus.REJECTED, reviewed_by=actor, reviewed_at=timezone.now(),
                review_notes=reason)
            obligation.status = WageObligationStatus.DUE
            obligation.save(update_fields=["status"])
        audit(actor, "reserve_payout_failed", "WagePayout", payout.pk, reference=transfer.reference, reason=reason)
    return payout


def _tell_worker(payout):
    from notifications.models import Notification
    from yawmiyati.money import format_money
    from accounts import wage_wallet
    worker = payout.obligation.assignment.worker
    Notification.objects.create(
        recipient=worker, notification_type="PAYMENT_DECLARED", title=f"حوّل وَثْب أجرك: {format_money(payout.wage)}",
        body=(f"حوّل وَثْب أجرك كاملًا {format_money(payout.wage)} إلى محفظتك في "
              f"{wage_wallet.provider_name(payout.payee_provider)}. أكّد الاستلام، أو اضغط «لم أستلم أجري» إن لم يصلك."),
        related_model="WageObligation", related_id=str(payout.obligation_id))
