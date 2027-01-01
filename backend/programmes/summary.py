"""One programme's numbers for the APIs (admin and institution): exactly the /org/ dashboard's, from the ledger.

Amounts are {"amount": agorot (integer), "display": «٢٠٨٠ ₪» as in the apps}. Workers appear
only as counts here; nothing personal is included.
"""
import datetime
from collections import Counter

from programmes import ledger as L
from programmes.models import BusinessConfirmation, ProgrammeBusiness
from yawmiyati.money import format_money


def money(agorot):
    return {"amount": agorot, "display": format_money(agorot)}


def attention_counts(ledger, counts):
    """What the dashboard's «يحتاج انتباهك» lists, as numbers (from fund.daily when Wathb pays: wathb_support)."""
    from programmes import payout, wathb_support
    if payout.wathb_pays(ledger.programme):
        return wathb_support.attention_counts(ledger.programme, counts)
    lines = list(ledger.lines.values())
    return {
        "open_disputes": counts.open_dispute,
        "unpaid_lines": sum(1 for l in lines if l.frozen is None and l.amount_due > 0
                            and l.week + datetime.timedelta(days=6) < ledger.today),
        "unconfirmed_payments": sum(1 for l in lines if l.payment and l.payment.business_status == BusinessConfirmation.PENDING),
        "not_received": sum(1 for l in lines if l.payment and l.payment.business_status == BusinessConfirmation.NOT_RECEIVED),
        "awaiting_ack": counts.awaiting_ack,
        "budget_percent": ledger.budget_percent,
    }


def placement_days(programme):
    """A placement programme's day numbers, the same as its /org/ dashboard after PR #69 (placements.portal): recorded =
    not yet paid + awaiting the worker + open dispute; absent, excused and not yet recorded apart. None otherwise."""
    from placements import portal, reporting
    if not reporting.portal_on(programme):
        return None
    n = reporting.dashboard_numbers(programme)
    b = portal.recorded_breakdown(programme)
    return {"recorded": n["recorded"], "unpaid": b["unpaid"], "awaiting": b["awaiting"], "disputed": b["disputed"],
            "verified": n["verified"], "other_proof": n["other_proof"],
            "absent": n["absent"], "excused": n["excused"], "open": n["open"], "outside": n["absent"] + n["excused"] + n["open"]}


def summary(programme, ledger=None):
    ledger = ledger or L.Ledger(programme)
    c = L.count(ledger.days)
    placement = placement_days(programme)
    stats = L.eligible_stats(programme, ledger.days)
    per_week = Counter(d.week for d in ledger.days if d.kind == L.VERIFIED)
    now_week = L.current_week(programme, ledger.today)
    support_due, support_paid = ledger.total_due, ledger.total_paid
    from programmes import payout
    daily_paid = payout.daily_paid(programme)
    if daily_paid:  # the fund, or Wathb for the institution, pays day by day (fund.daily)
        from fund import daily
        t = daily.totals(programme)
        support_due, support_paid = t["due"], t["paid"]
    return {
        "programme_id": programme.pk,
        "stage": programme.status,  # CANCELLED once cancelled before its start
        "week_number": L.week_number(programme, now_week),
        "weeks_total": len(ledger.weeks),
        # a placement programme's pending is its recorded days (the ledger's pending would add the absent days)
        "days": {"total": c.total, "verified": c.verified, "other_proof": c.other_proof,
                 "other_by_proof": dict(sorted(c.other_by_proof.items())),
                 "pending": placement["recorded"] if placement else c.pending,
                 "awaiting_ack": placement["awaiting"] if placement else c.awaiting_ack,
                 "open_dispute": placement["disputed"] if placement else c.open_dispute},
        "placements": placement,  # the documented additive subtree: an unaware client ignores it
        "wages_paid": money(c.wages_paid),
        "workers": {"listed": stats["listed"], "worked": stats["worked"], "min_days": stats["min_days"],
                    "max_days": stats["max_days"]},
        "businesses": {"active": len({d.business_id for d in ledger.days}),
                       "participating": ProgrammeBusiness.objects.filter(programme=programme).count()},
        "support_due": money(support_due),
        "support_paid": money(support_paid),
        "budget": {**money(programme.support_budget), "used": money(support_due if daily_paid else ledger.budget_used),
                   "percent": (support_due * 100 // programme.support_budget if programme.support_budget else 0)
                   if daily_paid else ledger.budget_percent},
        "weeks": [{"number": i + 1, "start": w.isoformat(), "end": (w + datetime.timedelta(days=6)).isoformat(),
                   "verified_days": per_week.get(w, 0)} for i, w in enumerate(ledger.weeks)],
        "attention": attention_counts(ledger, c),
    }
