"""The sample placement programme for the demo service (docs/PLACEMENTS.md, section 15, phase 9): one placement
programme under the sample institution («مؤسسة تجريبية», programmes/sample_seed.py), with the history that shows every
state on the institution portal. Built by `manage.py seed_placement_demo` (settings.DEMO_MODE, SQLite and
PLACEMENTS_ENABLED only), after seed_org_demo, through the same services the apps and the scheduled cycle call, so
every audit row, notification, wage and declaration is the real one. Never on the production database.

Everything is fictional and is_test; the people are pseudonymous test accounts with unusable passwords (the optional
DEMO_PLACEMENT_* and DEMO_HOST_* logins excepted), every transfer reference starts with TEST-, and the programme's name
says it is an example. The dates follow the day the seed runs (T, Gaza time): the programme runs, so the states a
running programme can hold (a paused seat, a pending request) must be current. Months: M0 holds T, M-1 the month
before, and so on.

What it creates (counts for a run on or after the 4th of the month):
- 1 programme: kind PLACEMENT, list eligibility, the institution pays, monthly pay period, 3 grace days, threshold 3.
- 2 hosts of different kinds: a company and an association. 9 listed workers.
- 4 placements: P1 at the company, M-3 to the end of M-2 (ended; its seats completed); P2 at the association, from
  M-3, running; P3 at the association, starting in about ten days (published, not started); P4 at the association,
  from the first day of M-2, running, working all seven days of the week (so the hand run reaches the day flow on a
  Friday or a Saturday too).
- 9 seats: P1 three completed (1a, 1b, 1c); P2 one paused for a late pay (2a) and one withdrawn (2b); P3 two accepted
  and one still offered; P4 one active (4a), held by the hand run's test worker. P2 keeps one free seat.
- Period pays: 9 verified; 1b's M-2 awaiting the worker; 1c's M-2 disputed (reported short); 2a's M-2 late with the
  seat paused since the day after its due date; 4a's M-2 declared by the host and awaiting the test worker, so
  «تأكيد استلام الأجر» and «أبلغ عن مشكلة في الأجر» can be tried at once (4a's M-1 is paid and confirmed).
- Extensions: 1a's M-3 pay had a technical request approved by the Wathb admin (then paid within the new date); 2b's
  M-1 pay, closed on the first day of M0, got a technical request that evening, rerouted by the admin the next day and
  still pending with the institution; nobody paid it, so it is late too (from the 4th of M0) and 2b's seat was paused
  before the withdrawal. A request is asked only on a closed, due, unpaid period (placements.extensions), so on the
  first day of a month the rerouted request does not exist yet. Every request and decision is dated inside the story.
- A pending termination request on 2a after three unexcused absences; two absences on 2b in M-1, one excused.
- 2b withdrew the day before T with a reason. 1a's worker records two ordinary days at the same host after P1 ended
  (the retention count, shown once the programme itself has ended).
"""
import calendar
import csv
import datetime
import io
import random
from unittest import mock

from django.conf import settings
from django.utils import timezone

from placements.days import GAZA

PROGRAMME = "برنامج التشغيل الممتد (مثال)"
HOST_PHONE = "05900620{:02d}"
WORKER_PHONE = "0590080{:03d}"
WORKERS = 9
WORKING = [6, 0, 1, 2, 3]  # Sunday to Thursday
EVERY_DAY = [0, 1, 2, 3, 4, 5, 6]  # P4: the test worker's seat has a day on Fridays and Saturdays too
START_TIME, END_TIME = datetime.time(8), datetime.time(14)  # 6 hours a day, 30 a week: under the caps
SUPPORT = 2000  # agorot per verified day (the institution's share)
BUDGET = 3_000_000  # agorot
HOSTS = [  # (name, host kind, category)
    ("شركة النسيج الحديثة (مثال)", "COMPANY", "RETAIL"),
    ("جمعية التنمية الزراعية (مثال)", "ASSOCIATION", "AGRICULTURE"),
]
PLACEMENTS = {  # key: (host index, title, speciality code, daily wage in agorot, seats)
    "P1": (0, "مساعد إداري (مثال)", "ADMINISTRATION", 6000, 3),
    "P2": (1, "مرشد زراعي ميداني (مثال)", "SKILLED_TRADES", 7000, 3),
    "P3": (1, "محاسب مساعد (مثال)", "ACCOUNTING", 8000, 3),
    "P4": (1, "عامل مشتل (مثال)", None, 6500, 1),
}
WEEKDAYS_OF = {"P4": EVERY_DAY}  # the others work WORKING
APPLICANT = 8  # the hand run's test worker: holds P4's seat, and applies to P3 and waits
# which worker (index) holds which seat
SEATS = {"1a": 0, "1b": 1, "1c": 2, "2a": 3, "2b": 4, "3a": 5, "3b": 6, "3c": 7, "4a": APPLICANT}
WITHDRAWAL_REASON = "سفر عائلي طارئ (بيانات عرض)"
TERMINATION_REASON = "غياب متكرر بلا عذر (بيانات عرض)"


def gaza(day, hour=10, minute=0):
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=GAZA)


def month_start(day, back=0):
    """The first day of the month `back` months before the one that holds day."""
    month = day.month - 1 - back
    year = day.year + month // 12
    return datetime.date(year, month % 12 + 1, 1)


def month_end(day, back=0):
    first = month_start(day, back)
    return first.replace(day=calendar.monthrange(first.year, first.month)[1])


def first_working_day(day):
    while day.weekday() not in WORKING:
        day += datetime.timedelta(days=1)
    return day


def working_days(start, end):
    day = start
    while day <= end:
        if day.weekday() in WORKING:
            yield day
        day += datetime.timedelta(days=1)


class Plan:
    """The dates of the story, from T (the Gaza date the seed runs)."""

    def __init__(self, today):
        self.today = today
        self.m3, self.m2, self.m1, self.m0 = (month_start(today, k) for k in (3, 2, 1, 0))
        self.e3, self.e2, self.e1 = (month_end(today, k) for k in (3, 2, 1))
        # the sample programme (programmes/sample_seed.py) must stay the first one the sample entry opens: an earlier start
        self.programme_start = min(self.m3, datetime.date(2026, 11, 1))
        self.programme_end = month_end(today + datetime.timedelta(days=100))
        self.p1_start = first_working_day(self.m3)
        self.p1_end = self.e2
        self.p2_start = self.p1_start
        self.p2_end = min(month_end(today + datetime.timedelta(days=60)), self.programme_end)
        self.p3_start = first_working_day(today + datetime.timedelta(days=10))
        self.p3_end = min(self.p3_start + datetime.timedelta(days=60), self.programme_end)
        self.p4_start = self.m2  # every day works: the first of the month is a working day
        self.p4_end = self.p2_end
        self.last = today - datetime.timedelta(days=1)  # the last simulated day
        # 2a: absent from the last week of M-2 until the pause (three or more unexcused days in a row)
        self.absent_2a_from = self.e2 - datetime.timedelta(days=6)
        # 2b: two absences in M-1, apart, the first excused
        m1_days = list(working_days(self.m1, self.e1))
        self.absent_2b = [m1_days[2], m1_days[7]] if len(m1_days) > 7 else m1_days[:2]
        # 1a's retention days: ordinary days at the same host after P1 ended
        self.retention_days = m1_days[4:6] if len(m1_days) > 5 else m1_days[:2]


def seed(admin, today=None, logins=None):
    """Creates the sample placement programme; returns it. admin: the Wathb admin who decides the technical extension
    requests (the demo admin). logins: optional {"manager": (email, password), "host": (phone, password),
    "worker": (phone, password)} for the hand run; without them every account keeps an unusable password."""
    from accounts.models import BusinessProfile, Role, User, WorkerProfile
    from accounts.utils import normalize_phone
    from placements import services as placement_services
    from placements.models import Speciality
    from programmes import sample_seed
    from programmes import services
    from programmes.models import (Eligibility, Institution, InstitutionKind, MemberRole, Payer, PayPeriod, Programme,
                                   ProgrammeKind)

    if not getattr(settings, "PLACEMENTS_ENABLED", False):
        raise ValueError("PLACEMENTS_ENABLED is off: the sample placement programme would be invisible.")
    institution = Institution.objects.filter(name=sample_seed.INSTITUTION, kind=InstitutionKind.ASSOCIATION).first()
    if institution is None:
        raise ValueError("The sample institution does not exist yet: run seed_org_demo first.")
    existing = Programme.objects.filter(institution=institution, name=PROGRAMME).first()
    if existing is not None:
        return existing
    plan = Plan(today or timezone.localtime(timezone.now(), GAZA).date())
    random.seed(20270105)  # the pseudonyms come out the same on every build
    logins = logins or {}

    programme = services.create_programme(
        institution=institution, name=PROGRAMME, donor="", region="غزة", start_date=plan.programme_start,
        end_date=plan.programme_end, reference_daily_wage=7000, support_per_day=SUPPORT, support_cap_per_day=SUPPORT,
        support_budget=BUDGET, weekly_days_cap_per_business=None, share_payment_method="تعويض شهري للمنشأة من قناة المؤسسة",
        mou_signed=True, data_sharing_signed=False, eligibility=Eligibility.LIST, payer=Payer.INSTITUTION,
        kind=ProgrammeKind.PLACEMENT, pay_period=PayPeriod.MONTH, pay_grace_days=3, absence_threshold_days=3,
        daily_hours_cap=8, weekly_hours_cap=45, retention_months=3, actor=admin)
    if "manager" in logins:
        email, password = logins["manager"]
        member, _ = services.create_member(institution=institution, name="مدير البرنامج الممتد (حساب العرض)", email=email,
                                           role=MemberRole.MANAGER)
        member.user.set_password(password)
        member.user.save(update_fields=["password"])

    hosts = []
    for i, (name, kind, category) in enumerate(HOSTS):
        phone = normalize_phone(HOST_PHONE.format(i + 1))
        user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        profile = BusinessProfile.objects.create(
            user=user, is_test=True, legal_name=name, trade_name=name, location_city="غزة", location_address="غزة",
            contact_name=name, contact_phone=phone, verification_status="APPROVED", category=category)
        placement_services.set_host_kind(admin, profile, kind)
        services.add_business(programme, profile, plan.programme_start)
        hosts.append(profile)
    workers = []
    for i in range(WORKERS):
        user = User.objects.create_user(normalize_phone(WORKER_PHONE.format(i + 1)), None, role=Role.WORKER, is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        WorkerProfile.objects.create(user=user, is_test=True, full_name=f"عامل مثال م{i + 1}", location_city="غزة")
        workers.append(user)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["phone", "ref"])
    for i in range(WORKERS):
        writer.writerow([WORKER_PHONE.format(i + 1), f"TEST-W{i + 1:02d}"])
    result = services.import_workers(programme, out.getvalue(), actor=admin)
    assert result.summary["matched"] == WORKERS, result.summary

    specialities = {s.code: s for s in Speciality.objects.all()}
    placements = {}
    for key, (host, title, speciality, wage, seats) in PLACEMENTS.items():
        start, end = {"P1": (plan.p1_start, plan.p1_end), "P2": (plan.p2_start, plan.p2_end), "P3": (plan.p3_start, plan.p3_end),
                      "P4": (plan.p4_start, plan.p4_end)}[key]
        placements[key] = _post(hosts[host], programme, dict(
            title=title, description="فرصة عمل ممتدة للعرض فقط: بيانات وهمية.", speciality=specialities.get(speciality),
            category=HOSTS[host][2], location_address="غزة", location_city="غزة", start_date=start, end_date=end,
            working_weekdays=WEEKDAYS_OF.get(key, WORKING), start_time=START_TIME, end_time=END_TIME, daily_wage=wage, seat_count=seats),
            published_on=min(start - datetime.timedelta(days=5), plan.last - datetime.timedelta(days=3)))

    story = Story(plan, admin, programme, hosts, workers, placements)
    story.run()
    _settle_logins(logins, hosts[1], workers)
    return programme


def _post(host, programme, values, published_on):
    """The host posts and publishes a placement on published_on (its start must still be ahead that day)."""
    from placements import placing
    with mock.patch("django.utils.timezone.now", return_value=gaza(published_on, 11)):
        placement = placing.create_placement(host, programme, values, actor=host.user)
        placing.publish_placement(placement, actor=host.user)
    placement.refresh_from_db()
    return placement


def _settle_logins(logins, host, workers):
    """The hand run's accounts: the association (host of P2, P3 and P4) and the test worker (P4's seat, with a period
    awaiting its confirmation, and an application to P3), both with the phone and password from the environment.
    Refuses a number the demo already uses."""
    from accounts.consent import CONSENT_VERSION
    from accounts.models import User
    worker = workers[APPLICANT]
    for role, user in (("host", host.user), ("worker", worker)):
        if role not in logins:
            continue
        phone, password = logins[role]
        if User.objects.filter(phone=phone).exclude(pk=user.pk).exists():
            raise ValueError(f"The DEMO_{'HOST' if role == 'host' else 'PLACEMENT_WORKER'}_PHONE number is already used by "
                             "the demo data; choose another.")
        user.phone = phone
        user.set_password(password)
        user.consent_version = CONSENT_VERSION
        user.save(update_fields=["phone", "password", "consent_version"])
        if role == "host":
            host.contact_phone = phone
            host.save(update_fields=["contact_phone"])


class Story:
    """Plays the months day by day: the real cycle steps (generate, mark absences, period tick) at the hours the
    scheduler would run them, and each party's actions at their moments."""

    def __init__(self, plan, admin, programme, hosts, workers, placements):
        self.plan, self.admin, self.programme = plan, admin, programme
        self.hosts, self.workers, self.placements = hosts, workers, placements
        self.seats = {}
        self.running = {}  # seat key: placement, for the seats whose days the loop plays
        self.references = 0

    # ── helpers ──────────────────────────────────────────────────────────────

    def reference(self):
        self.references += 1
        return f"TEST-PL-{self.references:04d}"

    def seat_of(self, key):
        return self.seats[key]

    def worker_of(self, key):
        return self.workers[SEATS[key]]

    def host_of(self, key):
        return self.hosts[PLACEMENTS["P" + key[0]][0]]

    def apply_offer_accept(self, key, day, accept=True):
        """On day: the worker applies, the host offers and (unless accept is False) the worker accepts."""
        from placements import placing
        from placements.models import PlacementSeat
        placement = self.placements["P" + key[0]]
        worker = self.worker_of(key)
        with mock.patch("django.utils.timezone.now", return_value=gaza(day, 10)):
            application = placing.apply(placement, worker, cover_note="أرغب بالعمل (بيانات عرض)")
            placing.offer(application, self.host_of(key).user)
            seat = PlacementSeat.objects.get(application=application)
            if accept:
                placing.accept(seat, worker, now=gaza(day, 12))
        seat.refresh_from_db()
        self.seats[key] = seat
        return seat

    def record(self, key, day):
        """The worker attends and finishes the day; the host confirms it: a recorded day with its wage."""
        from assignments.models import Assignment, AssignmentStatus, AttendanceRecord, AttendanceStatus, CompletionRecord
        from assignments.views import _create_wage_obligation
        from placements import days
        seat = self.seat_of(key)
        seat.refresh_from_db()
        listing, _ = days.ensure_day(seat, day, gaza(day, 7))
        if listing is None:
            return None
        task = Assignment.objects.get(job=listing)
        worker, host = self.worker_of(key), self.host_of(key)
        with mock.patch("django.utils.timezone.now", return_value=gaza(day, 8, 5)):
            AttendanceRecord.objects.create(assignment=task, submitted_by=worker, work_date=day, check_in_time=datetime.time(8, 5),
                                            status=AttendanceStatus.CONFIRMED, confirmed_by=host.user, confirmed_at=gaza(day, 8, 30))
        with mock.patch("django.utils.timezone.now", return_value=gaza(day, 14, 10)):
            CompletionRecord.objects.create(assignment=task, submitted_by=worker, status="CONFIRMED", confirmed_by=host.user,
                                            confirmed_at=gaza(day, 14, 40))
        task.status = AssignmentStatus.COMPLETED
        task.save(update_fields=["status"])
        with mock.patch("django.utils.timezone.now", return_value=gaza(day, 14, 40)):
            _create_wage_obligation(task)
        return task

    def pay(self, key, period_start, declare_on, confirm_on=None, report_on=None):
        """The host records one transfer for the seat's pay of the period; the worker confirms once or reports."""
        from placements import periods
        from placements.models import PeriodPay
        pp = PeriodPay.objects.get(seat=self.seat_of(key), period_start=period_start)
        request = getattr(pp, "extension_request", None)
        if request is not None and request.status in ("PENDING", "REROUTED"):
            return pp  # the pay that carries the pending request stays unpaid, so the request can be decided
        periods.declare(pp, self.host_of(key).user, self.reference(), now=gaza(declare_on, 11))
        if confirm_on is not None:
            periods.confirm(pp, self.worker_of(key), now=gaza(confirm_on, 18))
        if report_on is not None:
            periods.report(pp, self.worker_of(key), category="WAGE_DISPUTED", description="وصل المبلغ ناقصًا (بيانات عرض)",
                           now=gaza(report_on, 18))
        pp.refresh_from_db()
        return pp

    # ── the script ───────────────────────────────────────────────────────────

    def attends(self, key, day):
        """Whether the seat's worker attends on day (the absences of the story are the exceptions)."""
        plan = self.plan
        if key == "2a":
            return day < plan.absent_2a_from
        if key == "2b":
            return day not in plan.absent_2b
        return True

    def run(self):
        from placements import absence, days, periods, placing
        plan = self.plan
        p1, p2 = self.placements["P1"], self.placements["P2"]
        offer_day = plan.p1_start - datetime.timedelta(days=2)
        for key in ("1a", "1b", "1c", "2a", "2b"):
            self.apply_offer_accept(key, offer_day)
        self.running = {"1a": p1, "1b": p1, "1c": p1, "2a": p2, "2b": p2}
        events = self.events()
        day = plan.p1_start
        while day <= plan.last:
            days.generate(gaza(day, 7))  # the cycle at the start of the day: states advance, today's days exist
            for key, placement in list(self.running.items()):
                if day.weekday() not in placement.weekdays:
                    continue
                seat = self.seat_of(key)
                seat.refresh_from_db()
                if seat.status != "ACTIVE" or not (placement.start_date <= day <= placement.end_date):
                    continue
                if self.attends(key, day):
                    self.record(key, day)
            absence.mark_absences(gaza(day, 15))  # the cycle after the hours ended
            periods.tick(gaza(day, 15))  # periods close, fall late (the seat pauses), remind
            for when, action in events.get(day, []):
                action(when)
            day += datetime.timedelta(days=1)
        # the free seats of P3, in the days before T
        self.apply_offer_accept("3a", plan.last - datetime.timedelta(days=2))
        self.apply_offer_accept("3b", plan.last - datetime.timedelta(days=2))
        self.apply_offer_accept("3c", plan.last - datetime.timedelta(days=1), accept=False)
        with mock.patch("django.utils.timezone.now", return_value=gaza(plan.last, 9)):
            placing.apply(self.placements["P3"], self.workers[APPLICANT], cover_note="متفرغ من بداية الشهر (بيانات عرض)")
        # 1a's worker keeps working at the same host after P1 ended: ordinary days, no support (the retention count)
        from programmes.management.commands.seed_org_demo import ACK, make_day
        for n, d in enumerate(plan.retention_days):
            if d <= plan.last:
                make_day(None, self.host_of("1a"), HOSTS[0][2], self.worker_of("1a"), d, ACK, n, wage=6000,
                         reference=f"TEST-RET-{n + 1:03d}", title="يوم عمل بعد انتهاء فرصة العمل الممتدة (مثال)")
        periods.tick(gaza(plan.last, 23))

    def events(self):
        """{date: [(moment, action)]}: what the parties do, on which day."""
        from placements import ending
        plan = self.plan
        ev = {}

        def on(day, hour, action):
            if day <= plan.last:
                ev.setdefault(day, []).append((gaza(day, hour), action))

        # M-3 pays: closed by the tick on the first day of M-2; due three days later
        due3 = plan.e3 + datetime.timedelta(days=3)
        on(plan.m2 + datetime.timedelta(days=1), 11, lambda now: self._extension_approved("1a", plan.m3, now, due3))
        for key in ("1b", "1c", "2a", "2b"):
            on(plan.m2 + datetime.timedelta(days=1), 12, lambda now, k=key: self.pay(k, plan.m3, now.date(), confirm_on=now.date() + datetime.timedelta(days=1)))
        on(due3 + datetime.timedelta(days=4), 11, lambda now: self.pay("1a", plan.m3, now.date(), confirm_on=now.date() + datetime.timedelta(days=1)))
        # M-2 pays: 1a verified, 1b awaiting the worker, 1c disputed, 2b verified; 2a never paid (late, paused)
        on(plan.m1 + datetime.timedelta(days=1), 11, lambda now: self.pay("1a", plan.m2, now.date(), confirm_on=now.date() + datetime.timedelta(days=1)))
        on(plan.m1 + datetime.timedelta(days=1), 11, lambda now: self.pay("1b", plan.m2, now.date()))
        on(plan.m1 + datetime.timedelta(days=1), 11, lambda now: self.pay("1c", plan.m2, now.date(), report_on=now.date() + datetime.timedelta(days=1)))
        on(plan.m1 + datetime.timedelta(days=1), 11, lambda now: self.pay("2b", plan.m2, now.date(), confirm_on=now.date() + datetime.timedelta(days=1)))
        # 2a: the pause came the day after the M-2 due date; the host asks to end the seat that afternoon
        on(plan.e2 + datetime.timedelta(days=4), 17, lambda now: self._request_termination("2a", now))
        # 2b: the excuse for the first absence, the same evening
        on(plan.absent_2b[0], 19, lambda now: self._excuse("2b", plan.absent_2b[0], now))
        # 2b's M-1 pay closes on the first day of M0: that evening the host asks to pay it later for a technical reason,
        # the admin reroutes it to the institution the next morning, nobody pays, and the worker withdraws before T
        on(plan.m0, 16, lambda now: self._extension_rerouted("2b", now))
        on(plan.last, 17, lambda now: self._withdraw("2b", now))
        # 4a, the test worker: offered and accepted two days before P4 starts; the M-2 pay declared by the host and left
        # for the worker to confirm or report by hand; the M-1 pay declared and confirmed
        on(plan.p4_start - datetime.timedelta(days=2), 10, self._seat_4a)
        on(plan.m1 + datetime.timedelta(days=1), 11, lambda now: self.pay("4a", plan.m2, now.date()))
        on(plan.m0 + datetime.timedelta(days=1), 11, lambda now: self.pay("4a", plan.m1, now.date(), confirm_on=now.date() + datetime.timedelta(days=1)))
        return ev

    def _seat_4a(self, now):
        self.apply_offer_accept("4a", now.date())
        self.running["4a"] = self.placements["P4"]

    def _excuse(self, key, day, now):
        from placements import absence
        from placements.models import PlacementAbsence
        row = PlacementAbsence.objects.filter(seat=self.seat_of(key), work_date=day).first()
        if row is None:
            return
        with mock.patch("django.utils.timezone.now", return_value=now):
            absence.excuse(row, self.worker_of(key), "ILLNESS", "وعكة صحية (بيانات عرض)")

    def _request_termination(self, key, now):
        from placements import ending
        with mock.patch("django.utils.timezone.now", return_value=now):  # the request is dated inside the story
            ending.request_termination(self.seat_of(key), self.host_of(key).user, reason=TERMINATION_REASON, now=now)

    def _withdraw(self, key, now):
        from placements import ending
        with mock.patch("django.utils.timezone.now", return_value=now):
            ending.withdraw_seat(self.seat_of(key), self.worker_of(key), WITHDRAWAL_REASON, now=now)

    def _extension_approved(self, key, period_start, now, due):
        """A technical request on the M-3 pay (closed and due), approved by the Wathb admin the next day: seven more days."""
        from placements import extensions
        from placements.models import PeriodPay
        pp = PeriodPay.objects.get(seat=self.seat_of(key), period_start=period_start)
        with mock.patch("django.utils.timezone.now", return_value=now):  # created_at is the story's date, not the build's
            req = extensions.request_extension(pp, self.host_of(key).user, "APP_FAULT", due + datetime.timedelta(days=7),
                                               note="تعذّر تسجيل التحويل من التطبيق يومين (بيانات عرض)", now=now)
        decided = now + datetime.timedelta(days=1)
        with mock.patch("django.utils.timezone.now", return_value=decided):
            extensions.admin_decide(req, self.admin, True, note="عطل مؤكد في التطبيق (بيانات عرض)", now=decided)

    def _extension_rerouted(self, key, now):
        """A technical request on 2b's pay that closed today (due in three days), rerouted by the admin the next
        morning (the same evening when T is tomorrow): pending with the institution, never paid."""
        from placements import extensions
        from placements.models import PeriodPay
        pp = PeriodPay.objects.filter(seat=self.seat_of(key), status="DUE").order_by("-period_start").first()
        if pp is None or now.date() > pp.effective_due_date:
            return
        with mock.patch("django.utils.timezone.now", return_value=now):
            req = extensions.request_extension(pp, self.host_of(key).user, "WALLET_UNAVAILABLE", pp.effective_due_date + datetime.timedelta(days=5),
                                               note="خدمة المحفظة متوقفة في المنطقة (بيانات عرض)", now=now)
        next_morning = gaza(now.date() + datetime.timedelta(days=1), 9)
        rerouted = next_morning if next_morning.date() <= self.plan.last else now + datetime.timedelta(hours=4)
        with mock.patch("django.utils.timezone.now", return_value=rerouted):
            extensions.admin_decide(req, self.admin, False, note="السبب ليس تقنيًا من جهة وَثْب (بيانات عرض)", now=rerouted)
