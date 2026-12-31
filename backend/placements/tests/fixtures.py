"""Fixtures for the isolation tests (docs/PLACEMENTS.md, section 12, phase 7).

build_base(): the people and the programmes, with ordinary activity only: a daily programme with a verified and an
awaiting day, an open opportunity in the feed, an admin, an observer with the whole scope, the institution members,
the host business, two listed workers and one unlisted worker, and the placement programme itself with no activity.

build_activity(base): everything a placement programme does, built through the same API calls the apps would make
(PLACEMENTS_ENABLED must be on while it runs): a running placement; seat A with three verified days (one period
declared and confirmed), one recorded day, one excused and three unexcused absences, a pending termination request
and an approved extension; seat B with one recorded day whose pay fell late (the seat paused), was then declared and
reported short (disputed). It returns the ids of every generated row so the tests can look for them anywhere.
"""
import datetime
from types import SimpleNamespace
from unittest import mock

from django.utils import timezone

from placements import absence, days, periods
from placements.models import PeriodPay, PeriodPayStatus, PlacementSeat, PlacementStatus, SeatStatus
from placements.tests.helpers import api, list_worker, make_admin, make_member, make_placement_programme, make_worker
from placements.tests.test_days import gaza
from placements.tests.test_placements import MON, SUN, THU, TUE, WED, body
from programmes import services as programme_services
from programmes.models import MemberRole, PayPeriod
from programmes.tests.helpers import make_business, make_day, make_programme

PLACEMENTS = "/api/v1/placements/placements/"
SEATS = "/api/v1/placements/seats/"
PP = "/api/v1/placements/period-pays/"
WORKING = (SUN, MON, TUE, WED, THU)


def build_base():
    from jobs.models import JobListing
    from observers.services import create_observer
    today = datetime.date.today()
    b = SimpleNamespace(today=today)
    b.admin = make_admin("+970599900001")
    b.daily = make_programme(start=today - datetime.timedelta(days=30), weeks=8)
    b.business2_user, b.business2 = make_business("+970599900002", name="مطعم")
    programme_services.add_business(b.daily, b.business2, joined_on=b.daily.start_date)
    b.worker_a = make_worker("+970599900003", name="مهندسة")
    b.worker_b = make_worker("+970599900004", name="مهندس ثانٍ")
    b.unlisted = make_worker("+970599900005", name="عامل غير مدرج")
    list_worker(b.daily, b.worker_a)
    b.daily_verified = make_day(b.daily, b.business2, b.worker_a, today - datetime.timedelta(days=3), wage_status="VERIFIED_PAID", proof="WORKER_ACK")
    b.daily_awaiting = make_day(b.daily, b.business2, b.worker_a, today - datetime.timedelta(days=2), wage_status="AWAITING_ACK")
    b.open_job = JobListing.objects.create(
        business=b.business2, title="فرصة يومية", description="d", location_address="غزة", location_city="غزة",
        work_date=today + datetime.timedelta(days=3), start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=6000,
        status="PUBLISHED", published_at=timezone.now())
    from observers.models import ObserverLevel
    b.observer, _ = create_observer(name="مراقب", organisation="Tech for Palestine", email="observer@example.org",
                                    level=ObserverLevel.NAMED, language="ar", expires_at=today + datetime.timedelta(days=365),
                                    created_by=b.admin)
    b.observer.user.set_password("Observer-Pass-2026!")
    b.observer.user.save(update_fields=["password"])
    # the placement programme and its people, no activity yet
    b.programme = make_placement_programme(start=today - datetime.timedelta(days=35), weeks=30, pay_period=PayPeriod.WEEK,
                                           pay_grace_days=10)
    b.host_user, b.host = make_business("+970599900006", name="مكتب هندسي")
    programme_services.add_business(b.programme, b.host, joined_on=b.programme.start_date)
    list_worker(b.programme, b.worker_a)
    list_worker(b.programme, b.worker_b)
    b.manager = make_member(b.programme, MemberRole.MANAGER, email="manager@iso.org")
    b.me = make_member(b.programme, MemberRole.ME, email="me@iso.org")
    b.finance = make_member(b.programme, MemberRole.FINANCE, email="finance@iso.org")
    b.daily_manager = make_member(b.daily, MemberRole.MANAGER, email="manager@daily.org")
    return b


def working_days_of_week(start):
    return [start + datetime.timedelta(days=i) for i in range(7) if (start + datetime.timedelta(days=i)).weekday() in WORKING]


def _accept(b, worker, placement, first_day):
    app = api(worker).post(f"{PLACEMENTS}{placement.pk}/apply/").json()
    r = api(b.host_user).post(f"{PLACEMENTS}{placement.pk}/applications/{app['id']}/offer/")
    assert r.status_code == 200, r.content[:300]
    seat = PlacementSeat.objects.get(worker=worker, placement=placement)
    with mock.patch("django.utils.timezone.now", return_value=gaza(first_day, 9)):
        r = api(worker).post(f"{SEATS}{seat.pk}/accept/")
    assert r.status_code == 200, r.content[:300]
    seat.refresh_from_db()
    assert seat.status == SeatStatus.ACTIVE, seat.status
    return seat


def _record(b, seat, worker, day):
    from assignments.models import Assignment
    listing, _ = days.ensure_day(seat, day, gaza(day, 7))
    assert listing is not None, day
    task = Assignment.objects.get(job=listing)
    with mock.patch("django.utils.timezone.now", return_value=gaza(day, 9)):
        r = api(worker).post(f"/api/v1/assignments/{task.pk}/attendance/", {"work_date": day.isoformat()}, format="json")
        assert r.status_code == 201, r.content[:300]
        r = api(worker).post(f"/api/v1/assignments/{task.pk}/completion/", {}, format="json")
        assert r.status_code == 201, r.content[:300]
        r = api(b.host_user).patch(f"/api/v1/assignments/{task.pk}/completion/confirm/")
        assert r.status_code == 200, r.content[:300]
    return task


def _absent(b, seat, *dates):
    for day in dates:
        listing, _ = days.ensure_day(seat, day, gaza(day, 7))
        assert listing is not None, day
    absence.mark_absences(gaza(max(dates), 16))
    from placements.models import PlacementAbsence
    return [PlacementAbsence.objects.get(seat=seat, work_date=d) for d in dates]


def build_activity(b):
    from assignments.models import Assignment
    from disputes.models import Dispute
    from jobs.models import JobListing
    from notifications.models import Notification
    from placements.models import PayExtensionRequest, TerminationRequest
    from wages.models import PaymentDeclaration, WageObligation
    today = b.today
    first_day = today + datetime.timedelta(days=1)
    while first_day.weekday() not in WORKING:
        first_day += datetime.timedelta(days=1)
    a = SimpleNamespace(first_day=first_day)
    start = today - datetime.timedelta(days=30)
    r = api(b.host_user).post(PLACEMENTS, body(b.programme, start_date=start.isoformat(),
                                               end_date=(start + datetime.timedelta(days=90)).isoformat()), format="json")
    assert r.status_code == 201, r.content[:300]
    from placements.models import Placement
    a.placement = Placement.objects.get(pk=r.json()["id"])
    a.placement.status = PlacementStatus.RUNNING
    a.placement.published_at = timezone.now()
    a.placement.save()
    a.seat_a = _accept(b, b.worker_a, a.placement, first_day)
    a.seat_b = _accept(b, b.worker_b, a.placement, first_day)
    # two full past weeks
    this_week_start, _ = periods.period_bounds(b.programme, today)
    last_week = working_days_of_week(this_week_start - datetime.timedelta(days=7))
    before_last = working_days_of_week(this_week_start - datetime.timedelta(days=14))
    p1, p2, p3 = before_last[:3]
    w1, w2, w3, w4, w5 = last_week[:5]
    a.verified_days = [p1, p2, p3]
    for d in a.verified_days:
        _record(b, a.seat_a, b.worker_a, d)
    _record(b, a.seat_b, b.worker_b, p3)
    after_before_last = before_last[-1] + datetime.timedelta(days=1)
    periods.tick(gaza(after_before_last + datetime.timedelta(days=1), 10))
    a.pay_verified = PeriodPay.objects.get(seat=a.seat_a, period_start=this_week_start - datetime.timedelta(days=14))
    r = api(b.host_user).post(f"{PP}{a.pay_verified.pk}/declare/", {"transaction_reference": "JP-ISO-1"}, format="json")
    assert r.status_code == 200, r.content[:300]
    r = api(b.worker_a).post(f"{PP}{a.pay_verified.pk}/confirm/", {}, format="json")
    assert r.status_code == 200, r.content[:300]
    # last week: one recorded, one excused, three unexcused, a termination request, an extension approved
    a.recorded_day = w1
    _record(b, a.seat_a, b.worker_a, w1)
    excused, = _absent(b, a.seat_a, w2)
    r = api(b.worker_a).post(f"/api/v1/placements/absences/{excused.pk}/excuse/", {"kind": "ILLNESS", "note": "حمى"}, format="json")
    assert r.status_code == 200, r.content[:300]
    a.absences = [excused] + _absent(b, a.seat_a, w3, w4, w5)
    r = api(b.host_user).post(f"{SEATS}{a.seat_a.pk}/termination-requests/", {"reason": "غياب متكرر"}, format="json")
    assert r.status_code == 201, r.content[:300]
    a.termination_request = TerminationRequest.objects.get(pk=r.json()["id"])
    periods.tick(gaza(last_week[-1] + datetime.timedelta(days=2), 10))
    a.pay_recorded = PeriodPay.objects.get(seat=a.seat_a, period_start=this_week_start - datetime.timedelta(days=7))
    r = api(b.host_user).post(f"{PP}{a.pay_recorded.pk}/extension/",
                              {"reason_kind": "CASH_SHORTAGE", "requested_until": (a.pay_recorded.due_date + datetime.timedelta(days=5)).isoformat()},
                              format="json")
    assert r.status_code == 201, r.content[:300]
    a.extension = PayExtensionRequest.objects.get(pk=r.json()["id"])
    from placements import extensions
    extensions.institution_decide(a.extension, b.manager, True, note="مرة واحدة")
    a.extension.refresh_from_db()
    # seat B: the pay fell late, the seat paused; then declared and reported short
    a.pay_late = PeriodPay.objects.get(seat=a.seat_b)
    periods.tick(gaza(a.pay_late.due_date + datetime.timedelta(days=1), 1))
    a.pay_late.refresh_from_db()
    a.seat_b.refresh_from_db()
    assert (a.pay_late.status, a.seat_b.status) == (PeriodPayStatus.LATE, SeatStatus.PAUSED_UNPAID)
    with mock.patch("django.utils.timezone.now", return_value=gaza(a.pay_late.due_date + datetime.timedelta(days=2), 12)):
        r = api(b.host_user).post(f"{PP}{a.pay_late.pk}/declare/", {"transaction_reference": "JP-ISO-2"}, format="json")
        assert r.status_code == 200, r.content[:300]
    r = api(b.worker_b).post(f"{PP}{a.pay_late.pk}/report/", {"category": "WAGE_DISPUTED", "description": "نص اعتراض تجريبي"}, format="json")
    assert r.status_code == 200, r.content[:300]
    a.pay_late.refresh_from_db()
    # everything generated, by id
    a.listing_ids = set(JobListing.objects.filter(placement_seat__isnull=False).values_list("pk", flat=True))
    a.assignment_ids = set(Assignment.objects.filter(job__placement_seat__isnull=False).values_list("pk", flat=True))
    a.wage_ids = set(WageObligation.objects.filter(assignment__job__placement_seat__isnull=False).values_list("pk", flat=True))
    a.declaration_ids = set(PaymentDeclaration.objects.filter(wage_obligation__in=a.wage_ids).values_list("pk", flat=True))
    a.dispute_ids = set(Dispute.objects.filter(assignment__in=a.assignment_ids).values_list("pk", flat=True))
    from placements.client import placement_notifications_q
    a.notification_ids = set(Notification.objects.filter(placement_notifications_q()).values_list("pk", flat=True))
    # the UUID ids (a small integer would match any digit); the integer-keyed placement models are caught by their names
    a.all_ids = {str(x) for x in a.listing_ids | a.assignment_ids | a.wage_ids | a.declaration_ids | a.dispute_ids | a.notification_ids}
    return a
