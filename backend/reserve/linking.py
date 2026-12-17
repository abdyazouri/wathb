"""Which work opportunities are supported in a reserved week (programmes.services.programme_for asks first):
- only a business with a FUNDED seat in a RUNNING week (a member, or a week-only replacement);
- only on the week's work days (Friday off);
- only at the programme's reference wage, and with no more workers that day than the seat's capacity (counting its
  other supported opportunities that day). More workers or a higher wage go in a separate, unsupported opportunity.
A day that no reserved week concerns keeps the current rules (weeks that started before the setting was turned on)."""
from django.db.models import Q, Sum

from reserve import weeks
from reserve.models import ReserveWeek, SeatStatus, WeekStatus

NO = "NO"


def decide(business, day, job=None):
    """None when no reserved week concerns this day; otherwise the programme to link, or NO. Weeks created before the
    setting was turned off still decide their days."""
    from programmes.models import ProgrammeBusiness
    member_of = [m.programme_id for m in ProgrammeBusiness.objects.filter(business=business) if m.covers(day)]
    rows = ReserveWeek.objects.filter(first_day__lte=day, last_day__gte=day).filter(
        Q(programme_id__in=member_of) | Q(seats__business=business)).distinct().select_related("programme")
    if not rows.exists():
        return None
    for week in rows:
        if week.status != WeekStatus.RUNNING or day not in weeks.work_days(week.programme, week.week_start):
            continue
        seat = week.seats.filter(business=business, status=SeatStatus.FUNDED).first()
        if seat is not None and fits(week, seat, job):
            return week.programme
    return NO


def fits(week, seat, job):
    """The reference wage, and the business's supported workers that day within the seat's capacity."""
    if job is None:
        return True
    from jobs.models import JobListing, JobListingStatus
    if job.wage_amount != week.programme.reference_daily_wage or job.num_workers_needed > seat.capacity:
        return False
    others = JobListing.objects.filter(business_id=seat.business_id, work_date=job.work_date, programme=week.programme) \
        .exclude(status__in=[JobListingStatus.CANCELLED, JobListingStatus.DRAFT]).exclude(pk=job.pk) \
        .aggregate(n=Sum("num_workers_needed"))["n"] or 0
    return others + job.num_workers_needed <= seat.capacity


def reserved_days(programmes):
    """{(programme id, date)} paid through the reserved balance (running or closed weeks): fund.daily leaves them."""
    out = set()
    for week in ReserveWeek.objects.filter(programme__in=programmes,
                                           status__in=[WeekStatus.RUNNING, WeekStatus.CLOSED]).select_related(
            "programme"):
        for d in weeks.work_days(week.programme, week.week_start):
            out.add((week.programme_id, d))
    return out
