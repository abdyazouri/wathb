"""Weekly reconciliation for every money record a programme can use. Read-only: nothing here writes.

kind_of(programme) says which record a programme's weeks are paid through:
- RESERVED: the reserved wage balance (reserve.week_reconciliation): a programme with ReserveWeeks;
- STATEMENTS: weekly statements the institution pays (programmes.ledger): owed per business per week, frozen and
  paid by finance (StatementLine, SupportPayment, StatementAdjustment for days verified after the freeze);
- DAILY: daily support Wathb pays per business-day (fund.daily, DailyPayment): from the fund's pool for a FUND
  programme (ProgrammeWeek: a RESERVE at activation, more RESERVEs for late days, a RELEASE at settlement), or from
  the programme's own balance for «وَثْب يدفع عنكم» (no weekly pool).

statements(programme, week) and daily(programme, week) return {"rows": [Row …] mismatches first, "total": Row,
"mismatches": n}. Each check is one function in CHECKS, so a test can name the check it covers.
"""
import datetime
from dataclasses import dataclass, field

from django.db.models import Sum
from django.utils import timezone

from programmes import ledger as L
from programmes import payout

RESERVED, STATEMENTS, DAILY = "reserved", "statements", "daily"
STATEMENT_COLUMNS = ("verified_days", "other_proof_days", "pending_days", "adjustment_days", "rate", "amount_due",
                     "paid", "still_open")
DAILY_COLUMNS = ("days", "owed", "reserved", "paid", "came_back", "still_open")


@dataclass
class Row:
    business_id: int
    name: str
    figures: dict
    reasons: list = field(default_factory=list)
    references: list = field(default_factory=list)

    @property
    def mismatch(self):
        return bool(self.reasons)


def kind_of(programme):
    from reserve.models import ReserveWeek
    if ReserveWeek.objects.filter(programme=programme).exists():
        return RESERVED
    if payout.payer_is_institution(programme):
        return STATEMENTS
    if payout.daily_paid(programme):
        return DAILY
    return None


def weeks_of(programme, kind, today=None):
    """The weeks to choose from, newest first: (week_start, first day, last day)."""
    today = today or timezone.localdate()
    if kind == RESERVED:
        from reserve.models import ReserveWeek
        return [(w.week_start, w.first_day, w.last_day)
                for w in ReserveWeek.objects.filter(programme=programme).order_by("-week_start")]
    if kind == DAILY and programme.funding_path == "FUND":
        from fund.models import ProgrammeWeek
        starts = ProgrammeWeek.objects.filter(programme=programme).order_by("-week_start").values_list(
            "week_start", flat=True)
    else:
        starts = sorted((w for w in L.programme_weeks(programme) if w <= today), reverse=True)
    return [(w, max(w, programme.start_date), min(w + datetime.timedelta(days=6), programme.end_date))
            for w in starts]


def _sort(rows):
    rows.sort(key=lambda r: (not r.mismatch, r.name))
    return rows


# ── weekly statements (the institution pays) ─────────────────────────────────────

def _frozen_amount(line, ctx):
    """A frozen line's amount due is its verified days × its rate plus the adjustments carried into it."""
    from programmes.models import StatementAdjustment
    if line.frozen is None:
        return False
    carried = StatementAdjustment.objects.filter(target_line=line.frozen).aggregate(s=Sum("amount"))["s"] or 0
    return line.frozen.amount_due != line.frozen.verified_days * line.frozen.rate + carried


def _late_uncovered(line, ctx):
    """Days verified after the week was frozen that no carry-over adjustment covers (no open week left to take them)."""
    return any(source is line for source, _ in ctx["ledger"].unplaced)


def _no_payment(line, ctx):
    """A frozen line is a line recorded as paid; it must have its SupportPayment."""
    return line.frozen is not None and line.payment is None


def _payment_amount(line, ctx):
    return line.payment is not None and line.payment.amount != line.amount_due


STATEMENT_CHECKS = {"frozen_amount": _frozen_amount, "late_uncovered": _late_uncovered, "no_payment": _no_payment,
                    "payment_amount": _payment_amount}


def statements(programme, week, today=None):
    from programmes.models import StatementLine, SupportPayment
    ledger = L.Ledger(programme, today)
    ctx = {"ledger": ledger}
    rows = []
    for line in ledger.week_lines(week):
        paid = line.payment.amount if line.payment is not None else 0
        figures = {"verified_days": line.verified_days, "other_proof_days": line.other_proof_days,
                   "pending_days": line.pending_days, "adjustment_days": line.adjustment_days, "rate": line.rate,
                   "amount_due": line.amount_due, "paid": paid, "still_open": line.amount_due - paid}
        reasons = [code for code, check in STATEMENT_CHECKS.items() if check(line, ctx)]
        rows.append(Row(line.business_id, line.business_name, figures, reasons,
                        [line.payment.reference] if line.payment is not None else []))

    # The statement's total, again from the database: every stored line of the week (paid or not, in the ledger's
    # view or not) and every live line, against the sum of the rows.
    stored = StatementLine.objects.filter(statement__programme=programme, statement__week_start=week)
    live_due = sum(line.amount_due for line in ledger.week_lines(week) if line.frozen is None)
    total = {c: sum(r.figures[c] for r in rows) for c in STATEMENT_COLUMNS if c != "rate"}
    total["rate"] = programme.support_rate
    recomputed_due = (stored.aggregate(s=Sum("amount_due"))["s"] or 0) + live_due
    recomputed_paid = SupportPayment.objects.filter(line__in=stored).aggregate(s=Sum("amount"))["s"] or 0
    reasons = [] if (recomputed_due, recomputed_paid) == (total["amount_due"], total["paid"]) else ["total"]
    return {"rows": _sort(rows), "total": Row(0, "", total, reasons),
            "mismatches": sum(r.mismatch for r in rows) + bool(reasons)}


# ── daily support (Wathb pays each business-day) ────────────────────────────────

def _no_payment_record(day_rows, ctx):
    """An owed day with no payment record once its week's books are closed (settled, or past the settlement delay)."""
    return any(d.state == "READY" for d in day_rows) and ctx["closed"]


def _no_reference(day_rows, ctx):
    return any(d.payment is not None and not (d.payment.reference or "").strip() for d in day_rows)


DAILY_DAY_CHECKS = {"no_payment_record": _no_payment_record, "no_reference": _no_reference}


def _pool_paid(week_ctx):
    """FUND: the week's payments cannot exceed what the pool holds for the week (its reserves less its releases)."""
    pw = week_ctx["pw"]
    return pw is not None and week_ctx["paid"] > week_ctx["held"]


def _stored(week_ctx):
    """FUND: the ProgrammeWeek's stored figures against its pool entries: reserved is the activation RESERVE;
    released is the RELEASE entries, and on a settled week what the reserves held at settlement less final_due."""
    pw = week_ctx["pw"]
    if pw is None:
        return False
    from fund.models import EntryKind
    entries = list(pw.entries.order_by("created_at", "pk"))
    reserves = [e for e in entries if e.kind == EntryKind.RESERVE]
    releases = sum(e.amount for e in entries if e.kind == EntryKind.RELEASE)
    if not reserves or -reserves[0].amount != pw.reserved:
        return True
    if pw.status != "SETTLED":
        return releases != 0 or pw.released is not None
    held_at_settle = -sum(e.amount for e in reserves if e.created_at <= pw.settled_at)
    expected = max(held_at_settle - (pw.final_due or 0), 0)
    return (pw.released or 0) != releases or (pw.released or 0) != expected


DAILY_WEEK_CHECKS = {"pool_paid": _pool_paid, "stored": _stored}


def daily(programme, week, today=None):
    from fund import daily as fund_daily
    from fund.models import DailyPayment, EntryKind, ProgrammeWeek
    from fund.weekly import SETTLE_AFTER_DAYS
    today = today or timezone.localdate()
    end = week + datetime.timedelta(days=6)
    pw = ProgrammeWeek.objects.filter(programme=programme, week_start=week).first() \
        if programme.funding_path == "FUND" else None
    closed = (pw is not None and pw.status == "SETTLED") or today > end + datetime.timedelta(days=SETTLE_AFTER_DAYS)
    by_business = {}
    for d in fund_daily.business_days([programme], week, end):
        by_business.setdefault(d.business.pk, []).append(d)
    rows = []
    for business_id, day_rows in by_business.items():
        owed_days = [d for d in day_rows if d.state in (fund_daily.READY, fund_daily.PAID)]
        owed = sum(d.amount for d in owed_days)
        paid = sum(d.payment.amount for d in day_rows if d.payment is not None)
        figures = {"days": len(owed_days), "owed": owed, "reserved": None, "paid": paid, "came_back": None,
                   "still_open": owed - paid}
        reasons = [code for code, check in DAILY_DAY_CHECKS.items() if check(day_rows, {"closed": closed})]
        rows.append(Row(business_id, day_rows[0].business.legal_name, figures, reasons,
                        [d.payment.reference for d in day_rows if d.payment is not None and d.payment.reference]))

    reserved = came_back = None
    if pw is not None:
        reserved = -(pw.entries.filter(kind=EntryKind.RESERVE).aggregate(s=Sum("amount"))["s"] or 0)
        came_back = pw.entries.filter(kind=EntryKind.RELEASE).aggregate(s=Sum("amount"))["s"] or 0
    total = {"days": sum(r.figures["days"] for r in rows), "owed": sum(r.figures["owed"] for r in rows),
             "reserved": reserved, "paid": sum(r.figures["paid"] for r in rows), "came_back": came_back,
             "still_open": sum(r.figures["still_open"] for r in rows)}
    week_ctx = {"pw": pw, "paid": total["paid"], "held": (reserved or 0) - (came_back or 0)}
    reasons = [code for code, check in DAILY_WEEK_CHECKS.items() if check(week_ctx)]
    # The total, again from the records: everything the week owes and every payment recorded for its days.
    recomputed_owed = fund_daily.week_due(programme, week)
    recomputed_paid = DailyPayment.objects.filter(programme=programme, work_date__gte=week,
                                                  work_date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
    if (recomputed_owed, recomputed_paid) != (total["owed"], total["paid"]):
        reasons.append("total")
    return {"rows": _sort(rows), "total": Row(0, "", total, reasons), "pool": pw is not None,
            "mismatches": sum(r.mismatch for r in rows) + bool(reasons)}


def reserved(programme, week_start):
    """The reserved balance's own reconciliation, in this module's shape."""
    from reserve import week_reconciliation as R
    from reserve.models import ReserveWeek
    result = R.week(ReserveWeek.objects.get(programme=programme, week_start=week_start))
    rows = [Row(r.business_id, r.name, {**r.figures, "seat_status": r.seat_status}, r.reasons) for r in result["rows"]]
    total = result["total"]
    return {"rows": rows, "total": Row(0, "", total.figures, total.reasons), "support": result["support"],
            "mismatches": result["mismatches"] + (1 if total.reasons else 0)}


def run(programme, kind, week_start, today=None):
    return {RESERVED: reserved, STATEMENTS: statements, DAILY: daily}[kind](programme, week_start,
                                                                          **({} if kind == RESERVED else
                                                                             {"today": today}))
