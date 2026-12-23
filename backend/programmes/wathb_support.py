"""«وَثْب يدفع عنكم»: the support money the /org/ pages, the institution API and the summary show for a programme Wathb
pays (payout.wathb_pays), from fund.daily by the same rule as fund.daily.totals, so no page keeps a second rule:

- due: the READY and PAID business-days (fund.daily.business_days: WORKER_ACK, ADMIN_PHONE and DISPUTE_RESOLVED days
  all count), plus the support share the reserved balance's payouts took (queued, held or sent);
- paid: what was really paid, the DailyPayment rows, plus the reserved balance's support already sent.

Each amount is kept by business and work date, so a page groups it by business, by week (Saturday) or by the month of
the work date. Days stay the ledger's (only WORKER_ACK is a verified day, other proofs shown apart): only the money
comes from here. A programme the institution pays itself never comes here (for_programme gives None).
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass

from programmes import payout


@dataclass(frozen=True)
class Row:
    business_id: int
    work_date: datetime.date
    due: int
    paid: int


class Support:
    def __init__(self, programme):
        from fund import daily
        from fund.models import DailyPayment
        from reserve.models import PayoutStatus, WagePayout
        from reserve.support import TAKING
        self.programme = programme
        rows = [Row(d.business.pk, d.date, d.amount, 0)
                for d in daily.business_days([programme]) if d.state in (daily.READY, daily.PAID)]
        rows += [Row(business_id, work_date, 0, amount) for business_id, work_date, amount in
                 DailyPayment.objects.filter(programme=programme).values_list("business_id", "work_date", "amount")]
        for business_id, work_date, share, status in WagePayout.objects.filter(
                week__programme=programme, status__in=TAKING).values_list(
                "seat__business_id", "work_date", "support_share", "status"):
            rows.append(Row(business_id, work_date, share, share if status == PayoutStatus.SENT else 0))
        self.rows = rows

    def _sum(self, field, business_id=None, start=None, end=None):
        return sum(getattr(r, field) for r in self.rows
                   if (business_id is None or r.business_id == business_id)
                   and (start is None or r.work_date >= start) and (end is None or r.work_date <= end))

    def due(self, business_id=None, start=None, end=None):
        return self._sum("due", business_id, start, end)

    def paid(self, business_id=None, start=None, end=None):
        return self._sum("paid", business_id, start, end)

    def week(self, week, business_id=None):
        """(due, paid) for the week starting on Saturday `week`."""
        end = week + datetime.timedelta(days=6)
        return self.due(business_id, week, end), self.paid(business_id, week, end)

    def month(self, month):
        """(due, paid) for the work dates of the month starting on `month` (its first day)."""
        end = (month + datetime.timedelta(days=32)).replace(day=1) - datetime.timedelta(days=1)
        return self.due(start=month, end=end), self.paid(start=month, end=end)

    def due_by_business(self):
        out = defaultdict(int)
        for r in self.rows:
            out[r.business_id] += r.due
        return out

    @property
    def budget_percent(self):
        budget = self.programme.support_budget
        return self.due() * 100 // budget if budget else 0


def for_programme(programme):
    """Support(programme) when Wathb pays it, else None (the ledger's own figures stay)."""
    return Support(programme) if payout.wathb_pays(programme) else None


def day_support(programme, day):
    """What a day of the day log carries for Wathb's support when Wathb pays: the daily share once the day is proven
    paid in any way fund.daily accepts, else None."""
    from fund.daily import CONFIRMING_PROOFS
    return programme.support_rate if day.proof_level in CONFIRMING_PROOFS else None


def not_received(programme):
    """Businesses that said a daily payment of this programme did not reach them."""
    from fund.models import DailyPayment
    from programmes.models import BusinessConfirmation
    return DailyPayment.objects.filter(programme=programme, business_status=BusinessConfirmation.NOT_RECEIVED).values(
        "business_id").distinct().count()


def attention_counts(programme, counts):
    """The institution API's «يحتاج انتباهك» numbers when Wathb pays: no statement waits for a payment from the
    institution, so unpaid lines and unconfirmed payments are 0."""
    return {"open_disputes": counts.open_dispute, "unpaid_lines": 0, "unconfirmed_payments": 0,
            "not_received": not_received(programme), "awaiting_ack": counts.awaiting_ack,
            "budget_percent": Support(programme).budget_percent}
