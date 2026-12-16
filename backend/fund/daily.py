"""Daily support payments: Wathb pays each business its share day by day, once every worker it employed that day
under the programme has confirmed receiving the full wage. Wathb's wallet pays the business owner's support wallet;
the admin records the transfer reference. Two kinds of programme are paid this way (programmes.payout.daily_paid):
FUND programmes, from the fund's weekly reserve, and «وَثْب يدفع عنكم» programmes, from the programme's own balance
(programmes.wathb), never above it and never above the budget.

A business-day = one business, one operating date: in an activated week (FUND), or from the day the money received
covered the budget to the programme's last day (WATHB). Its workers: the assignments that day on
the business's jobs in the programme (accepted, active or completed). Each worker is:
- CONFIRMED: wage VERIFIED_PAID with proof WORKER_ACK, ADMIN_PHONE or DISPUTE_RESOLVED;
- ABSENT: marked absent by the admin on the business's word (not counted, does not block the day);
- DISPUTED: an open dispute on this assignment;
- AWAITING_WORKER: the business declared the wage, the worker has not confirmed it;
- NOT_DECLARED: the business has not declared the wage paid.
States: PAID; HELD («موقوف لشكوى») while any wage dispute is open on any assignment of the business; READY when every
worker is confirmed or absent and at least one is confirmed; otherwise WAITING. Share = support per day × confirmed
workers, at most the business's daily capacity. The evening of the day, the unconfirmed are reminded (worker or
business; by SMS too when SMS_WAGE_REMINDERS_ENABLED); from the end of the next day the admin sees «اتصل بالعامل»
with the worker's name and phone, and the admin's phone confirmation (ADMIN_PHONE) counts.
"""
import datetime
from collections import defaultdict
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from fund import services
from fund.models import DailyPayment, DailyReminder, ProgrammeWeek, WorkerAbsence

GAZA = ZoneInfo("Asia/Gaza")
CONFIRMING_PROOFS = ("WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED")
CONFIRMED, ABSENT, DISPUTED, AWAITING_WORKER, NOT_DECLARED = (
    "CONFIRMED", "ABSENT", "DISPUTED", "AWAITING_WORKER", "NOT_DECLARED")
READY, WAITING, HELD, PAID = "READY", "WAITING", "HELD", "PAID"
# WATHB only: a day still waiting 7 days after the programme's last day (and no dispute) closes without support.
CLOSED = "CLOSED"
REMINDER_HOUR = 18  # «that evening», Gaza time
WORKER_LABELS = {CONFIRMED: "أكّد الاستلام", ABSENT: "غائب", DISPUTED: "اعتراض مفتوح",
                 AWAITING_WORKER: "بانتظار تأكيده", NOT_DECLARED: "لم تسجّل المنشأة الدفع"}


class DailyError(Exception):
    pass


@dataclass
class Worker:
    assignment_id: object
    worker_id: object
    name: str
    phone: str
    status: str
    call: bool = False


@dataclass
class BusinessDay:
    programme: object
    business: object
    date: datetime.date
    workers: list = field(default_factory=list)
    held: bool = False
    payment: object = None
    closed: bool = False  # WATHB: past programmes.wathb.closes_on

    @property
    def key(self):
        return f"{self.programme.pk}-{self.business.pk}-{self.date:%Y%m%d}"

    @property
    def confirmed(self):
        return sum(1 for w in self.workers if w.status == CONFIRMED)

    @property
    def counted(self):
        capacity = self.business.capacity
        return min(self.confirmed, capacity) if capacity else self.confirmed

    @property
    def rate(self):
        return self.programme.support_rate

    @property
    def amount(self):
        return self.payment.amount if self.payment else self.rate * self.counted

    @property
    def blocking(self):
        return [w for w in self.workers if w.status not in (CONFIRMED, ABSENT)]

    @property
    def state(self):
        if self.payment is not None:
            return PAID
        if self.held:
            return HELD
        if not self.blocking and self.confirmed > 0:
            return READY
        return CLOSED if self.closed else WAITING


def _worker_status(task, absent_ids, disputed_ids):
    if task.pk in absent_ids:
        return ABSENT
    if task.pk in disputed_ids:
        return DISPUTED
    wage = getattr(task, "wage_obligation", None)
    if wage is not None and wage.status == "VERIFIED_PAID" and wage.proof_level in CONFIRMING_PROOFS:
        return CONFIRMED
    if wage is not None and wage.status == "DISPUTED":
        return DISPUTED
    if wage is not None and wage.status == "AWAITING_ACK":
        return AWAITING_WORKER
    return NOT_DECLARED


def operating_day(programme, day):
    """The first operating_days_per_week days from Saturday: the days the week's reserve covers."""
    from programmes.ledger import week_start
    return (day - week_start(day)).days < programme.operating_days_per_week


def week_reserve(programme, week):
    """What the pool reserved for the week (the Wednesday reserve and any later one)."""
    from fund.models import EntryKind, PoolEntry
    reserved = PoolEntry.objects.filter(programme_week__programme=programme, programme_week__week_start=week,
                                        kind=EntryKind.RESERVE).aggregate(s=Sum("amount"))["s"] or 0
    return -reserved


def week_paid(programme, week):
    end = week + datetime.timedelta(days=6)
    return DailyPayment.objects.filter(programme=programme, work_date__gte=week, work_date__lte=end).aggregate(
        s=Sum("amount"))["s"] or 0


def over_reserve(day):
    """A ready day whose payment would take the week's daily payments above the week's reserve (FUND), or the
    programme's payments above its spend cap: the budget and the money received less what went back (WATHB)."""
    from programmes import payout, wathb
    from programmes.ledger import week_start
    if day.state != READY:
        return False
    if payout.wathb_pays(day.programme):
        totals = wathb.money(day.programme)
        return totals["paid"] + day.amount > wathb.spend_cap(day.programme, totals)
    week = week_start(day.date)
    return week_paid(day.programme, week) + day.amount > week_reserve(day.programme, week)


def blocked_reason(day):
    if not over_reserve(day):
        return None
    from programmes import payout
    return "يتجاوز رصيد البرنامج" if payout.wathb_pays(day.programme) else "يتجاوز المبلغ المحجوز لهذا الأسبوع"


def call_due(day, now=None):
    """From the end of the next day (Gaza time), an unconfirmed worker gets «اتصل بالعامل»."""
    local = (now or timezone.now()).astimezone(GAZA)
    return local.date() >= day + datetime.timedelta(days=2)


def business_days(programmes=None, date_from=None, date_to=None, now=None):
    """The business-days of daily-paid programmes (FUND in activated weeks, WATHB from the day it was funded to its
    last day), oldest first."""
    from assignments.models import Assignment, AssignmentStatus
    from disputes.models import Dispute, DisputeStatus
    from programmes import payout, wathb
    from programmes.ledger import week_start
    from programmes.models import Programme
    if programmes is None:
        programmes = Programme.objects.filter(payout.daily_paid_q())
    programmes = list(programmes)
    today = (now or timezone.now()).astimezone(GAZA).date()
    weeks = defaultdict(set)
    for programme_id, start in ProgrammeWeek.objects.filter(programme__in=programmes).values_list(
            "programme_id", "week_start"):
        weeks[programme_id].add(start)
    tasks = Assignment.objects.filter(
        job__programme__in=programmes,
        status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED],
    ).select_related("job__business", "job__programme", "wage_obligation", "worker__worker_profile")
    if date_from:
        tasks = tasks.filter(job__work_date__gte=date_from)
    if date_to:
        tasks = tasks.filter(job__work_date__lte=date_to)
    def covered(programme, day):
        if payout.wathb_pays(programme):
            return programme.wathb_funded_on is not None and programme.wathb_funded_on <= day <= wathb.last_day(programme)
        return week_start(day) in weeks[programme.pk]

    from reserve.linking import reserved_days
    reserved = reserved_days(programmes)  # paid through the reserved balance (reserve.payouts), not here
    tasks = [t for t in tasks if covered(t.job.programme, t.job.work_date)
             and operating_day(t.job.programme, t.job.work_date)
             and (t.job.programme_id, t.job.work_date) not in reserved]
    ids = [t.pk for t in tasks]
    absent_ids = set(WorkerAbsence.objects.filter(assignment_id__in=ids).values_list("assignment_id", flat=True))
    open_statuses = [DisputeStatus.OPEN, DisputeStatus.IN_REVIEW]
    disputed_ids = set(Dispute.objects.filter(assignment_id__in=ids, status__in=open_statuses)
                       .values_list("assignment_id", flat=True))
    business_ids = {t.job.business_id for t in tasks}
    held_businesses = set(Dispute.objects.filter(assignment__job__business_id__in=business_ids, status__in=open_statuses)
                          .values_list("assignment__job__business_id", flat=True))
    payments = {(p.programme_id, p.business_id, p.work_date): p for p in DailyPayment.objects.filter(
        programme__in=programmes, business_id__in=business_ids)}
    days = {}
    for t in tasks:
        key = (t.job.programme_id, t.job.business_id, t.job.work_date)
        if key not in days:
            days[key] = BusinessDay(t.job.programme, t.job.business, t.job.work_date,
                                    held=t.job.business_id in held_businesses, payment=payments.get(key),
                                    closed=payout.wathb_pays(t.job.programme)
                                    and today > wathb.closes_on(t.job.programme))
        status = _worker_status(t, absent_ids, disputed_ids)
        profile = getattr(t.worker, "worker_profile", None)
        days[key].workers.append(Worker(t.pk, t.worker_id, getattr(profile, "full_name", "") or "", t.worker.phone,
                                        status, call=status in (AWAITING_WORKER, NOT_DECLARED)
                                        and call_due(t.job.work_date, now)))
    return sorted(days.values(), key=lambda d: (d.date, d.business.legal_name))


def business_day(programme, business, date):
    found = [d for d in business_days([programme], date, date) if d.business.pk == business.pk]
    return found[0] if found else None


# ── totals (summary, settlement, attribution) ───────────────────────────────────

def week_due(programme, week):
    """What the fund owes for a week: its paid and ready business-days, and the support share of the wages Wathb
    pays from the reserved balance (reserve.payouts: queued, held or sent)."""
    from reserve import support
    end = week + datetime.timedelta(days=6)
    return sum(d.amount for d in business_days([programme], week, end) if d.state in (READY, PAID)) + \
        support.taken_between(programme, week, end)


def totals(programme):
    from reserve import support
    days = business_days([programme])
    paid = DailyPayment.objects.filter(programme=programme).aggregate(s=Sum("amount"))["s"] or 0
    taken = support.taken_between(programme, datetime.date.min, datetime.date.max)
    return {"due": sum(d.amount for d in days if d.state in (READY, PAID)) + taken,
            "paid": paid + support.sent_between(programme)}


# ── actions ─────────────────────────────────────────────────────────────────────

@transaction.atomic
def record_payment(programme, business, date, reference, actor):
    """Records the transfer for a READY business-day (its amount, never more) and tells the business. The programme
    row is locked first, so two payments at once can never take it above its reserve or balance."""
    from notifications.models import Notification, NotificationType
    from programmes import payout
    from programmes.models import Programme
    from programmes.views import Fmt
    from yawmiyati.money import format_money
    reference = (reference or "").strip()
    if not reference:
        raise DailyError("reference_required")
    programme = Programme.objects.select_for_update().select_related("institution").get(pk=programme.pk)
    day = business_day(programme, business, date)
    if day is None:
        raise DailyError("no_day")
    if day.state == PAID:
        raise DailyError("already_paid")
    if day.state != READY:
        raise DailyError("not_ready")
    if over_reserve(day):
        raise DailyError("over_reserve")
    try:
        with transaction.atomic():
            payment = DailyPayment.objects.create(
                programme=programme, business=business, work_date=date, confirmed_workers=day.counted, rate=day.rate,
                amount=day.amount, reference=reference[:100], recorded_by=actor)
    except IntegrityError:
        raise DailyError("already_paid")
    wathb_pays = payout.wathb_pays(programme)
    services.audit(actor, "fund_daily_payment_recorded", "DailyPayment", payment.pk, programme_id=programme.pk,
                   business_id=business.pk, work_date=str(date), amount=payment.amount,
                   confirmed_workers=payment.confirmed_workers, payer="WATHB" if wathb_pays else "FUND")
    body = f"وصلتكم حصة الدعم عن يوم {Fmt('ar').date(date)}: {format_money(payment.amount)}"
    if wathb_pays:
        body = (f"وصلتكم حصة الدعم من {programme.institution.name} عن يوم {Fmt('ar').date(date)}: "
                f"{format_money(payment.amount)}، دفعها وَثْب عنها.")
    Notification.objects.create(
        recipient=business.user, notification_type=NotificationType.DAILY_SUPPORT_PAID,
        title="حصة دعم يومية", body=body, related_model="Programme", related_id=str(programme.pk))
    return payment


@transaction.atomic
def mark_absent(assignment, actor):
    """On the business's word: the worker is not counted and does not block the day. He is told, and may dispute."""
    from notifications.models import Notification, NotificationType
    from programmes.views import Fmt
    from programmes import payout
    if not hasattr(assignment.job, "programme") or assignment.job.programme is None \
            or not payout.daily_paid(assignment.job.programme):
        raise DailyError("not_fund")
    if DailyPayment.objects.filter(programme=assignment.job.programme, business=assignment.job.business,
                                   work_date=assignment.job.work_date).exists():
        raise DailyError("already_paid")
    absence, created = WorkerAbsence.objects.get_or_create(assignment=assignment, defaults={"marked_by": actor})
    if not created:
        raise DailyError("already_absent")
    services.audit(actor, "fund_worker_marked_absent", "Assignment", assignment.pk,
                   programme_id=assignment.job.programme_id, business_id=assignment.job.business_id,
                   work_date=str(assignment.job.work_date))
    Notification.objects.create(
        recipient=assignment.worker, notification_type=NotificationType.WORKER_ABSENCE, title="تسجيل غياب",
        body=(f"سجّلت {assignment.job.business.legal_name} غيابك عن يوم {Fmt('ar').date(assignment.job.work_date)}. "
              "إن لم يكن ذلك صحيحًا، قدّم اعتراضًا من التطبيق."),
        related_model="Assignment", related_id=str(assignment.pk))
    return absence


def send_reminders(now=None):
    """The evening of a business-day (18:00 Gaza and later), once per worker: a reminder to the worker whose wage
    awaits his confirmation, and to the business for each worker it has not declared paid."""
    from notifications.models import Notification, NotificationType
    from programmes.views import Fmt
    local = (now or timezone.now()).astimezone(GAZA)
    latest = local.date() if local.hour >= REMINDER_HOUR else local.date() - datetime.timedelta(days=1)
    sent = 0
    for day in business_days(date_to=latest, now=now):
        if day.state in (PAID, HELD):
            continue
        when = Fmt("ar").date(day.date)
        for w in day.workers:
            if w.status == AWAITING_WORKER:
                kind, recipient = "WORKER", None
                body = f"أكّد استلام أجرك عن يوم {when} في {day.business.legal_name}."
                kind_type = NotificationType.WAGE_REMINDER_1D
            elif w.status == NOT_DECLARED:
                kind, recipient = "BUSINESS", day.business.user
                body = f"سجّل دفع أجر {w.name or 'العامل'} عن يوم {when}، ليصلكم الدعم."
                kind_type = NotificationType.WAGE_UNPAID_1D
            else:
                continue
            try:
                with transaction.atomic():
                    DailyReminder.objects.create(assignment_id=w.assignment_id, kind=kind)
            except IntegrityError:
                continue
            from accounts.models import User
            recipient = recipient or User.objects.get(pk=w.worker_id)
            Notification.objects.create(
                recipient=recipient, notification_type=kind_type,
                title="تذكير", body=body, related_model="Assignment", related_id=str(w.assignment_id))
            if settings.SMS_WAGE_REMINDERS_ENABLED:
                _queue_sms(day, w, kind, recipient)
            sent += 1
    return sent


def worker_sms_key(day, worker_id):
    return f"wage-worker:{day.key}:{worker_id}"


def _queue_sms(day, worker, kind, recipient):
    """The same reminder by SMS (sms.outbox sends it): once per worker per business-day to the worker, once per
    business-day to the business (one SMS for all its undeclared workers)."""
    import sms
    from sms import texts
    from sms.models import SmsPurpose
    if kind == "WORKER":
        sms.queue(recipient.phone, SmsPurpose.WAGE_REMINDER_WORKER, texts.wage_worker(day.date),
                  worker_sms_key(day, worker.worker_id), user=recipient)
    else:
        sms.queue(recipient.phone, SmsPurpose.WAGE_REMINDER_BUSINESS, texts.wage_business(day.date),
                  f"wage-business:{day.key}", user=recipient)


def worker_sms(days):
    """{(day key, worker id): SmsMessage} of the workers' reminder SMS, in one query."""
    from sms.models import SmsMessage
    keys = {worker_sms_key(d, w.worker_id): (d.key, w.worker_id) for d in days for w in d.workers}
    return {keys[m.dedupe_key]: m for m in SmsMessage.objects.filter(dedupe_key__in=list(keys))}


# ── the business's side («دفعات الدعم») ──────────────────────────────────────────

def business_support_days(business, now=None):
    """The business's own days in daily-paid programmes (the fund's activated weeks, and WATHB), newest first."""
    from programmes import payout
    from programmes.models import Programme
    programmes = Programme.objects.filter(payout.daily_paid_q(), memberships__business=business).distinct()
    days = [d for d in business_days(programmes, now=now) if d.business.pk == business.pk]
    return sorted(days, key=lambda d: (d.date, d.programme.pk), reverse=True)


@transaction.atomic
def respond_to_payment(payment, business_user, received, ip=None):
    """The business confirms a paid day or says «لم يصلني» (once). «لم يصلني» tells the admins."""
    from accounts.models import Role, User
    from notifications.models import Notification, NotificationType
    from programmes.models import BusinessConfirmation
    from programmes.views import Fmt
    payment = DailyPayment.objects.select_for_update().select_related("programme", "business").get(pk=payment.pk)
    if payment.business_status != BusinessConfirmation.PENDING:
        raise DailyError("already_answered")
    payment.business_status = BusinessConfirmation.CONFIRMED if received else BusinessConfirmation.NOT_RECEIVED
    payment.business_responded_at = timezone.now()
    payment.business_responded_by = business_user
    payment.save(update_fields=["business_status", "business_responded_at", "business_responded_by"])
    services.audit(business_user, "daily_support_confirmed" if received else "daily_support_not_received",
                   "DailyPayment", payment.pk, ip=ip, programme_id=payment.programme_id,
                   work_date=str(payment.work_date), amount=payment.amount)
    if not received:
        for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
            Notification.objects.create(
                recipient=admin, notification_type=NotificationType.DAILY_SUPPORT_NOT_RECEIVED,
                title="حصة يومية لم تصل",
                body=(f"قالت {payment.business.legal_name} إن حصة الدعم عن يوم {Fmt('ar').date(payment.work_date)} "
                      f"في {payment.programme.name} لم تصلها. راجع التحويل في «الدفع اليومي»."),
                related_model="Programme", related_id=str(payment.programme_id))
    return payment
