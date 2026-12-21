"""Weekly reconciliation of the reserved wage balance: for one ReserveWeek, per business (its seat), what the
business's share of the wages came to, set against the money movements. Read-only: nothing here writes.

Each figure is the business share (the money the business holds with Wathb, in agorot), from two independent sources
so that one can catch the other:
- owed: the business share of the week's confirmed days (its WagePayouts, except days released as not done);
- reserved: what was set aside for the week: the seat's COMMIT entries, plus any HOLD taken from the free balance
  when the commitment ran out;
- paid: the business share of the payouts sent to workers (WagePayout SENT);
- came back: what returned to the business's free balance: the unused commitment (UNCOMMIT) and the days released
  as not done (RELEASE);
- still open: what is still set aside: the seat's committed part, plus the business share of the days queued or
  held for a dispute.
A row agrees when reserved = paid + came back + still open (the money adds up), owed = paid + held for its days
(every owed day is covered), and the records agree with the ledger entries (paid, held, released, the seat's used and
committed parts, a transfer behind each sent payout, every entry on this business's own account). Any other row is a
mismatch, with its reasons. The total line is computed again from the whole week's entries, payouts and seats, not
added up from the rows; if it differs from the sum of the rows, it is a mismatch too.
Not in a week: top-ups and refunds belong to the business's account across weeks, and a payout transfer fee borne by
the business (REFUND_FEE on a payout) comes from its free balance; none of them is a movement of the week's seat.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from django.db.models import Q, Sum

from reserve import support
from reserve.models import EntryKind, PayoutStatus, ReserveEntry, ReserveSeat, WagePayout

COLUMNS = ("days", "owed", "reserved", "paid", "came_back", "still_open")
HELD = (PayoutStatus.QUEUED, PayoutStatus.HELD)
REASONS = ("balance", "short", "paid_ledger", "held_ledger", "released_ledger", "used", "committed", "no_transfer",
           "transfer_not_sent", "other_account", "total")


@dataclass
class Row:
    business_id: int
    name: str
    seat_status: str
    figures: dict
    reasons: list = field(default_factory=list)

    @property
    def mismatch(self):
        return bool(self.reasons)


def _figures(e, recs, committed, used):
    """The row's figures and its reasons, from entry sums e (by kind), record sums recs (by payout status, business
    share) and the seat's stored committed and used parts."""
    hold_from_committed = e[EntryKind.COMMIT] - e[EntryKind.UNCOMMIT] - committed
    from_free = e[EntryKind.HOLD] - hold_from_committed
    paid_entries = e[EntryKind.PAYOUT] - e[EntryKind.PAYOUT_FAILED]
    held_entries = e[EntryKind.HOLD] - e[EntryKind.RELEASE] - paid_entries
    owed = recs["owed"]
    figures = {"days": recs["days"], "owed": owed, "reserved": e[EntryKind.COMMIT] + from_free,
               "paid": recs[PayoutStatus.SENT], "came_back": e[EntryKind.UNCOMMIT] + e[EntryKind.RELEASE],
               "still_open": committed + recs["held"]}
    reasons = []
    if figures["reserved"] != figures["paid"] + figures["came_back"] + figures["still_open"]:
        reasons.append("balance")
    if recs[PayoutStatus.SHORT] or owed != figures["paid"] + recs["held"]:
        reasons.append("short")
    if paid_entries != recs[PayoutStatus.SENT]:
        reasons.append("paid_ledger")
    if held_entries != recs["held"]:
        reasons.append("held_ledger")
    if e[EntryKind.RELEASE] != recs[PayoutStatus.RELEASED]:
        reasons.append("released_ledger")
    if used is not None and used != e[EntryKind.HOLD] - e[EntryKind.RELEASE]:
        reasons.append("used")
    if hold_from_committed < 0 or from_free < 0:
        reasons.append("committed")
    return figures, reasons


def _record_sums(payouts):
    out = defaultdict(int)
    for p in payouts:
        out[p.status] += p.business_share
        if p.status != PayoutStatus.RELEASED:
            out["owed"] += p.business_share
            out["days"] += 1
        if p.status in HELD:
            out["held"] += p.business_share
    return out


def week(reserve_week):
    """{"rows": [Row …] mismatches first, "total": Row, "support": {...}, "mismatches": n}."""
    seats = list(ReserveSeat.objects.filter(week=reserve_week).select_related("business").order_by(
        "business__legal_name", "pk"))
    payouts = list(WagePayout.objects.filter(week=reserve_week).prefetch_related("transfers"))
    entries = list(ReserveEntry.objects.filter(Q(seat__week=reserve_week) | Q(payout__week=reserve_week))
                   .select_related("account", "payout"))
    by_seat_payouts = defaultdict(list)
    for p in payouts:
        by_seat_payouts[p.seat_id].append(p)
    by_seat_entries = defaultdict(lambda: defaultdict(int))
    wrong_account = set()
    seat_business = {s.pk: s.business_id for s in seats}
    for entry in entries:
        seat_id = entry.seat_id or (entry.payout.seat_id if entry.payout_id else None)
        if entry.kind == EntryKind.REFUND_FEE:
            continue  # a fee from the free balance, not a movement of the seat
        by_seat_entries[seat_id][entry.kind] += entry.amount
        if (entry.account.business_id != seat_business.get(seat_id)
                or entry.account.programme_id != reserve_week.programme_id):
            wrong_account.add(seat_id)

    rows = []
    for seat in seats:
        mine = by_seat_payouts.get(seat.pk, [])
        figures, reasons = _figures(by_seat_entries[seat.pk], _record_sums(mine), seat.committed, seat.used)
        for p in mine:
            standing = [t for t in p.transfers.all() if t.failed_at is None]
            if p.status == PayoutStatus.SENT and not standing:
                reasons.append("no_transfer")
            if p.status != PayoutStatus.SENT and standing:
                reasons.append("transfer_not_sent")
        if seat.pk in wrong_account:
            reasons.append("other_account")
        rows.append(Row(seat.business_id, seat.business.legal_name, seat.status, figures,
                        list(dict.fromkeys(reasons))))

    # The total, again from the whole week: entries, payouts and seats taken together, not from the rows.
    all_entries = defaultdict(int)
    for kind, amount in (ReserveEntry.objects.filter(Q(seat__week=reserve_week) | Q(payout__week=reserve_week))
                         .exclude(kind=EntryKind.REFUND_FEE).values_list("kind").annotate(s=Sum("amount"))):
        all_entries[kind] = amount
    committed = sum(s.committed for s in seats)
    figures, reasons = _figures(all_entries, _record_sums(payouts), committed, None)
    summed = {c: sum(r.figures[c] for r in rows) for c in COLUMNS}
    if summed != figures:
        reasons.append("total")
    total = Row(0, "", "", figures, reasons)

    rows.sort(key=lambda r: (not r.mismatch, r.name))
    taken = support.used(reserve_week)
    sent = sum(p.support_share for p in payouts if p.status == PayoutStatus.SENT)
    return {"rows": rows, "total": total, "summed": summed, "mismatches": sum(r.mismatch for r in rows),
            "support": {"reserved": reserve_week.support_reserved, "taken": taken, "sent": sent,
                        "over": taken > reserve_week.support_reserved}}
