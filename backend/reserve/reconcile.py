"""Reconciliation across every account that holds Wathb money.

What the app says Wathb holds (holdings()) is the sum of four parts:
- the fund: the donations received (net of reversals, with or without a category yet) less the daily support it paid
  and the support share of the wages Wathb sent for its programmes; and the fee account, if any fee was taken;
- the «وَثْب يدفع عنكم» budgets: what each programme received less what went back, moved on, or was paid;
- the businesses' reserved balances (free + committed + held);
- Wathb's operating money: the funding it put in to cover transfer fees, less those fees.
The admin counts every active account (MoneyAccount) at one moment and enters each statement's balance; the sum of
the snapshots must equal the app's total. The only movements outside the three kinds of money are transfer fees and
the operating funding that covers them. A count is due within RESERVE_RECONCILE_HOURS of each week's close.
"""
import datetime

from django.conf import settings
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from reserve.models import (
    AccountSnapshot, MoneyAccount, OperatingEntry, OperatingKind, PayoutStatus, Reconciliation, RefundStatus,
    ReserveAccount, ReserveRefund, ReserveWeek, WagePayout, WeekStatus,
)

ERRORS = {
    "missing": "أدخل رصيد كل حساب نشط.",
    "balance": "الرصيد بالأغورة، من صفر فأكثر.",
    "unknown_account": "حساب غير معروف أو غير نشط.",
    "name": "اكتب اسم الحساب.",
    "kind": "نوع الحساب غير صالح.",
    "amount": "المبلغ بالأغورة: موجب للتمويل، وغير صفر للتسوية.",
    "operating_kind": "النوع: FUNDING أو ADJUSTMENT.",
    "note": "اكتب السبب.",
}


class ReconcileError(Exception):
    pass


def _sum(rows, field="amount"):
    return rows.aggregate(s=Sum(field))["s"] or 0


def holdings():
    """{fund, fund_fees, wathb_programmes, reserved_balances, operating, total} in agorot, now."""
    from fund import services as fund_services
    from fund.models import FEE_ACCOUNT, DailyPayment, EntryKind, PoolEntry
    from programmes import wathb
    from programmes.models import FundingPath, Programme
    fund = (_sum(PoolEntry.objects.filter(kind__in=[EntryKind.CREDIT, EntryKind.REVERSAL]).exclude(account=FEE_ACCOUNT))
            + fund_services.unassigned_total()
            - _sum(DailyPayment.objects.filter(programme__funding_path=FundingPath.FUND))
            - _sum(WagePayout.objects.filter(week__programme__funding_path=FundingPath.FUND,
                                             status=PayoutStatus.SENT), "support_share"))
    fees = _sum(PoolEntry.objects.filter(account=FEE_ACCOUNT))
    programmes = sum(wathb.held_money(wathb.money(p)) for p in Programme.objects.filter(payer="WATHB").exclude(
        funding_path=FundingPath.FUND))
    reserved = sum(a.total for a in ReserveAccount.objects.all())
    operating = _sum(OperatingEntry.objects.all())
    parts = {"fund": fund, "fund_fees": fees, "wathb_programmes": programmes, "reserved_balances": reserved,
             "operating": operating}
    return {**parts, "total": sum(parts.values())}


def due(now=None):
    """What is late: counts due after a week's close, payouts and refunds past their time, and SHORT payouts."""
    now = now or timezone.now()
    last = Reconciliation.objects.order_by("-as_of").first()
    window = datetime.timedelta(hours=settings.RESERVE_RECONCILE_HOURS)
    weeks = ReserveWeek.objects.filter(status=WeekStatus.CLOSED)
    if last is not None:
        weeks = weeks.filter(closed_at__gt=last.as_of)
    return {"reconcile_weeks": [{"id": w.pk, "programme": w.programme.name, "closed_at": w.closed_at.isoformat(),
                                 "overdue": w.closed_at + window < now}
                                for w in weeks.select_related("programme").order_by("closed_at")],
            "payouts_overdue": WagePayout.objects.filter(status=PayoutStatus.QUEUED, due_at__lt=now).count(),
            "payouts_short": WagePayout.objects.filter(status=PayoutStatus.SHORT).count(),
            "refunds_overdue": ReserveRefund.objects.filter(status=RefundStatus.DUE, due_by__lt=now).count()}


def record(balances, actor, note="", as_of=None):
    """balances: [{"account": id, "balance": agorot}] for every active account. Saves the snapshots and the count."""
    from programmes.services import audit
    as_of = as_of or timezone.now()
    active = {a.pk: a for a in MoneyAccount.objects.filter(active=True)}
    given = {}
    for row in balances or []:
        try:
            pk, balance = int(row.get("account")), row.get("balance")
        except (TypeError, ValueError, AttributeError):
            raise ReconcileError("unknown_account")
        if pk not in active:
            raise ReconcileError("unknown_account")
        if not isinstance(balance, int) or isinstance(balance, bool) or balance < 0:
            raise ReconcileError("balance")
        given[pk] = balance
    if not active or set(given) != set(active):
        raise ReconcileError("missing")
    with transaction.atomic():
        held = holdings()
        count = Reconciliation.objects.create(as_of=as_of, app_total=held["total"], snapshot_total=sum(given.values()),
                                              breakdown=held, recorded_by=actor, note=(note or "")[:300])
        for pk, balance in given.items():
            AccountSnapshot.objects.create(account=active[pk], as_of=as_of, balance=balance, recorded_by=actor,
                                           reconciliation=count)
        audit(actor, "reserve_reconciled", "Reconciliation", count.pk, app_total=count.app_total,
              snapshot_total=count.snapshot_total, difference=count.difference)
    return count


def add_account(name, kind, last4, actor):
    from programmes.services import audit
    from reserve.models import AccountKind
    name = (name or "").strip()[:100]
    if not name:
        raise ReconcileError("name")
    if kind not in AccountKind.values:
        raise ReconcileError("kind")
    account = MoneyAccount.objects.create(name=name, kind=kind, last4="".join(c for c in (last4 or "") if c.isdigit())[-4:])
    audit(actor, "reserve_money_account_added", "MoneyAccount", account.pk, kind=kind)
    return account


def set_active(account, active, actor):
    from programmes.services import audit
    account.active = bool(active)
    account.save(update_fields=["active"])
    audit(actor, "reserve_money_account_active", "MoneyAccount", account.pk, active=account.active)
    return account


def operating(kind, amount, reference, note, actor):
    """FUNDING (Wathb's own money put in to cover fees: positive), or ADJUSTMENT (signed, with a written reason)."""
    from programmes.services import audit
    if kind not in (OperatingKind.FUNDING, OperatingKind.ADJUSTMENT):
        raise ReconcileError("operating_kind")
    if not isinstance(amount, int) or isinstance(amount, bool) or amount == 0 or \
            (kind == OperatingKind.FUNDING and amount < 0):
        raise ReconcileError("amount")
    note = (note or "").strip()[:300]
    if kind == OperatingKind.ADJUSTMENT and not note:
        raise ReconcileError("note")
    entry = OperatingEntry.objects.create(kind=kind, amount=amount, reference=(reference or "").strip()[:100],
                                          note=note, actor=actor)
    audit(actor, "reserve_operating_entry", "OperatingEntry", entry.pk, kind=kind, amount=amount)
    return entry
