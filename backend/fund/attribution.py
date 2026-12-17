"""Where each donation's money went (the donor portal).

Per category, the fund's daily support payments (fund.daily), and the support share of each wage Wathb sent from the
reserved balance (reserve.payouts: one worker-day each), consume the donations' credits first in, first out:
in the order the money reached the fund (transfer date, then donated_at, then id). Each donation gets: ILS credited
(net of the fee), ILS used, verified days funded (amount used ÷ the line's rate) and the weeks, programmes and
businesses it reached. The parts always add up: per category, the sum used over donations equals the payments
(anything a category paid beyond its credits is reported as unattributed, which normal operation never produces).

`attribute` is pure (plain values in, plain values out); `load` reads them from the database.
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass, field
from fractions import Fraction


@dataclass(frozen=True)
class Credit:
    donation_id: int
    category: str
    amount: int  # agorot, net of the fee
    received_on: datetime.date
    donated_at: datetime.datetime


@dataclass(frozen=True)
class Payment:
    payment_id: int
    category: str
    amount: int  # agorot
    rate: int  # agorot per verified day on the line
    recorded_at: datetime.datetime
    week_start: datetime.date
    programme_id: int
    business_id: int


@dataclass
class Part:
    payment_id: int
    amount: int
    days: Fraction
    week_start: datetime.date
    programme_id: int
    business_id: int


@dataclass
class DonationUse:
    donation_id: int
    category: str
    credited: int
    used: int = 0
    days: Fraction = Fraction(0)
    parts: list = field(default_factory=list)

    @property
    def days_funded(self):
        """One decimal, rounded half up."""
        return float(round(self.days * 10 + Fraction(1, 10**9)) / 10) if self.days else 0.0

    @property
    def weeks(self):
        return sorted({p.week_start for p in self.parts})

    @property
    def programme_ids(self):
        return sorted({p.programme_id for p in self.parts})

    @property
    def business_ids(self):
        return sorted({p.business_id for p in self.parts})

    @property
    def fully_used(self):
        return self.credited > 0 and self.used >= self.credited


def attribute(credits, payments):
    """{donation_id: DonationUse}, {category: unattributed agorot}."""
    uses = {c.donation_id: DonationUse(c.donation_id, c.category, c.amount) for c in credits}
    queues = defaultdict(list)
    for c in sorted(credits, key=lambda c: (c.received_on, c.donated_at, c.donation_id)):
        queues[c.category].append(c)
    unattributed = defaultdict(int)
    position = defaultdict(int)  # index of the first credit with money left, per category
    left = {c.donation_id: c.amount for c in credits}
    for p in sorted(payments, key=lambda p: (p.recorded_at, p.payment_id)):
        due = p.amount
        queue = queues[p.category]
        while due > 0 and position[p.category] < len(queue):
            credit = queue[position[p.category]]
            take = min(due, left[credit.donation_id])
            if take > 0:
                use = uses[credit.donation_id]
                use.used += take
                days = Fraction(take, p.rate) if p.rate else Fraction(0)
                use.days += days
                use.parts.append(Part(p.payment_id, take, days, p.week_start, p.programme_id, p.business_id))
                left[credit.donation_id] -= take
                due -= take
            if left[credit.donation_id] == 0:
                position[p.category] += 1
        if due > 0:
            unattributed[p.category] += due
    return uses, dict(unattributed)


def load():
    """The credits and the FUND programmes' payments from the database, attributed."""
    from fund.models import FEE_ACCOUNT, EntryKind, PoolEntry
    from programmes.models import FundingPath
    credits = []
    # A reversed direct donation nets to zero on its category and drops out.
    for e in PoolEntry.objects.filter(kind__in=[EntryKind.CREDIT, EntryKind.REVERSAL], donation__isnull=False).exclude(
            account=FEE_ACCOUNT).select_related("donation__transfer"):
        credits.append(Credit(e.donation_id, e.account, e.amount, e.donation.transfer.received_on,
                              e.donation.donated_at))
    # A donor's category change moves the credit (fund.donor): keep the latest net credit per donation.
    net = defaultdict(int)
    latest = {}
    for c in credits:
        net[(c.donation_id, c.category)] += c.amount
        latest[c.donation_id] = c
    credits = [Credit(d, cat, amount, latest[d].received_on, latest[d].donated_at)
               for (d, cat), amount in net.items() if amount > 0]
    from fund.models import DailyPayment
    from programmes.ledger import week_start
    payments = [Payment(p.pk, p.programme.category, p.amount, p.rate, p.recorded_at, week_start(p.work_date),
                        p.programme_id, p.business_id)
                for p in DailyPayment.objects.filter(programme__funding_path=FundingPath.FUND).select_related("programme")]
    from reserve.models import PayoutStatus, WagePayout
    for p in WagePayout.objects.filter(week__programme__funding_path=FundingPath.FUND, status=PayoutStatus.SENT,
                                       support_share__gt=0).select_related("week__programme", "seat"):
        sent = p.transfers.filter(failed_at__isnull=True).order_by("-pk").first()
        # Negative ids keep them apart from DailyPayment ids; the rate is the share, so each is one worker-day.
        payments.append(Payment(-p.pk, p.week.programme.category, p.support_share, p.support_share,
                                sent.sent_at if sent else p.created_at, week_start(p.work_date),
                                p.week.programme_id, p.seat.business_id))
    return attribute(credits, payments)
