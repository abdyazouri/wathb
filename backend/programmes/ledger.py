"""What an institution programme owes: days, weeks, statements, freezing and adjustments.

- A day is a task (Assignment) of a supported opportunity (JobListing.programme) that was accepted and is
  not cancelled, with a work date up to today. Its wage comes from the terms frozen at acceptance.
- Verified day: its wage is VERIFIED_PAID with proof WORKER_ACK (the worker confirmed it themselves).
  Other proof: VERIFIED_PAID proven otherwise (admin phone call, a resolved dispute, ...), shown apart and
  never counted automatically. Pending: every other day.
- Weeks run Saturday to Friday (Gaza time); a day belongs to the week of its work date.
- Due per business per week = verified days (after the weekly cap, if any) × min(share, cap per day). The weekly
  cap is the business's own (ProgrammeBusiness.weekly_cap = capacity × operating days) when set, otherwise
  the programme-wide one. A cap changed after the start counts from the next week only (ProgrammeCapChange): each
  week uses the cap in force for it, so days already worked are never recounted under a new cap.
- A line is live until finance records a payment; then it is frozen (StatementLine). Days of that week
  verified later go, as an adjustment, onto the business's next open week.
All amounts are integers in agorot.
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass, field

from django.db import IntegrityError, transaction
from django.utils import timezone

from programmes.models import (
    BusinessConfirmation, EligibleWorker, ProgrammeBusiness, ProgrammeCapChange, StatementAdjustment, StatementLine,
    SupportPayment, WeeklyStatement,
)

SATURDAY = 5

VERIFIED = "VERIFIED"
OTHER_PROOF = "OTHER_PROOF"
PENDING = "PENDING"

# Why a day is pending.
AWAITING_ACK = "AWAITING_ACK"
OPEN_DISPUTE = "OPEN_DISPUTE"
NOT_FINISHED = "NOT_FINISHED"

# Line states on the weekly statements.
AWAITING_PAYMENT = "AWAITING_PAYMENT"
NOTHING_DUE = "NOTHING_DUE"


def week_start(day):
    return day - datetime.timedelta(days=(day.weekday() - SATURDAY) % 7)


def programme_weeks(programme):
    first, last = week_start(programme.start_date), week_start(programme.end_date)
    weeks, current = [], first
    while current <= last:
        weeks.append(current)
        current += datetime.timedelta(days=7)
    return weeks


def week_number(programme, start):
    return (start - week_start(programme.start_date)).days // 7 + 1


def current_week(programme, today=None):
    today = today or timezone.localdate()
    weeks = programme_weeks(programme)
    clamped = min(max(today, programme.start_date), programme.end_date)
    start = week_start(clamped)
    return start if start in weeks else weeks[-1]


@dataclass
class Day:
    assignment_id: object
    work_date: datetime.date
    week: datetime.date
    business_id: int
    business_name: str
    worker_id: object
    wage: int
    kind: str
    proof_level: str = ""
    pending_reason: str = ""


def _open_dispute_assignments(assignment_ids):
    from disputes.models import Dispute, DisputeStatus
    return set(Dispute.objects.filter(assignment_id__in=assignment_ids,
                                      status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW])
               .values_list("assignment_id", flat=True))


def days(programme, today=None):
    """Every day of the programme, oldest first."""
    from assignments.models import Assignment, AssignmentStatus
    today = today or timezone.localdate()
    rows = Assignment.objects.filter(
        job__programme=programme, job__work_date__lte=today,
        status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED],
    )
    from placements.services import enabled as placements_enabled
    if not placements_enabled():  # the setting off: a generated placement day is nowhere (docs/PLACEMENTS.md, section 12)
        rows = rows.filter(job__placement_seat__isnull=True)
    tasks = list(rows.select_related("job__business", "wage_obligation").order_by("job__work_date", "offered_at"))
    if programme.funding_path == "FUND":  # the fund supports only the weeks its check activated
        from fund.models import ProgrammeWeek
        active = set(ProgrammeWeek.objects.filter(programme=programme).values_list("week_start", flat=True))
        tasks = [t for t in tasks if week_start(t.job.work_date) in active]
    disputed = _open_dispute_assignments([t.pk for t in tasks])
    result = []
    for task in tasks:
        wage = getattr(task, "wage_obligation", None)
        amount = int((task.terms_snapshot or {}).get("wage_amount") or (wage.amount if wage else task.job.wage_amount))
        kind, reason, proof = PENDING, "", ""
        if wage is not None and wage.status == "VERIFIED_PAID":
            proof = wage.proof_level or "UNKNOWN"
            kind = VERIFIED if proof == "WORKER_ACK" else OTHER_PROOF
        elif task.pk in disputed or (wage is not None and wage.status == "DISPUTED"):
            reason = OPEN_DISPUTE
        elif wage is not None and wage.status == "AWAITING_ACK":
            reason = AWAITING_ACK
        else:
            reason = NOT_FINISHED
        result.append(Day(task.pk, task.job.work_date, week_start(task.job.work_date), task.job.business_id,
                          task.job.business.legal_name, task.worker_id, amount, kind, proof, reason))
    return result


@dataclass
class Counts:
    verified: int = 0
    other_proof: int = 0
    pending: int = 0
    awaiting_ack: int = 0
    open_dispute: int = 0
    wages_paid: int = 0  # agorot, every VERIFIED_PAID day
    other_by_proof: dict = field(default_factory=lambda: defaultdict(int))

    def add(self, day):
        if day.kind == VERIFIED:
            self.verified += 1
            self.wages_paid += day.wage
        elif day.kind == OTHER_PROOF:
            self.other_proof += 1
            self.wages_paid += day.wage
            self.other_by_proof[day.proof_level] += 1
        else:
            self.pending += 1
            if day.pending_reason == AWAITING_ACK:
                self.awaiting_ack += 1
            elif day.pending_reason == OPEN_DISPUTE:
                self.open_dispute += 1

    @property
    def total(self):
        return self.verified + self.other_proof + self.pending


def count(day_list):
    c = Counts()
    for d in day_list:
        c.add(d)
    return c


# ── weekly statements ───────────────────────────────────────────────────────────

@dataclass
class Line:
    programme_id: int
    week: datetime.date
    business_id: int
    business_name: str
    verified_raw: int
    verified_days: int  # after the weekly cap (frozen value once paid)
    other_proof_days: int
    pending_days: int
    adjustment_days: int
    adjustment_amount: int
    rate: int
    amount_due: int
    frozen: object = None  # StatementLine
    payment: object = None  # SupportPayment
    adjustment_sources: list = field(default_factory=list)  # [(StatementLine, days)]

    @property
    def status(self):
        if self.payment is not None:
            return self.payment.business_status
        return AWAITING_PAYMENT if self.amount_due > 0 else NOTHING_DUE


class Ledger:
    """All weeks of one programme, computed once per request."""

    def __init__(self, programme, today=None):
        self.programme = programme
        self.today = today or timezone.localdate()
        self.days = days(programme, self.today)
        self.weeks = programme_weeks(programme)
        self.rate = programme.support_rate
        self.cap = programme.weekly_days_cap_per_business
        self.business_caps = dict(ProgrammeBusiness.objects.filter(programme=programme, weekly_cap__isnull=False)
                                  .values_list("business_id", "weekly_cap"))
        self.cap_changes = list(ProgrammeCapChange.objects.filter(programme=programme))
        self._build()

    @staticmethod
    def _in_force(rows, week):
        """The cap of the last change that counts in this week (the earliest one for an earlier week)."""
        counting = [r for r in rows if r.effective_from <= week]
        return (counting[-1] if counting else rows[0]).cap

    def cap_for(self, business_id, week):
        """The weekly cap that counts for this business in this week: its own, else the programme-wide one, each as
        it was in force for the week (ProgrammeCapChange), or as set now when it never changed after the start."""
        own_rows = [c for c in self.cap_changes if c.business_id == business_id]
        own = self._in_force(own_rows, week) if own_rows else self.business_caps.get(business_id)
        if own is not None:
            return own
        wide_rows = [c for c in self.cap_changes if c.business_id is None]
        return self._in_force(wide_rows, week) if wide_rows else self.cap

    def _capped(self, n, business_id, week):
        cap = self.cap_for(business_id, week)
        return min(n, cap) if cap is not None else n

    def _build(self):
        by_key = defaultdict(list)
        for d in self.days:
            by_key[(d.week, d.business_id)].append(d)
        names = {d.business_id: d.business_name for d in self.days}
        memberships = list(ProgrammeBusiness.objects.filter(programme=self.programme).select_related("business"))
        for m in memberships:
            names.setdefault(m.business_id, m.business.legal_name)
        self.business_names = names
        frozen = {(l.statement.week_start, l.business_id): l for l in StatementLine.objects.filter(
            statement__programme=self.programme).select_related("statement", "payment")
            .prefetch_related("adjustments_out")}

        self.lines = {}
        for week in self.weeks:
            for business_id in sorted(names, key=lambda b: names[b]):
                if not self._business_in_week(memberships, business_id, week) and (week, business_id) not in by_key:
                    continue
                c = count(by_key.get((week, business_id), []))
                stored = frozen.get((week, business_id))
                if stored is not None:
                    line = Line(self.programme.pk, week, business_id, names[business_id], c.verified,
                                stored.verified_days, stored.other_proof_days, stored.pending_days,
                                stored.adjustment_days, stored.amount_due - stored.verified_days * stored.rate,
                                stored.rate, stored.amount_due, frozen=stored,
                                payment=getattr(stored, "payment", None))
                else:
                    capped = self._capped(c.verified, business_id, week)
                    line = Line(self.programme.pk, week, business_id, names[business_id], c.verified, capped,
                                c.other_proof, c.pending, 0, 0, self.rate, capped * self.rate)
                self.lines[(week, business_id)] = line

        # Days of a frozen week verified after its payment: onto the business's next open week.
        self.unplaced = []  # (frozen line, days) with no open week left
        for (week, business_id), line in sorted(self.lines.items()):
            if line.frozen is None:
                continue
            settled = line.frozen.verified_days + sum(a.days for a in line.frozen.adjustments_out.all())
            late = self._capped(line.verified_raw, business_id, week) - settled
            if late <= 0:
                continue
            target = next((self.lines[(w, business_id)] for w in self.weeks
                           if w > week and (w, business_id) in self.lines and self.lines[(w, business_id)].frozen is None),
                          None)
            if target is None:
                self.unplaced.append((line, late))
                continue
            target.adjustment_days += late
            target.adjustment_amount += late * self.rate
            target.amount_due += late * self.rate
            target.adjustment_sources.append((line.frozen, late))

    @staticmethod
    def _business_in_week(memberships, business_id, week):
        week_end = week + datetime.timedelta(days=6)
        return any(m.business_id == business_id and m.first_day <= week_end and week <= m.last_day
                   for m in memberships)

    def week_lines(self, week):
        return [line for (w, _), line in self.lines.items() if w == week]

    def line(self, week, business_id):
        return self.lines.get((week, business_id))

    @property
    def total_due(self):
        return sum(line.amount_due for line in self.lines.values())

    @property
    def total_paid(self):
        return sum(line.payment.amount for line in self.lines.values() if line.payment is not None)

    @property
    def budget_used(self):
        """Committed support: every line's amount due (frozen or live), with adjustments."""
        return self.total_due

    @property
    def budget_percent(self):
        budget = self.programme.support_budget
        return (self.budget_used * 100 // budget) if budget else 0


# ── recording a payment (finance) ────────────────────────────────────────────────

class PaymentError(Exception):
    pass


def record_payment(programme, week, business_id, reference, actor, ip=None):
    """Freezes the line (days and amount) and records the payment for exactly its amount due. Never for a programme
    Wathb pays (fund.daily pays it day by day)."""
    from programmes import payout
    from programmes.services import audit
    if not payout.payer_is_institution(programme):
        raise PaymentError("wathb_pays")
    reference = (reference or "").strip()
    if not reference:
        raise PaymentError("reference_required")
    with transaction.atomic():
        # One payment at a time per programme, so a line and its adjustments are frozen once.
        type(programme).objects.select_for_update().get(pk=programme.pk)
        ledger = Ledger(programme)
        line = ledger.line(week, business_id)
        if line is None:
            raise PaymentError("no_line")
        if line.frozen is not None:
            raise PaymentError("already_paid")
        if line.amount_due <= 0:
            raise PaymentError("nothing_due")
        statement, _ = WeeklyStatement.objects.get_or_create(programme=programme, week_start=week)
        try:
            with transaction.atomic():
                stored = StatementLine.objects.create(
                    statement=statement, business_id=business_id, verified_days=line.verified_days,
                    other_proof_days=line.other_proof_days, pending_days=line.pending_days,
                    adjustment_days=line.adjustment_days, rate=line.rate, amount_due=line.amount_due,
                    frozen_at=timezone.now())
        except IntegrityError:
            raise PaymentError("already_paid")
        for source, n in line.adjustment_sources:
            StatementAdjustment.objects.create(source_line=source, target_line=stored, days=n, amount=n * line.rate)
        payment = SupportPayment.objects.create(line=stored, amount=line.amount_due, reference=reference[:200],
                                                recorded_by=actor)
        audit(actor, "org_payment_recorded", "SupportPayment", payment.pk, ip=ip, programme_id=programme.pk,
              week_start=str(week), business_id=business_id, amount=payment.amount,
              verified_days=stored.verified_days, adjustment_days=stored.adjustment_days)
        _notify_business(programme, payment, week)
    return payment


def _notify_business(programme, payment, week):
    from yawmiyati.money import format_amount, to_arabic_indic
    from notifications.models import Notification, NotificationType
    amount = format_amount(payment.amount, arabic=True)
    Notification.objects.create(
        recipient=payment.line.business.user, notification_type=NotificationType.SUPPORT_PAYMENT_RECORDED,
        title="دفعة دعم",
        body=(f"سجّلت {programme.institution.name} دفعة دعم بقيمة {amount} شيكل عن الأسبوع "
              f"{to_arabic_indic(week_number(programme, week))}. أكّد استلامها."),
        related_model="SupportPayment", related_id=str(payment.pk))


def respond_to_payment(payment, business_user, received, ip=None):
    """The business confirms the support payment or says it did not receive it (an item for the admin)."""
    from programmes.services import audit
    with transaction.atomic():
        payment = SupportPayment.objects.select_for_update().get(pk=payment.pk)
        if payment.business_status != BusinessConfirmation.PENDING:
            raise PaymentError("already_answered")
        payment.business_status = BusinessConfirmation.CONFIRMED if received else BusinessConfirmation.NOT_RECEIVED
        payment.business_responded_at = timezone.now()
        payment.business_responded_by = business_user
        payment.save(update_fields=["business_status", "business_responded_at", "business_responded_by"])
        audit(business_user, "support_payment_confirmed" if received else "support_payment_not_received",
              "SupportPayment", payment.pk, ip=ip, programme_id=payment.line.statement.programme_id,
              amount=payment.amount)
    return payment


def eligible_stats(programme, day_list):
    """How many listed workers worked, and the fewest and most days among those who did."""
    listed = EligibleWorker.objects.filter(programme=programme, via_task=False)
    per_worker = defaultdict(int)
    for d in day_list:
        per_worker[d.worker_id] += 1
    worked = [n for n in per_worker.values()]
    return {"listed": listed.count(), "registered": listed.filter(worker__isnull=False).count(),
            "worked": len(worked), "min_days": min(worked) if worked else 0, "max_days": max(worked) if worked else 0}
