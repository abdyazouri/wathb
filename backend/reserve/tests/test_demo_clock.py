"""The demo only (DEMO_MODE): walk a «وَثْب يدفع عنكم» programme's reserve cycle in one sitting with the admin's
button. Nothing of it is reachable in production (not routed; the view refuses); each move is audited; the real cycle
runs at each moment: the request, the deadline, the end of a work day (the completion opens), 24 hours later (it
confirms, the payout is queued), the week's close."""
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from assignments.models import Assignment, AssignmentStatus, CompletionRecord, CompletionStatus
from audit.models import AuditEvent
from jobs.models import ApplicationStatus, JobApplication
from notifications.models import Notification
from programmes.models import Institution
from reserve import demo, money
from reserve.admin_api import DemoClockView
from reserve.models import PayoutStatus, ReserveSeat, ReserveWeek, SeatStatus, WagePayout, WeekStatus
from reserve.tests.helpers import Fixture, WeekFixture

DEMO = override_settings(DEMO_MODE=True, RESERVED_WAGES_ENABLED=True, WATHB_MERCHANT_WALLET="0599000777")


class ProductionTests(TestCase):
    def test_not_routed_and_refused_outside_the_demo(self):
        with self.assertRaises(NoReverseMatch):
            reverse("admin-demo-reserve-clock")
        admin = Fixture().make_admin()
        request = APIRequestFactory().post("/x/", {"programme": 1}, format="json")
        force_authenticate(request, admin)
        self.assertEqual(DemoClockView.as_view()(request).status_code, 400)
        self.assertFalse(AuditEvent.objects.filter(action="demo_reserve_step").exists())


@DEMO
class DemoWalkTests(WeekFixture, TestCase):
    def setUp(self):
        self.admin = self.make_admin()
        self.bakery = self.business("مخبز السنابل", capacity=2, category="FOOD")
        self.p = demo.seed(Institution.objects.create(name="جمعية العرض"), self.bakery, self.admin)
        self.worker_user = self.worker()

    def move(self):
        request = APIRequestFactory().post("/x/", {"programme": self.p.pk}, format="json")
        force_authenticate(request, self.admin)
        r = DemoClockView.as_view()(request)
        self.assertEqual(r.status_code, 200, r.data)
        return r.data

    def test_one_week_from_the_request_to_the_close(self):
        self.assertEqual(demo.state(self.p)["next"]["step"], "request")
        self.assertEqual(self.move()["step"], "request")
        seat = ReserveSeat.objects.get()
        self.assertEqual(seat.status, SeatStatus.INVITED)
        self.assertTrue(Notification.objects.filter(recipient=self.bakery.user, notification_type="RESERVE_REQUEST"))
        money.record_topup(self.p, self.bakery, seat.requested, 0, timezone.localdate(), "DEMO-JP-1", "0599111222",
                           "JAWWAL_PAY", self.admin)  # the admin records the bakery's transfer
        self.assertEqual(self.move()["step"], "deadline")
        week = ReserveWeek.objects.get()
        self.assertEqual(week.status, WeekStatus.RUNNING)
        # The bakery's opportunity on the first work day, the worker accepted (in the app: publish, apply, offer).
        job = self.job_on(week.first_day)
        self.assertEqual(job.programme, self.p)
        self.assertEqual(self.move()["step"], "day_end")
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.SUBMITTED)  # opened by the server
        self.assertEqual(self.move()["step"], "next_day")
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.CONFIRMED)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)
        steps = []
        while ReserveWeek.objects.get(pk=week.pk).status != WeekStatus.CLOSED:  # the remaining days, then the close
            steps.append(self.move())
        self.assertEqual([s["step"] for s in steps].count("day_end"), week.work_days - 1)
        self.assertIn("إغلاق الأسبوع", steps[-1]["label"])  # 24 hours after the last work day
        self.assertEqual(ReserveWeek.objects.count(), 2)  # week 2 was requested while week 1 ran
        self.assertEqual(AuditEvent.objects.filter(action="demo_reserve_step").count(), 4 + len(steps))

    def test_off_without_the_reserved_balance(self):
        with self.settings(RESERVED_WAGES_ENABLED=False):
            request = APIRequestFactory().post("/x/", {"programme": self.p.pk}, format="json")
            force_authenticate(request, self.admin)
            r = DemoClockView.as_view()(request)
        self.assertEqual(r.status_code, 400)
        self.assertIn("RESERVED_WAGES_ENABLED", r.data["detail"])

    def job_on(self, day):
        job = self.job(self.bakery, day, wage=self.p.reference_daily_wage)
        app = JobApplication.objects.create(job=job, worker=self.worker_user, status=ApplicationStatus.ACCEPTED)
        Assignment.objects.create(job=job, worker=self.worker_user, application=app,
                                  terms_snapshot=job.material_terms_snapshot(), status=AssignmentStatus.ACCEPTED,
                                  accepted_at=timezone.now())
        return job
