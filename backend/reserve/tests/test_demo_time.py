"""The demo service follows one clock. With the real date left six days before the week, the walk uses the same
buttons as the apps: the business's «تأكيد ودفع الأجر» and the worker's «أتممت يوم عملي واطلب أجري» work on the
demo's day (they refused before, on the real date), the wage is queued and sent, the worker acknowledges or says
«لم أستلم أجري», the week closes and a refund is asked and sent, all at the demo's moment. Production never installs
the shift (its time is untouched)."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import WorkerProfile
from assignments.models import Assignment, CompletionRecord, CompletionStatus
from jobs.models import JobApplication
from programmes.models import Institution
from reserve import demo, demo_time, money
from reserve.models import PayoutStatus, RefundStatus, ReserveRefund, ReserveSeat, ReserveWeek, WagePayout, WeekStatus
from reserve.tests.helpers import WeekFixture
from wages.models import WageObligation, WageObligationStatus

PASSWORD = "Worker-Pass-2026"


@override_settings(DEMO_MODE=True, RESERVED_WAGES_ENABLED=True)
class DemoClockWalkTests(WeekFixture, TestCase):
    def setUp(self):
        demo_time.install()
        self.addCleanup(demo_time.uninstall)
        self.real_today = timezone.localtime(demo_time.real_now()).date()
        self.admin = self.make_admin()
        self.bakery = self.business("مخبز السنابل", capacity=2, category="FOOD")
        self.bakery.is_test = True
        self.bakery.save(update_fields=["is_test"])
        self.p = demo.seed(Institution.objects.create(name="جمعية العرض"), self.bakery, self.admin)
        self.worker_user = self.worker()
        self.worker_user.set_password(PASSWORD)
        self.worker_user.save()
        WorkerProfile.objects.filter(user=self.worker_user).update(is_test=True)
        self.biz, self.wk, self.ad = APIClient(), APIClient(), APIClient()
        self.biz.force_authenticate(self.bakery.user)
        self.wk.force_authenticate(self.worker_user)
        self.ad.force_authenticate(self.admin)

    def move(self, step=None):
        from rest_framework.test import APIRequestFactory, force_authenticate
        from reserve.admin_api import DemoClockView
        request = APIRequestFactory().post("/x/", {"programme": self.p.pk}, format="json")
        force_authenticate(request, self.admin)
        data = DemoClockView.as_view()(request).data
        if step:
            self.assertEqual(data["step"], step, data)
        return data

    def body(self, day, title, wage=None):
        return {"title": title, "description": "د", "location_address": "غزة", "location_city": "غزة",
                "work_date": str(day), "start_time": "08:00", "end_time": "16:00", "num_workers_needed": 1,
                "wage_amount": wage or self.p.reference_daily_wage, "wage_currency": "ILS", "wage_basis": "PER_DAY"}

    def opportunity(self, day, title):
        body = self.body(day, title)
        r = self.biz.post("/api/v1/jobs/", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        job_id = r.data["id"]
        self.biz.post(f"/api/v1/jobs/{job_id}/submit/", {}, format="json")
        self.assertEqual(self.biz.post(f"/api/v1/jobs/{job_id}/publish/", {}, format="json").status_code, 200)
        self.assertEqual(self.wk.post(f"/api/v1/jobs/{job_id}/apply/", {"cover_note": ""}, format="json").status_code, 201)
        app = JobApplication.objects.get(job_id=job_id)
        self.assertEqual(self.ad.patch(f"/api/v1/admin/jobs/{job_id}/applications/{app.pk}/", {"action": "offer"},
                                       format="json").status_code, 200)
        task = Assignment.objects.get(job_id=job_id)
        self.assertEqual(self.wk.post(f"/api/v1/assignments/{task.pk}/accept/", {}, format="json").status_code, 200)
        return task

    def test_the_week_on_the_demo_clock_with_the_real_date_six_days_before(self):
        self.assertEqual((self.p.start_date - self.real_today).days, 6)
        self.move("request")
        seat = ReserveSeat.objects.get()
        money.record_topup(self.p, self.bakery, seat.requested, 0, timezone.localdate(), "DEMO-1", "0599111222",
                           "JAWWAL_PAY", self.admin)
        self.move("deadline")
        week = ReserveWeek.objects.get()
        self.assertEqual(week.status, WeekStatus.RUNNING)
        days = [week.first_day + datetime.timedelta(days=i) for i in range(7)]
        days = [d for d in days if d.weekday() != 4]

        # The opportunities of the three days, posted before the first one ends (after a day's 24 hours the clock
        # stands at the next day's end, as on the demo).
        # Before anyone applies, an unsupported one already shows (a typo in the wage, published on purpose).
        self.biz.post("/api/v1/jobs/", self.body(days[0], "بأجر آخر", wage=self.p.reference_daily_wage + 800),
                      format="json")
        r = self.biz.post("/api/v1/jobs/", self.body(days[0], "بأجر آخر", wage=self.p.reference_daily_wage + 800),
                          format="json")
        self.assertEqual(r.status_code, 201, r.data)
        lines = demo.state(self.p)["week"]["jobs"]
        self.assertEqual(len(lines), 1)
        self.assertIn("«بأجر آخر» · غير مدعومة · الفرصة: مسودة · لا عامل بعد", lines[0])
        self.assertIn(lines[0], demo.state(self.p)["week"]["payouts"])  # drawn by today's apps
        first = self.opportunity(days[0], "يوم ١")
        second = self.opportunity(days[1], "يوم ٢")
        third = self.opportunity(days[2], "يوم ٣")

        # Day 1: the server opens the completion at the day's end; the business confirms with its own button.
        self.move("day_end")
        self.assertEqual(CompletionRecord.objects.get(assignment=first).status, CompletionStatus.SUBMITTED)
        r = self.biz.post(f"/api/v1/assignments/{first.pk}/business-complete/", {}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)  # on the real date this was «قبل يوم العمل»
        payout = WagePayout.objects.get(obligation__assignment=first)
        self.assertEqual(payout.status, PayoutStatus.QUEUED)
        self.assertGreater(payout.due_at, demo_time.real_now() + datetime.timedelta(days=5))  # on the demo clock
        r = self.ad.post(f"/api/v1/admin/reserve/payouts/{payout.pk}/sent/", {"reference": "OUT-1"}, format="json")
        self.assertEqual(r.data["status"], "SENT")
        wage = WageObligation.objects.get(assignment=first)
        r = self.wk.post(f"/api/v1/wages/{wage.pk}/acknowledge/", {"password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(WageObligation.objects.get(pk=wage.pk).status, WageObligationStatus.VERIFIED_PAID)
        # The section names where each opportunity of the week is.
        row = next(j for j in demo.state(self.p)["week"]["jobs"] if "«يوم ١»" in j)
        self.assertIn(" · مدعومة · ", row)
        self.assertIn("الدفعة: حُوِّل", row)
        self.move("next_day")

        # Day 2: the worker asks for the wage with «أتممت يوم عملي»; 24 hours later it confirms; «لم أستلم أجري».
        self.move("day_end")  # the server opened it at the day's end, as if the worker had pressed
        r = self.wk.post(f"/api/v1/assignments/{second.pk}/completion/", {"notes": ""}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)  # the worker's own button, on the demo's day: no refusal
        self.move("next_day")
        payout = WagePayout.objects.get(obligation__assignment=second)
        self.ad.post(f"/api/v1/admin/reserve/payouts/{payout.pk}/sent/", {"reference": "OUT-2"}, format="json")
        wage = WageObligation.objects.get(assignment=second)
        r = self.wk.post(f"/api/v1/wages/{wage.pk}/dispute-payment/", {"reason": "لم يصل"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertEqual(WageObligation.objects.get(pk=wage.pk).status, WageObligationStatus.DISPUTED)
        # The admin: «الدفع لم يتم»; the wage goes back to the queue and is sent with a new reference.
        from wages.models import PaymentDeclaration
        declaration = PaymentDeclaration.objects.get(wage_obligation=wage)
        r = self.ad.post(f"/api/v1/wages/{wage.pk}/declarations/{declaration.pk}/verify/",
                         {"action": "reject", "review_notes": "التحويل لم يصل"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(WagePayout.objects.get(pk=payout.pk).status, PayoutStatus.QUEUED)
        r = self.ad.post(f"/api/v1/admin/reserve/payouts/{payout.pk}/sent/", {"reference": "OUT-3"}, format="json")
        self.assertEqual(r.data["status"], "SENT")

        # Day 3: the business answers «لم يتم العمل»; 24 hours later nothing confirms; the admin rules for it.
        self.move("day_end")
        r = self.biz.patch(f"/api/v1/assignments/{third.pk}/completion/dispute/",
                           {"category": "WORK_INCOMPLETE", "description": "لم يأتِ"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.move("next_day")
        self.assertEqual(CompletionRecord.objects.get(assignment=third).status, CompletionStatus.DISPUTED)
        self.assertFalse(WageObligation.objects.filter(assignment=third).exists())
        from disputes.models import Dispute, DisputeStatus
        dispute = Dispute.objects.get(assignment=third)
        r = self.ad.post(f"/api/v1/admin/disputes/{dispute.pk}/resolve/",
                         {"resolution_notes": "لم يحضر", "outcome": "business"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Dispute.objects.get(pk=dispute.pk).status, DisputeStatus.RESOLVED)
        self.assertGreater(Dispute.objects.get(pk=dispute.pk).resolved_at.date(), self.real_today + datetime.timedelta(days=6))

        # The rest of the week, then the close: the next week's request came on the way, as in production.
        while ReserveWeek.objects.get(pk=week.pk).status != WeekStatus.CLOSED:
            self.move()
        self.assertEqual(timezone.localtime(demo_time.real_now()).date(), self.real_today)  # the real date never moved
        self.assertGreater(timezone.localdate(), week.last_day)          # the server's date is the demo's

        # A refund asked by the business and sent by the admin, at the demo's moment.
        money.record_topup(self.p, self.bakery, 1000, 0, timezone.localdate(), "DEMO-2", "0599111222", "JAWWAL_PAY",
                           self.admin)
        r = self.biz.post("/api/v1/programmes/reserve/refund/", {"programme": self.p.pk}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        refund = ReserveRefund.objects.get(status=RefundStatus.DUE)
        self.assertGreater(refund.due_by.date(), self.real_today + datetime.timedelta(days=6))
        r = self.ad.post(f"/api/v1/admin/reserve/refunds/{refund.pk}/sent/", {"reference": "REF-1"}, format="json")
        self.assertEqual(r.data["status"], "SENT")



class ProductionClockTests(TestCase):
    def test_never_installed_outside_the_demo(self):
        from django.utils import timezone as tz
        self.assertFalse(demo_time.installed())
        self.assertLess(abs((tz.now() - demo_time.real_now()).total_seconds()), 1)
