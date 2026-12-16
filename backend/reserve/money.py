"""Money into the reserved balance: the admin records a business's transfer to Wathb's merchant wallet (manual mode),
optionally matching the business's «أعلمنا بتحويلك». Each write locks the account, is audited, and funds the
business's waiting seats once its free balance covers them."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from reserve import ledger, weeks
from reserve.models import (
    ClaimStatus, EntryKind, OperatingEntry, OperatingKind, ReserveSeat, ReserveTopUp, SeatStatus, TopUpClaim,
)

ERRORS = {
    "disabled": "الرصيد المحجوز غير مفعّل.",
    "amount": "المبلغ بالأغورة، أكبر من صفر.",
    "fee": "الرسوم بالأغورة، من صفر إلى أقل من المبلغ.",
    "reference": "اكتب رقم التحويل.",
    "duplicate_reference": "رقم التحويل هذا مسجّل لتحويل آخر.",
    "source_wallet": "اكتب رقم المحفظة التي حُوّل منها المبلغ.",
    "future_date": "التاريخ لا يكون في المستقبل.",
    "not_member": "هذه المنشأة ليس لها مقعد ولا عضوية في هذا البرنامج.",
    "already_voided": "أُلغي هذا التحويل من قبل.",
    "spent": "صُرف من هذا التحويل أو حُجز، فلا يُلغى.",
    "note": "اكتب السبب.",
    "claim": "طلب المطابقة غير موجود أو طوبق من قبل.",
    "insufficient": "الرصيد لا يكفي.",
}


class MoneyError(Exception):
    pass


def _int(value, code, minimum=1):
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise MoneyError(code)
    return value


def _eligible(programme, business):
    from programmes.models import ProgrammeBusiness
    return (ProgrammeBusiness.objects.filter(programme=programme, business=business).exists()
            or ReserveSeat.objects.filter(week__programme=programme, business=business).exists())


def record_topup(programme, business, amount_sent, fee, received_on, reference, source_wallet, source_provider,
                 actor, claim=None):
    """Idempotent: the same reference for the same business, programme and amount returns the recorded top-up."""
    from programmes.services import audit
    if not weeks.in_use(programme):
        raise MoneyError("disabled")
    amount_sent = _int(amount_sent, "amount")
    fee = _int(fee or 0, "fee", minimum=0)
    if fee >= amount_sent:
        raise MoneyError("fee")
    reference = (reference or "").strip()[:100]
    if not reference:
        raise MoneyError("reference")
    source_wallet = (source_wallet or "").strip()[:30]
    if not source_wallet:
        raise MoneyError("source_wallet")
    if received_on > timezone.localdate():
        raise MoneyError("future_date")
    if not _eligible(programme, business):
        raise MoneyError("not_member")
    with transaction.atomic():
        account = ledger.account_for(programme, business)
        existing = ReserveTopUp.objects.filter(reference__iexact=reference).first()
        if existing is not None:
            if existing.account_id == account.pk and existing.amount_sent == amount_sent:
                return existing
            raise MoneyError("duplicate_reference")
        business_bears = settings.RESERVE_TOPUP_FEE_BEARER == "business"
        credited = amount_sent - fee if business_bears else amount_sent
        if claim is not None:
            claim = TopUpClaim.objects.select_for_update().filter(pk=claim.pk, status=ClaimStatus.OPEN).first()
            if claim is None:
                raise MoneyError("claim")
        topup = ReserveTopUp.objects.create(
            account=account, amount_sent=amount_sent, fee=fee, amount_credited=credited, received_on=received_on,
            reference=reference, source_wallet=source_wallet, source_provider=(source_provider or "")[:30],
            claim=claim, recorded_by=actor)
        ledger.move(account, EntryKind.TOPUP, credited, actor, note=f"topup {reference}", topup=topup)
        if fee and not business_bears:
            OperatingEntry.objects.create(kind=OperatingKind.PAYOUT_FEE, amount=-fee, reference=reference,
                                          note="رسوم تحويل وارد من منشأة", actor=actor)
        account.last_source_wallet, account.last_source_provider = source_wallet, topup.source_provider
        account.save(update_fields=["last_source_wallet", "last_source_provider"])
        if claim is not None:
            claim.status = ClaimStatus.MATCHED
            claim.save(update_fields=["status"])
        audit(actor, "reserve_topup_recorded", "ReserveTopUp", topup.pk, account_id=account.pk,
              amount_sent=amount_sent, fee=fee, credited=credited, reference=reference)
        _tell(topup)
        for seat in ReserveSeat.objects.filter(week__programme=programme, business=business,
                                               status=SeatStatus.INVITED).order_by("deadline"):
            weeks.try_fund(seat, account, actor)
    return topup


def void_topup(topup, reason, actor):
    from programmes.services import audit
    reason = (reason or "").strip()[:300]
    if not reason:
        raise MoneyError("note")
    with transaction.atomic():
        topup = ReserveTopUp.objects.select_for_update().select_related("account").get(pk=topup.pk)
        account = ledger.account_for(topup.account.programme, topup.account.business)
        if topup.voided_at:
            raise MoneyError("already_voided")
        if account.free < topup.amount_credited:
            raise MoneyError("spent")
        ledger.move(account, EntryKind.TOPUP_VOID, topup.amount_credited, actor, note=reason, topup=topup)
        topup.voided_at, topup.voided_by, topup.void_reason = timezone.now(), actor, reason
        topup.save(update_fields=["voided_at", "voided_by", "void_reason"])
        audit(actor, "reserve_topup_voided", "ReserveTopUp", topup.pk, reason=reason)
    return topup


def claim_transfer(programme, business, amount, reference, source_wallet, actor):
    """«أعلمنا بتحويلك»: waits for the admin to match it; adds nothing by itself."""
    from programmes.services import audit
    if not weeks.in_use(programme):
        raise MoneyError("disabled")
    amount = _int(amount, "amount")
    reference = (reference or "").strip()[:100]
    if not reference:
        raise MoneyError("reference")
    if not (source_wallet or "").strip():
        raise MoneyError("source_wallet")
    if not _eligible(programme, business):
        raise MoneyError("not_member")
    claim = TopUpClaim.objects.create(programme=programme, business=business, amount=amount, reference=reference,
                                      source_wallet=source_wallet.strip()[:30], created_by=actor)
    audit(actor, "reserve_topup_claimed", "TopUpClaim", claim.pk, programme_id=programme.pk,
          business_id=business.pk, amount=amount)
    return claim


def _tell(topup):
    from notifications.models import Notification
    from yawmiyati.money import format_money
    account = topup.account
    Notification.objects.create(
        recipient=account.business.user, notification_type="RESERVE_TOPUP", title="وصل تحويلكم",
        body=(f"أُضيف {format_money(topup.amount_credited)} إلى رصيدكم المحجوز في «{account.programme.name}». "
              f"رصيدكم الحر الآن {format_money(account.free)}."),
        related_model="ReserveAccount", related_id=str(account.pk))
