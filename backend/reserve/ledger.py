"""The only place a ReserveAccount changes. Callers hold the account row (account_for(lock=True)) inside
transaction.atomic; every change writes a ReserveEntry and an audit event, and no bucket ever goes below zero.

Buckets: free → committed (COMMIT) → held (HOLD) → out (PAYOUT); RELEASE held → free; UNCOMMIT committed → free;
TOPUP → free; REFUND / REFUND_FEE / TOPUP_VOID free → out.
"""
from reserve.models import EntryKind, ReserveAccount, ReserveEntry


class ReserveError(Exception):
    pass


# kind: (from bucket or None for money in, to bucket or None for money out)
MOVES = {
    EntryKind.TOPUP: (None, "free"),
    EntryKind.TOPUP_VOID: ("free", None),
    EntryKind.COMMIT: ("free", "committed"),
    EntryKind.UNCOMMIT: ("committed", "free"),
    EntryKind.HOLD: ("committed", "held"),
    EntryKind.RELEASE: ("held", "free"),
    EntryKind.PAYOUT: ("held", None),
    EntryKind.PAYOUT_FAILED: (None, "held"),
    EntryKind.REFUND: ("free", None),
    EntryKind.REFUND_FEE: ("free", None),
}


def account_for(programme, business, lock=True):
    """The business's account for the programme (created empty the first time), locked for update."""
    ReserveAccount.objects.get_or_create(programme=programme, business=business)
    rows = ReserveAccount.objects.filter(programme=programme, business=business)
    return (rows.select_for_update() if lock else rows).get()


def move(account, kind, amount, actor=None, note="", source=None, **links):
    """One entry. source overrides the bucket a HOLD takes from ("free" when the seat's committed part is used up)."""
    from programmes.services import audit
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise ReserveError("amount")
    src, dst = MOVES[kind]
    src = source or src
    if src is not None:
        if getattr(account, src) < amount:
            raise ReserveError("insufficient")
        setattr(account, src, getattr(account, src) - amount)
    if dst is not None:
        setattr(account, dst, getattr(account, dst) + amount)
    account.save(update_fields=["free", "committed", "held"])
    entry = ReserveEntry.objects.create(account=account, kind=kind, amount=amount, actor=actor, note=note[:300],
                                        **links)
    audit(actor, f"reserve_{kind.lower()}", "ReserveAccount", account.pk, programme_id=account.programme_id,
          business_id=account.business_id, amount=amount, entry_id=entry.pk,
          free=account.free, committed=account.committed, held=account.held)
    return entry


def available(account):
    """The free balance not promised to a refund that is due (seats are funded only from this)."""
    from django.db.models import Sum
    from reserve.models import RefundStatus
    due = account.refunds.filter(status=RefundStatus.DUE).aggregate(s=Sum("amount"))["s"] or 0
    return max(0, account.free - due)


def entries_total(account):
    """What the entries say the account holds (money in − money out): equals account.total."""
    total = 0
    for kind, amount in ReserveEntry.objects.filter(account=account).values_list("kind", "amount"):
        src, dst = MOVES[kind]
        if src is None:
            total += amount
        elif dst is None:
            total -= amount
    return total
