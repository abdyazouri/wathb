"""Phase 2 (docs/PLACEMENTS.md, section 8): generated days. Real day records in the accepted state, one day ahead,
idempotent, working weekdays only, inside the dates, ACTIVE seats only; never in a browse list; attendance, «أتممت يوم
عملي», the host's confirmation and the 24-hour auto-confirm as today; the recorded wage with its period due date and no
same-day payment path."""
import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.utils import timezone

from assignments.models import Assignment, AssignmentStatus, AttendanceRecord, CompletionRecord, CompletionStatus
from audit.models import AuditEvent
from jobs.models import ApplicationStatus, JobApplication, JobListing
from placements import days, placing
from placements.models import PlacementSeat, PlacementStatus, SeatStatus
from placements.tests.helpers import ON, api, list_worker, make_admin, make_business, make_placement_programme, make_worker
from placements.tests.test_placements import MON, SUN, THU, TUE, WED, body
from programmes import services as programme_services
from programmes.models import PayPeriod
from programmes.tests.helpers import HASH_KEY
from wages.models import WageObligation, WageObligationStatus

GAZA = ZoneInfo("Asia/Gaza")
URL = "/api/v1/placements/placements/"


def gaza(day, hour=10):
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=GAZA)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY, PLACEMENTS_ENABLED=True)
class DayBase(TestCase):
    """A seat accepted on a running placement that works Sunday to Thursday."""

    def setUp(self):
        today = timezone.localdate()
        self.programme = make_placement_programme(start=today - datetime.timedelta(days=30), weeks=30)
        self.host_user, self.host = make_business("+970599810001", name="مكتب")
        programme_services.add_business(self.programme, self.host, joined_on=today - datetime.timedelta(days=30))
        self.worker = make_worker("+970599810002", name="مهندسة")
        list_worker(self.programme, self.worker)
        start = today - datetime.timedelta(days=14)
        r = api(self.host_user).post(URL, body(self.programme, start_date=start.isoformat(),
                                               end_date=(start + datetime.timedelta(days=60)).isoformat()), format="json")
        self.assertEqual(r.status_code, 201, r.content[:300])
        # the draft was made with a past start: published through the rule, past the start check
        self.placement = placing.Placement.objects.get(pk=r.json()["id"])
        self.placement.status = PlacementStatus.RUNNING
        self.placement.published_at = timezone.now()
        self.placement.save()
        app = api(self.worker).post(f"{URL}{self.placement.pk}/apply/").json()
        api(self.host_user).post(f"{URL}{self.placement.pk}/applications/{app['id']}/offer/")
        self.seat = PlacementSeat.objects.get(worker=self.worker)

    def accept(self, now):
        with mock.patch("django.utils.timezone.now", return_value=now):
            r = api(self.worker).post(f"/api/v1/placements/seats/{self.seat.pk}/accept/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.seat.refresh_from_db()
        return r.json()

    def working_day(self, offset=0):
        day = timezone.localdate() + datetime.timedelta(days=offset)
        while day.weekday() not in (SUN, MON, TUE, WED, THU):
            day += datetime.timedelta(days=1)
        return day


class GenerationTests(DayBase):

    def test_accepting_on_a_working_day_creates_today_at_once_as_real_accepted_records(self):
        day = self.working_day()
        data = self.accept(gaza(day, 9))
        self.assertEqual(data["status"], "ACTIVE")
        self.assertEqual([d["work_date"] for d in data["days"]], [day.isoformat()])
        listing = JobListing.objects.get(placement_seat=self.seat, work_date=day)
        self.assertEqual((listing.status, listing.programme_id, listing.business_id, listing.wage_amount, listing.num_workers_needed),
                         ("FILLED", self.programme.pk, self.host.pk, 8000, 1))
        application = JobApplication.objects.get(job=listing)
        self.assertEqual((application.worker, application.status), (self.worker, ApplicationStatus.ACCEPTED))
        task = Assignment.objects.get(job=listing)
        self.assertEqual((task.status, task.payee_wallet, task.terms_snapshot["wage_amount"]),
                         (AssignmentStatus.ACCEPTED, self.seat.payee_wallet, 8000))
        self.assertTrue(AuditEvent.objects.filter(action="placement_day_generated").exists())

    def test_generation_is_idempotent_one_day_ahead_working_weekdays_only_inside_the_dates(self):
        sunday = self.working_day()
        while sunday.weekday() != SUN:
            sunday += datetime.timedelta(days=1)
        self.accept(gaza(sunday, 9))
        self.assertEqual(JobListing.objects.filter(placement_seat=self.seat).count(), 1)
        # the evening run creates Monday; a second run creates nothing
        self.assertEqual(days.generate(gaza(sunday, 20)), 1)
        self.assertEqual(days.generate(gaza(sunday, 20, )), 0)
        self.assertEqual(days.generate(gaza(sunday, 21)), 0)
        self.assertEqual(sorted(JobListing.objects.filter(placement_seat=self.seat).values_list("work_date", flat=True)),
                         [sunday, sunday + datetime.timedelta(days=1)])
        # Thursday evening: Friday is not a working day, so nothing for tomorrow; Saturday evening: Sunday is
        thursday = sunday + datetime.timedelta(days=4)
        self.assertEqual(days.generate(gaza(thursday, 20)), 1)  # Thursday itself (missing) is created, Friday is not
        self.assertFalse(JobListing.objects.filter(placement_seat=self.seat, work_date=thursday + datetime.timedelta(days=1)).exists())
        saturday = thursday + datetime.timedelta(days=2)
        self.assertEqual(days.generate(gaza(saturday, 20)), 1)  # next Sunday
        # a morning run creates nothing for tomorrow
        self.assertEqual(days.generate(gaza(saturday + datetime.timedelta(days=1), 8)), 0)
        # after the placement's last day nothing is created, and the seat completes
        after = self.placement.end_date + datetime.timedelta(days=1)
        before = JobListing.objects.filter(placement_seat=self.seat).count()
        days.generate(gaza(after, 20))
        self.assertEqual(JobListing.objects.filter(placement_seat=self.seat).count(), before)
        self.seat.refresh_from_db()
        self.placement.refresh_from_db()
        self.assertEqual((self.seat.status, self.placement.status), (SeatStatus.COMPLETED, PlacementStatus.ENDED))

    def test_only_active_seats_and_the_command(self):
        from io import StringIO
        from django.core.management import call_command
        self.assertEqual(self.seat.status, SeatStatus.OFFERED)
        out = StringIO()
        call_command("generate_placement_days", stdout=out)
        self.assertIn("created: 0", out.getvalue())
        self.assertFalse(JobListing.objects.filter(placement_seat=self.seat).exists())

    def test_a_seat_accepted_before_the_start_activates_on_the_start_day(self):
        today = timezone.localdate()
        start = self.working_day(5)
        future = placing.Placement.objects.get(pk=self.placement.pk)
        future.start_date = start
        future.end_date = start + datetime.timedelta(days=40)
        future.status = PlacementStatus.PUBLISHED
        future.save()
        data = self.accept(gaza(today, 9))
        self.assertEqual(data["status"], "ACCEPTED")
        self.assertEqual(data["days"], [])
        days.generate(gaza(start, 7))
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        self.assertTrue(JobListing.objects.filter(placement_seat=self.seat, work_date=start).exists())

    def test_the_setting_off_generates_nothing(self):
        self.accept(gaza(self.working_day(), 9))
        with override_settings(PLACEMENTS_ENABLED=False):
            self.assertEqual(days.generate(gaza(self.working_day(), 20)), 0)


class NeverBrowsedTests(DayBase):

    def setUp(self):
        super().setUp()
        self.day = self.working_day()
        self.accept(gaza(self.day, 9))
        self.listing = JobListing.objects.get(placement_seat=self.seat)
        self.admin = make_admin()

    @staticmethod
    def rows(response):
        data = response.json()
        return data["results"] if isinstance(data, dict) and "results" in data else data

    def test_generated_days_appear_in_no_listing_endpoint(self):
        ids = lambda r: [j["id"] for j in self.rows(r)]  # noqa: E731
        self.assertNotIn(str(self.listing.pk), ids(api(self.worker).get("/api/v1/jobs/")))
        self.assertNotIn(str(self.listing.pk), ids(api(self.host_user).get("/api/v1/jobs/")))
        self.assertNotIn(str(self.listing.pk), ids(api(self.admin).get("/api/v1/jobs/?status=FILLED")))
        self.assertNotIn(str(self.listing.pk), ids(api(self.admin).get(f"/api/v1/admin/businesses/{self.host.pk}/jobs/")))
        self.assertEqual(self.rows(api(self.worker).get("/api/v1/workers/applications/")), [])
        from reporting.views import _compute_pilot_summary
        self.assertEqual(_compute_pilot_summary()["published_jobs"], 0)

    def test_but_they_are_in_the_programme_records_and_the_seat_days(self):
        from programmes import ledger as L
        self.assertEqual(len(L.days(self.programme, today=self.day)), 1)  # the day may be ahead (a Friday run picks Sunday)
        data = api(self.worker).get(f"/api/v1/placements/seats/{self.seat.pk}/days/").json()
        self.assertEqual(data["days"][0]["state"], "UPCOMING")
        self.assertEqual(api(self.host_user).get(f"/api/v1/placements/seats/{self.seat.pk}/days/").status_code, 200)


class EachDayTests(DayBase):

    def setUp(self):
        super().setUp()
        self.day = self.working_day()
        self.accept(gaza(self.day, 9))
        self.task = Assignment.objects.get(job__placement_seat=self.seat)

    def test_attendance_done_confirmation_and_the_recorded_wage(self):
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.day, 8)):
            r = api(self.worker).post(f"/api/v1/assignments/{self.task.pk}/attendance/", {"work_date": self.day.isoformat()}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            r = api(self.host_user).patch(f"/api/v1/assignments/{self.task.pk}/attendance/{r.json()['id']}/confirm/")
            self.assertEqual(r.status_code, 200, r.content[:300])
            self.assertEqual(api(self.worker).get(f"/api/v1/placements/seats/{self.seat.pk}/days/").json()["days"][0]["state"], "ATTENDED")
            # the worker marks the day done: the wording asks for no wage
            task_json = api(self.worker).get(f"/api/v1/assignments/{self.task.pk}/").json()
            self.assertEqual(task_json["completion_label"], "أتممت يوم عملي")
            self.assertEqual(task_json["placement_seat_id"], self.seat.pk)
            r = api(self.worker).post(f"/api/v1/assignments/{self.task.pk}/completion/", {}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            from notifications.models import Notification
            note = Notification.objects.filter(recipient=self.host_user, notification_type="COMPLETION_SUBMITTED").latest("created_at")
            self.assertIn("أتمّ العامل يوم عمله", note.body)
            self.assertNotIn("يطلب أجره", note.body)
            self.assertEqual(api(self.worker).get(f"/api/v1/placements/seats/{self.seat.pk}/days/").json()["days"][0]["state"], "DONE")
            # the host confirms: the day is recorded, its wage pending until the period closes
            r = api(self.host_user).patch(f"/api/v1/assignments/{self.task.pk}/completion/confirm/")
            self.assertEqual(r.status_code, 200, r.content[:300])
        wage = WageObligation.objects.get(assignment=self.task)
        self.assertEqual(wage.status, WageObligationStatus.PENDING)
        self.assertEqual(wage.amount, 8000)
        end_of_month = self.day.replace(day=28) + datetime.timedelta(days=4)
        end_of_month = end_of_month - datetime.timedelta(days=end_of_month.day)
        self.assertEqual(wage.due_date, end_of_month + datetime.timedelta(days=self.programme.pay_grace_days))
        self.assertEqual(api(self.worker).get(f"/api/v1/placements/seats/{self.seat.pk}/days/").json()["days"][0]["state"], "RECORDED")
        worker_note = Notification.objects.filter(recipient=self.worker, notification_type="COMPLETION_CONFIRMED").latest("created_at")
        self.assertIn("سُجِّل يوم عملك", worker_note.body)
        # no same-day payment: declaring is refused, and the reminders and the admin's unpaid list leave it out
        r = api(self.host_user).post(f"/api/v1/wages/{wage.pk}/declare-payment/", {"transaction_reference": "X1"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "placement_period")
        WageObligation.objects.filter(pk=wage.pk).update(created_at=timezone.now() - datetime.timedelta(days=4))
        from notifications.views import _create_business_unpaid_reminders
        _create_business_unpaid_reminders(self.host_user)
        self.assertFalse(Notification.objects.filter(recipient=self.host_user, notification_type__startswith="WAGE_UNPAID").exists())
        admin = make_admin()
        self.assertEqual(api(admin).get("/api/v1/admin/disputes/unpaid-wages/").json(), [])

    def test_week_period_due_date_and_the_auto_confirm(self):
        self.programme.pay_period = PayPeriod.WEEK
        self.programme.pay_grace_days = 2
        self.programme.save()
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.day, 9)):
            api(self.worker).post(f"/api/v1/assignments/{self.task.pk}/completion/", {}, format="json")
        from assignments.views import _auto_confirm_pending
        _auto_confirm_pending(self.task, now=gaza(self.day, 9) + datetime.timedelta(hours=25))
        wage = WageObligation.objects.get(assignment=self.task)
        from programmes.ledger import week_start
        self.assertEqual(wage.due_date, week_start(self.day) + datetime.timedelta(days=6 + 2))
        self.assertEqual(CompletionRecord.objects.get(assignment=self.task).status, CompletionStatus.CONFIRMED)
        self.assertTrue(AuditEvent.objects.filter(action="completion_auto_confirmed").exists())

    def test_the_host_can_dispute_the_day_as_today(self):
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.day, 9)):
            api(self.worker).post(f"/api/v1/assignments/{self.task.pk}/completion/", {}, format="json")
            r = api(self.host_user).patch(f"/api/v1/assignments/{self.task.pk}/completion/dispute/",
                                          {"category": "WORK_INCOMPLETE", "reason": "لم يكتمل العمل"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.content[:300])
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
