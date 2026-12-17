"""Shared fixtures for the reserved wage balance tests: a programme with a reference wage of 50 ₪ and support of
20 ₪ a day (business share 30 ₪), businesses of capacity 2, and the setting on."""
import datetime

from django.utils import timezone

from accounts.models import Role, User
from programmes import services as programme_services
from programmes.models import Institution, InstitutionKind
from programmes.tests.helpers import make_business, make_programme, make_worker

DAY = datetime.timedelta(days=1)
WAGE, SUPPORT = 5_000, 2_000
SHARE_PER_DAY = WAGE - SUPPORT


class Fixture:
    phone = 0

    def make_admin(self):
        return User.objects.create_user("+970599390001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)

    def business(self, name="منشأة", capacity=2, category="FOOD"):
        Fixture.phone += 1
        user, b = make_business(f"+97059938{Fixture.phone:04d}", name=name)
        b.capacity, b.category = capacity, category
        b.support_wallet, b.support_wallet_provider = f"0599{Fixture.phone:06d}", "JAWWAL_PAY"
        b.save(update_fields=["capacity", "category", "support_wallet", "support_wallet_provider"])
        return b

    def worker(self, name="عامل"):
        Fixture.phone += 1
        return make_worker(f"+97059937{Fixture.phone:04d}", name=name)

    def programme(self, start, weeks=4, fund=False, **extra):
        fields = dict(start=start, weeks=weeks, reference_daily_wage=WAGE, support_per_day=SUPPORT,
                      support_cap_per_day=SUPPORT, category="FOOD", operating_days_per_week=6)
        if fund:
            institution = Institution.objects.filter(kind=InstitutionKind.WATHB_FUND).first() or \
                Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
            fields.update(funding_path="FUND", institution=institution)
        else:
            fields.update(payer="WATHB")
        fields.update(extra)
        return make_programme(**fields)

    def join(self, programme, business, joined_on=None):
        return programme_services.add_business(programme, business, joined_on or programme.start_date)


def now():
    return timezone.now()


class WeekFixture(Fixture):
    """A funded «وَثْب يدفع عنكم» programme starting in 20 days with member businesses, and helpers to run its first
    week with the given businesses funded."""
    H = datetime.timedelta(hours=1)

    def wathb_setup(self, members=2, money=10_000_000):
        from programmes.models import MoneyKind, ProgrammeMoney
        self.admin = self.make_admin()
        self.start = timezone.localdate() + 20 * DAY
        self.p = self.programme(self.start, weeks=4, support_budget=money)
        self.p.wathb_funded_on = timezone.localdate()
        self.p.save(update_fields=["wathb_funded_on"])
        ProgrammeMoney.objects.create(programme=self.p, kind=MoneyKind.INCOMING, amount=money,
                                      on_date=timezone.localdate(), reference="IN-1", recorded_by=self.admin)
        self.members = [self.business(f"منشأة {i + 1}") for i in range(members)]
        for b in self.members:
            self.join(self.p, b)

    def times(self, week_start=None):
        from reserve import weeks
        week_start = week_start or self.start
        return weeks.timeline(self.p, week_start, weeks.work_days(self.p, week_start))

    def run_week(self, funded=None, extra=0):
        """Requests, funds the given businesses (all members by default) with share + extra, passes the deadline."""
        from django.db import transaction
        from reserve import ledger, weeks
        from reserve.models import EntryKind, ReserveSeat, ReserveWeek
        request, deadline, _, _ = self.times()
        weeks.open_weeks(request + self.H)
        week = ReserveWeek.objects.get(programme=self.p, week_start=self.start)
        for b in (self.members if funded is None else funded):
            seat = ReserveSeat.objects.get(week=week, business=b)
            with transaction.atomic():
                account = ledger.account_for(self.p, b)
                if seat.requested + extra:
                    ledger.move(account, EntryKind.TOPUP, seat.requested + extra, self.admin)
                weeks.try_fund(seat, account, self.admin)
        weeks.process_deadlines(deadline + self.H)
        week.refresh_from_db()
        return week

    def job(self, business, day, wage=WAGE, workers=1):
        from jobs.models import JobListing, JobListingStatus
        from programmes.services import programme_for
        job = JobListing.objects.create(
            business=business, title="فرصة", description="d", location_address="غزة", location_city="غزة",
            work_date=day, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=wage,
            num_workers_needed=workers, status=JobListingStatus.PUBLISHED, published_at=timezone.now())
        job.programme = programme_for(business, day, job=job)
        job.save(update_fields=["programme"])
        return job


class PastWeekFixture(WeekFixture):
    """A «وَثْب يدفع عنكم» programme whose first reserved week started 3 days ago and runs, with member businesses'
    seats funded (share committed), and helpers for an accepted assignment on a supported day."""

    def past_setup(self, members=1, money=10_000_000, extra=0, fund=False):
        from django.db import transaction
        from programmes.models import MoneyKind, ProgrammeMoney
        from reserve import ledger, weeks
        from reserve.models import EntryKind, ReserveSeat, ReserveWeek, SeatStatus, WeekStatus
        self.admin = self.make_admin()
        today = timezone.localdate()
        if fund:  # a fund week starts on Saturday
            self.start = today - datetime.timedelta(days=(today.weekday() - 5) % 7 or 7)
            self.p = self.programme(self.start, weeks=4, fund=True)
        else:
            self.start = today - 3 * DAY
            self.p = self.programme(self.start, weeks=4, support_budget=money)
            self.p.wathb_funded_on = self.start - 10 * DAY
            self.p.save(update_fields=["wathb_funded_on"])
            ProgrammeMoney.objects.create(programme=self.p, kind=MoneyKind.INCOMING, amount=money,
                                          on_date=self.start - 10 * DAY, reference="IN-1", recorded_by=self.admin)
        self.members = [self.business(f"منشأة {i + 1}") for i in range(members)]
        days = weeks.work_days(self.p, self.start)
        request, deadline, replacement, closes = weeks.timeline(self.p, self.start, days)
        self.week = ReserveWeek.objects.create(
            programme=self.p, week_start=self.start, first_day=days[0], last_day=days[-1], work_days=len(days),
            request_at=request, deadline=deadline, replacement_deadline=replacement, closes_at=closes,
            status=WeekStatus.RUNNING, support_reserved=members * 2 * len(days) * SUPPORT)
        self.seats = []
        for b in self.members:
            self.join(self.p, b)
            share = 2 * len(days) * SHARE_PER_DAY
            seat = ReserveSeat.objects.create(week=self.week, business=b, capacity=2, share=share, requested=share,
                                              deadline=deadline, status=SeatStatus.FUNDED, committed=share)
            with transaction.atomic():
                account = ledger.account_for(self.p, b)
                ledger.move(account, EntryKind.TOPUP, share + extra, self.admin)
                ledger.move(account, EntryKind.COMMIT, share, self.admin, seat=seat)
            self.seats.append(seat)
        self.day = next(d for d in days if d < today)

    def assignment(self, business=None, day=None, worker=None):
        from assignments.models import Assignment, AssignmentStatus
        from jobs.models import ApplicationStatus, JobApplication
        business = business or self.members[0]
        job = self.job(business, day or self.day)
        worker = worker or self.worker()
        app = JobApplication.objects.create(job=job, worker=worker, status=ApplicationStatus.ACCEPTED)
        return Assignment.objects.create(job=job, worker=worker, application=app,
                                         terms_snapshot=job.material_terms_snapshot(),
                                         status=AssignmentStatus.ACCEPTED, accepted_at=timezone.now())

    def account(self, business=None):
        from reserve.models import ReserveAccount
        return ReserveAccount.objects.get(programme=self.p, business=business or self.members[0])
