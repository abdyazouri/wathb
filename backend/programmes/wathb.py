"""«وَثْب يدفع عنكم»: the money of a programme Wathb pays for the institution (programmes.payout.wathb_pays).

- The institution transfers the support budget to Wathb (ProgrammeMoney INCOMING; a carry from its previous programme,
  CARRY_IN, counts too). The programme runs only once the money received covers the budget (wathb_funded_on): no
  supported opportunity, no supported day before that day, and the end date stays as it is.
- Wathb pays each business-day from the programme's own balance (fund.daily): never above the budget, never above the
  money received less what went back. The balance never mixes with the fund or with another programme.
- Commitments: an opportunity is linked (supported) only if the money still covers it: paid + what the open
  business-days may still cost + this one ≤ the spend cap. Once the money is committed, supported opportunities
  pause until more arrives (a raised budget runs on the money received only).
- After the end (or a cancellation before the start): unconfirmed days without a dispute stay payable for 7 days (the
  admin can still confirm by phone), then close without support; days held by a dispute stay held until it is
  resolved. What is left goes back within 14 days, unless the institution asked in writing to keep it for its next
  programme (then it moves there with CARRY_OUT and CARRY_IN, or goes back later). Nothing ever moves to the fund.
"""
import datetime
from collections import defaultdict

from django.db.models import Sum
from django.utils import timezone

CLOSE_AFTER = datetime.timedelta(days=7)
RETURN_WITHIN = datetime.timedelta(days=14)
KEEP_REMINDER_AFTER = datetime.timedelta(days=60)


def last_day(programme):
    """The end date, or the cancellation day for a programme cancelled before its start."""
    return programme.cancelled_on or programme.end_date


def closes_on(programme):
    """After this day unconfirmed days without a dispute close without support."""
    return last_day(programme) + CLOSE_AFTER


def return_deadline(programme):
    return last_day(programme) + RETURN_WITHIN


def _sum(rows):
    return rows.aggregate(s=Sum("amount"))["s"] or 0


def money(programme):
    """{incoming, returned, carried_out, paid} in agorot: voided entries do not count."""
    from fund.models import DailyPayment
    from programmes.models import MoneyKind, ProgrammeMoney
    rows = ProgrammeMoney.objects.filter(programme=programme, voided_at__isnull=True)
    return {"incoming": _sum(rows.filter(kind__in=(MoneyKind.INCOMING, MoneyKind.CARRY_IN))),
            "returned": _sum(rows.filter(kind=MoneyKind.RETURN)),
            "carried_out": _sum(rows.filter(kind=MoneyKind.CARRY_OUT)),
            "paid": _sum(DailyPayment.objects.filter(programme=programme))}


def held_money(totals):
    """What Wathb holds for the programme now: received less what went back and what was paid."""
    return totals["incoming"] - totals["returned"] - totals["carried_out"] - totals["paid"]


def spend_cap(programme, totals=None):
    """The most the programme's payments may add up to: the budget, and the money received less what went back."""
    totals = totals or money(programme)
    return min(programme.support_budget, totals["incoming"] - totals["returned"] - totals["carried_out"])


def _expected(programme, today, extra_job=None):
    """{(business id, date): estimated amount} of the business-days not paid and not closed. Past days come from
    fund.daily (READY: its amount; HELD or WAITING: the workers who came, absent ones excluded; CLOSED: nothing);
    today's and later ones from the opportunities (the workers they ask for, or more if more took them). At most the
    business's daily capacity × the programme's rate."""
    from assignments.models import Assignment, AssignmentStatus
    from fund import daily
    from fund.models import DailyPayment, WorkerAbsence
    from jobs.models import JobListing, JobListingStatus
    out = {}
    for d in daily.business_days([programme], date_to=today - datetime.timedelta(days=1)):
        if d.state == daily.READY:
            out[(d.business.pk, d.date)] = d.amount
        elif d.state in (daily.HELD, daily.WAITING):
            came = sum(1 for w in d.workers if w.status != daily.ABSENT)
            capacity = d.business.capacity
            out[(d.business.pk, d.date)] = (min(came, capacity) if capacity else came) * programme.support_rate
    jobs = list(JobListing.objects.filter(programme=programme, work_date__gte=today).exclude(
        status__in=[JobListingStatus.CANCELLED, JobListingStatus.DRAFT]).select_related("business"))
    if extra_job is not None and extra_job.work_date >= today and all(j.pk != extra_job.pk for j in jobs):
        jobs.append(extra_job)
    taken = defaultdict(int)
    for job_id in (Assignment.objects.filter(job__in=[j for j in jobs if j.pk], status__in=[
            AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED])
            .exclude(pk__in=WorkerAbsence.objects.values("assignment_id")).values_list("job_id", flat=True)):
        taken[job_id] += 1
    workers, businesses = defaultdict(int), {}
    for job in jobs:
        key = (job.business_id, job.work_date)
        businesses[key] = job.business
        workers[key] += max(job.num_workers_needed, taken[job.pk])
    paid = set(DailyPayment.objects.filter(programme=programme, work_date__gte=today)
               .values_list("business_id", "work_date"))
    for key, n in workers.items():
        if key in paid:
            continue
        capacity = businesses[key].capacity
        out[key] = (min(n, capacity) if capacity else n) * programme.support_rate
    return out


def committed(programme, today=None, extra_job=None, totals=None):
    """Paid + what the open business-days may still cost (with extra_job as if linked)."""
    today = today or timezone.localdate()
    totals = totals or money(programme)
    return totals["paid"] + sum(_expected(programme, today, extra_job).values())


def can_link(programme, job, today=None):
    """A supported opportunity only if the programme is funded from on or before its day, and the money not yet
    committed covers it (fund.daily never pays above spend_cap)."""
    if programme.cancelled_on or programme.wathb_funded_on is None or job.work_date < programme.wathb_funded_on:
        return False
    totals = money(programme)
    return committed(programme, today, extra_job=job, totals=totals) <= spend_cap(programme, totals)


def returnable(programme, today=None):
    """What can go back now: the money held less what the open business-days may still cost."""
    today = today or timezone.localdate()
    totals = money(programme)
    return max(0, held_money(totals) - sum(_expected(programme, today).values()))


def refresh_funding(programme, actor=None, after_void=False):
    """After money in or a void: the programme is funded from the day the money received first covers the budget
    (businesses are told and their open opportunities relinked); new money after a pause relinks them too. Only a
    void (after_void) can unfund it, and only while nothing was paid: a budget raised later never unfunds it, the
    programme runs on the money received."""
    from fund.models import DailyPayment
    from programmes import services
    totals = money(programme)
    changed = False
    if programme.wathb_funded_on is None and totals["incoming"] >= programme.support_budget \
            and not programme.cancelled_on:
        programme.wathb_funded_on = timezone.localdate()
        programme.save(update_fields=["wathb_funded_on"])
        services.audit(actor, "wathb_programme_funded", "Programme", programme.pk, incoming=totals["incoming"],
                       budget=programme.support_budget)
        _tell_businesses(programme)
        changed = True
    elif after_void and programme.wathb_funded_on is not None and totals["incoming"] < programme.support_budget \
            and not DailyPayment.objects.filter(programme=programme).exists():
        programme.wathb_funded_on = None
        programme.save(update_fields=["wathb_funded_on"])
        services.audit(actor, "wathb_programme_unfunded", "Programme", programme.pk, incoming=totals["incoming"])
        changed = True
    for m in programme.memberships.select_related("business"):
        services.relink_open_jobs(m.business, actor, reason="wathb_money")
    return changed


def _tell_businesses(programme):
    from notifications.models import Notification, NotificationType
    for m in programme.memberships.select_related("business__user").filter(left_on__isnull=True):
        Notification.objects.create(
            recipient=m.business.user, notification_type=NotificationType.FUND_WEEK_ACTIVATED,
            title="برنامج مدعوم جاهز",
            body=(f"وصل تمويل «{programme.name}» من {programme.institution.name}. فرص العمل التي تنشرها في أيام "
                  "البرنامج صارت مدعومة، ويدفع وَثْب حصة المؤسسة يوميًا بعد أن يؤكد العمال استلام أجورهم."),
            related_model="Programme", related_id=str(programme.pk))
