"""Which work opportunities are supported in a reserved week (programmes.services.programme_for asks first):
- only a business with a FUNDED seat in a RUNNING week (a member, or a week-only replacement);
- only on the week's work days (Friday off);
- only at the programme's reference wage, and with no more workers that day than the seat's capacity (counting its
  other supported opportunities that day). More workers or a higher wage go in a separate, unsupported opportunity.
A day that no reserved week concerns keeps the current rules (weeks that started before the setting was turned on).
The weeks of a programme cancelled before its start concern no day."""
from django.db.models import Q, Sum

from reserve import weeks
from reserve.models import ReserveWeek, SeatStatus, WeekStatus

NO = "NO"


def decide(business, day, job=None):
    """None when no reserved week concerns this day; otherwise the programme to link, or NO. Weeks created before the
    setting was turned off still decide their days."""
    from programmes.models import ProgrammeBusiness
    member_of = [m.programme_id for m in ProgrammeBusiness.objects.filter(business=business) if m.covers(day)]
    rows = ReserveWeek.objects.filter(first_day__lte=day, last_day__gte=day, programme__cancelled_on__isnull=True).filter(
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


def why_not(business, day, wage, workers, exclude_pk=None):
    """The same rules as decide(), said in Arabic for the business before it publishes and on the opportunity.
    None: no reserved week concerns the day, or the opportunity is supported. ("later", clause): it fits, and becomes
    supported once the business's seat is funded and the week runs (programmes.services.relink_open_jobs).
    ("no", clause): it will not be supported, and why."""
    from jobs.models import JobListing, JobListingStatus
    from programmes.models import ProgrammeBusiness
    from programmes.views import Fmt
    from yawmiyati.money import format_money
    ar = Fmt("ar")
    member_of = [m.programme_id for m in ProgrammeBusiness.objects.filter(business=business) if m.covers(day)]
    rows = list(ReserveWeek.objects.filter(first_day__lte=day, last_day__gte=day, programme__cancelled_on__isnull=True)
                .filter(Q(programme_id__in=member_of) | Q(seats__business=business)).distinct()
                .select_related("programme"))
    if not rows:
        return None
    first = None
    for week in rows:
        programme = week.programme
        seat = week.seats.filter(business=business).first()
        if day not in weeks.work_days(programme, week.week_start):
            clause = f"يوم {ar.date(day)} ليس من أيام العمل المدعومة"
        elif week.status == WeekStatus.RUNNING and (seat is None or seat.status != SeatStatus.FUNDED):
            clause = f"لا مقعد مموَّلًا لكم في أسبوع {ar.date(week.first_day)} المدعوم"
        elif week.status == WeekStatus.REQUESTED and (seat is None or seat.status not in (SeatStatus.INVITED,
                                                                                          SeatStatus.FUNDED)):
            clause = f"لا مقعد لكم في أسبوع {ar.date(week.first_day)} المدعوم"
        elif week.status not in (WeekStatus.RUNNING, WeekStatus.REQUESTED):
            clause = f"أسبوع {ar.date(week.first_day)} المدعوم لا يجري"
        elif wage != programme.reference_daily_wage:
            clause = f"أجرها {format_money(wage)} وأجر البرنامج المرجعي {format_money(programme.reference_daily_wage)}"
        else:
            others = JobListing.objects.filter(business=business, work_date=day, programme=programme) \
                .exclude(status__in=[JobListingStatus.CANCELLED, JobListingStatus.DRAFT]).exclude(pk=exclude_pk) \
                .aggregate(n=Sum("num_workers_needed"))["n"] or 0
            if others + workers > seat.capacity:
                clause = (f"عمالها مع فرصكم المدعومة الأخرى ذلك اليوم {ar.n(others + workers)} وسعة مقعدكم "
                          f"{ar.n(seat.capacity)}" if others else
                          f"عدد عمالها {ar.n(workers)} وسعة مقعدكم {ar.n(seat.capacity)}")
            elif week.status == WeekStatus.RUNNING:
                return None
            else:
                return ("later", f"تُدعم حين يُموَّل مقعدكم ويبدأ أسبوع {ar.date(week.first_day)}")
        first = first or clause
    return ("no", first)
