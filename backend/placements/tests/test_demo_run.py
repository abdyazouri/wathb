"""Phase 9 (docs/PLACEMENTS.md, section 15, row 9): the whole life of one placement, driven through HTTP only, in the
order the people would live it, with the header X-Wathb-Placements: 1 on every app call. The Wathb admin acts in the
ops panel, the institution in its portal and its API, the host and the worker in the mobile API, and the scheduled
cycle (yawmiyati.cycle.run) runs at the hours it runs on the server. Every step asserts the state the spec names."""
import datetime
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import BusinessProfile, User
from adminweb.tests.helpers import PASSWORD, PHONE, make_admin, password_sign_in
from assignments.models import Assignment
from jobs.models import JobListing
from notifications.models import Notification
from placements import demo_seed, reporting
from placements.client import HEADER
from placements.models import (ExtensionStatus, PayExtensionRequest, PeriodPay, PeriodPayStatus, Placement, PlacementAbsence,
                               PlacementSeat, PlacementStatus, SeatStatus)
from placements.tests.helpers import MEMBER_PASSWORD, make_member, sign_in_member
from programmes import services as programme_services
from programmes.models import EligibleWorker, InstitutionKind, MemberRole, Programme, ProgrammeBusiness
from programmes.tests.helpers import HASH_KEY, make_business, make_worker
from wages.models import PaymentDeclaration, WageObligation
from yawmiyati import cycle

AWARE = {f"HTTP_{HEADER.upper().replace('-', '_')}": "1"}
PLACEMENTS = "/api/v1/placements/placements/"
SEATS = "/api/v1/placements/seats/"
PP = "/api/v1/placements/period-pays/"
WORKING = demo_seed.WORKING
gaza = demo_seed.gaza
WAGE = 8000  # agorot a day
SUPPORT = 2000  # the institution's share of a verified day


def app(user):
    """A mobile client that understands placements."""
    client = APIClient()
    client.force_authenticate(user)
    client.credentials(**AWARE)
    return client


def rows_of(response):
    data = response.json()
    return data["results"] if isinstance(data, dict) and "results" in data else data


def org_api(member):
    client = APIClient()
    login = client.post("/api/v1/org/auth/login/", {"email": member.user.email, "password": MEMBER_PASSWORD}, format="json")
    assert login.status_code == 200, login.content[:300]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.json()['access']}")
    return client


@override_settings(PLACEMENTS_ENABLED=True, ELIGIBILITY_HASH_KEY=HASH_KEY)
class PlacementLifeTests(TestCase):
    """One test, one story: the steps are numbered as in the phase 9 brief and each one asserts its state."""

    def setUp(self):
        self.admin = make_admin()
        self.institution = programme_services.create_institution(name="مؤسسة الأمل للتشغيل", kind=InstitutionKind.ASSOCIATION)
        self.host_user, self.host = make_business("+970599900002", name="مكتب هندسي")
        self.worker = make_worker("+970599900003", name="مهندسة")
        self.stranger = make_worker("+970599900004", name="عامل غير مدرج")
        # the story starts next month, so every date is ahead of the real clock
        today = datetime.date.today()
        self.month_a = demo_seed.month_start(today, -1)
        self.month_b = demo_seed.month_start(self.month_a, -1)
        self.month_c = demo_seed.month_start(self.month_b, -1)
        self.end_a, self.end_b = demo_seed.month_end(self.month_a), demo_seed.month_end(self.month_b)
        self.programme_end = demo_seed.month_end(self.month_c + datetime.timedelta(days=40))  # four months
        self.start = demo_seed.first_working_day(self.month_a)

    def at(self, day, hour=10, minute=0):
        return mock.patch("django.utils.timezone.now", return_value=gaza(day, hour, minute))

    def working(self, start, n):
        return list(demo_seed.working_days(start, start + datetime.timedelta(days=40)))[:n]

    def record(self, day, assignment_id):
        """The day's three app calls: the worker attends, finishes, the host confirms."""
        with self.at(day, 8, 10):
            r = app(self.worker).post(f"/api/v1/assignments/{assignment_id}/attendance/", {"work_date": day.isoformat()}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
        with self.at(day, 14, 5):
            r = app(self.worker).post(f"/api/v1/assignments/{assignment_id}/completion/", {}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
        with self.at(day, 14, 30):
            r = app(self.host_user).patch(f"/api/v1/assignments/{assignment_id}/completion/confirm/")
            self.assertEqual(r.status_code, 200, r.content[:300])

    def day_of(self, seat_id, day):
        """The seat's day row for a date, from the worker's calendar."""
        r = app(self.worker).get(f"{SEATS}{seat_id}/days/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        return next(d for d in r.json()["days"] if d["work_date"] == day.isoformat())

    def run_cycle_through(self, first, last, hours=(7, 15)):
        """The scheduled cycle, morning and afternoon, every day of the span."""
        day = first
        while day <= last:
            for hour in hours:
                cycle.run(gaza(day, hour))
            day += datetime.timedelta(days=1)

    def test_the_whole_life_of_a_placement(self):
        # 1. The Wathb admin creates the placement programme in the ops panel, adds the host and sets its kind.
        password_sign_in(self, PHONE, PASSWORD)
        r = self.client.post("/ops/programmes/new/", {
            "name": "برنامج تشغيل ممتد (اختبار)", "institution": self.institution.pk, "kind": "PLACEMENT", "category": "CONSTRUCTION",
            "start_date": self.month_a.isoformat(), "end_date": self.programme_end.isoformat(),
            "reference_daily_wage": "80", "support_per_day": "20", "support_budget": "30000", "operating_days_per_week": "5",
            "funding_path": "INSTITUTION_INDIRECT", "payer": "INSTITUTION", "eligibility": "LIST", "worker_visibility": "pseudonymised",
            "pay_period": "MONTH", "pay_grace_days": "3", "absence_threshold_days": "3", "daily_hours_cap": "8",
            "weekly_hours_cap": "45", "retention_months": "3", "mou_signed": "1"})
        programme = Programme.objects.get(name="برنامج تشغيل ممتد (اختبار)")
        self.assertEqual(r["Location"], f"/ops/programmes/{programme.pk}/")
        self.assertEqual((programme.kind, programme.eligibility, programme.payer, programme.pay_period, programme.pay_grace_days,
                          programme.absence_threshold_days, programme.support_rate), ("PLACEMENT", "LIST", "INSTITUTION", "MONTH", 3, 3, SUPPORT))
        r = self.client.post(f"/ops/programmes/{programme.pk}/businesses/", {"action": "add", "business": self.host.pk,
                                                                             "joined_on": self.month_a.isoformat()})
        self.assertEqual(r.status_code, 302, r.content[:300])
        self.assertTrue(ProgrammeBusiness.objects.filter(programme=programme, business=self.host).exists())
        r = self.client.post(f"/ops/people/businesses/{self.host.pk}/", {"action": "host_kind", "host_kind": "COMPANY"})
        self.assertEqual(r.status_code, 302, r.content[:300])
        self.assertEqual(BusinessProfile.objects.get(pk=self.host.pk).host_kind, "COMPANY")
        self.client.logout()

        # 2. The institution's manager adds the list in the portal: one row, matched to the registered worker.
        manager = make_member(programme, MemberRole.MANAGER, email="manager@amal.org")
        sign_in_member(self.client, manager)
        upload = SimpleUploadedFile("list.csv", "phone,ref\n0599900003,REF-001\n".encode(), content_type="text/csv")
        r = self.client.post(reverse("programmes:workers"), {"file": upload})
        self.assertEqual(r.status_code, 200, r.content[:300])
        listed = EligibleWorker.objects.get(programme=programme, worker=self.worker)
        self.assertEqual(listed.reference, "REF-001")
        self.assertIsNotNone(listed.pseudonym)
        self.client.logout()

        # 3. The host posts a placement inside the programme and publishes it; only the listed worker sees it.
        body = {"programme": programme.pk, "title": "مهندس موقع", "description": "إشراف", "category": "CONSTRUCTION",
                "speciality": "ENGINEERING", "location_address": "شارع الرشيد", "location_city": "غزة",
                "start_date": self.start.isoformat(), "end_date": self.programme_end.isoformat(), "working_weekdays": WORKING,
                "start_time": "08:00", "end_time": "14:00", "daily_wage": WAGE, "seat_count": 1}
        with self.at(self.start - datetime.timedelta(days=7)):
            r = app(self.host_user).post(PLACEMENTS, body, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            placement = Placement.objects.get(pk=r.json()["id"])
            self.assertEqual(placement.status, PlacementStatus.DRAFT)
            r = app(self.host_user).post(f"{PLACEMENTS}{placement.pk}/publish/")
            self.assertEqual((r.status_code, r.json()["status"]), (200, PlacementStatus.PUBLISHED))
            self.assertEqual([p["id"] for p in app(self.worker).get(PLACEMENTS).json()], [placement.pk])
            self.assertEqual(app(self.stranger).get(f"{PLACEMENTS}{placement.pk}/").status_code, 404)
            self.assertEqual(app(self.stranger).get(PLACEMENTS).json(), [])

        # 4. The worker applies, the host offers, the worker accepts once: terms and wallet frozen for the seat.
        with self.at(self.start - datetime.timedelta(days=5)):
            r = app(self.worker).post(f"{PLACEMENTS}{placement.pk}/apply/", {"cover_note": "أرغب"}, format="json")
            self.assertEqual((r.status_code, r.json()["status"]), (201, "PENDING"))
            application_id = r.json()["id"]
            r = app(self.host_user).post(f"{PLACEMENTS}{placement.pk}/applications/{application_id}/offer/")
            self.assertEqual((r.status_code, r.json()["status"]), (200, "OFFERED"))
            seat = PlacementSeat.objects.get(placement=placement, worker=self.worker)
            self.assertEqual(seat.status, SeatStatus.OFFERED)
            r = app(self.worker).post(f"{SEATS}{seat.pk}/accept/")
            self.assertEqual((r.status_code, r.json()["status"]), (200, SeatStatus.ACCEPTED))
            seat.refresh_from_db()
            self.assertEqual((seat.terms_snapshot["daily_wage"], seat.terms_snapshot["pay_period"], seat.terms_snapshot["pay_grace_days"]),
                             (WAGE, "MONTH", 3))
            self.assertEqual((seat.payee_wallet, seat.payee_wallet_provider), (self.worker.phone, "JAWWAL_PAY"))
            self.assertEqual(app(self.worker).post(f"{SEATS}{seat.pk}/accept/").json()["error"], "not_offered")

        # 5. The cycle on the start day: the placement runs, the seat is active, the first day exists, hidden from the lists.
        cycle.run(gaza(self.start, 7))
        placement.refresh_from_db()
        seat.refresh_from_db()
        self.assertEqual((placement.status, seat.status), (PlacementStatus.RUNNING, SeatStatus.ACTIVE))
        day1 = JobListing.objects.get(placement_seat=seat, work_date=self.start)
        task1 = Assignment.objects.get(job=day1)
        with self.at(self.start, 7, 30):
            self.assertEqual(self.day_of(seat.pk, self.start)["state"], "UPCOMING")
            self.assertNotIn(str(day1.pk), [j["id"] for j in rows_of(app(self.worker).get("/api/v1/jobs/"))])
            plain = APIClient()
            plain.force_authenticate(self.worker)
            self.assertNotIn(str(task1.pk), [a["id"] for a in rows_of(plain.get("/api/v1/assignments/"))])
            mine = next(a for a in rows_of(app(self.worker).get("/api/v1/assignments/")) if a["id"] == str(task1.pk))
            self.assertEqual((mine["placement_seat_id"], mine["completion_label"]), (seat.pk, "أتممت يوم عملي"))

        # 6. Day one: attendance, «أتممت يوم عملي», the host confirms: a recorded day with its wage due after the period.
        self.record(self.start, task1.pk)
        wage1 = WageObligation.objects.get(assignment=task1)
        self.assertEqual((wage1.status, wage1.due_date), ("PENDING", self.end_a + datetime.timedelta(days=3)))
        with self.at(self.start, 15):
            self.assertEqual(self.day_of(seat.pk, self.start)["state"], "RECORDED")

        # 7. Day two: nobody comes; the cycle marks it absent after the hours; the worker adds an excuse.
        days_a = self.working(self.start, 5)
        day2 = days_a[1]
        self.run_cycle_through(self.start + datetime.timedelta(days=1), day2)
        absence = PlacementAbsence.objects.get(seat=seat, work_date=day2)
        self.assertFalse(absence.excused)
        self.assertFalse(WageObligation.objects.filter(assignment__job__placement_seat=seat, assignment__job__work_date=day2).exists())
        with self.at(day2, 19):
            self.assertEqual(self.day_of(seat.pk, day2)["state"], "ABSENT")
            r = app(self.worker).post(f"/api/v1/placements/absences/{absence.pk}/excuse/", {"kind": "ILLNESS", "note": "حمى"}, format="json")
            self.assertEqual((r.status_code, r.json()["excused"]), (200, True))
            self.assertEqual(self.day_of(seat.pk, day2)["state"], "EXCUSED")
            absences = app(self.host_user).get(f"{SEATS}{seat.pk}/absences/").json()
            self.assertEqual((absences["unexcused_streak"], absences["may_request_termination"]), ([], False))

        # 8. Three more recorded days; the period closes the day after the month ends: one amount, one due date.
        for day in days_a[2:5]:
            self.run_cycle_through(day, day, hours=(7,))
            task = Assignment.objects.get(job__placement_seat=seat, job__work_date=day)
            self.record(day, task.pk)
            cycle.run(gaza(day, 15))
        # through the last day of the month, then the morning of the first: the period closes, the day of the first is
        # generated but its hours have not ended (the worker records it in step 11; an absent day is never recorded)
        self.run_cycle_through(days_a[4] + datetime.timedelta(days=1), self.month_b - datetime.timedelta(days=1))
        cycle.run(gaza(self.month_b, 7))
        pay1 = PeriodPay.objects.get(seat=seat, period_start=self.month_a)
        self.assertEqual((pay1.status, pay1.days.count(), pay1.total_amount, pay1.due_date),
                         (PeriodPayStatus.DUE, 4, 4 * WAGE, self.end_a + datetime.timedelta(days=3)))
        with self.at(self.month_b, 16):
            listed = app(self.host_user).get(f"{PP}?seat={seat.pk}").json()
            self.assertEqual([(p["id"], p["status"], p["days_count"]) for p in listed if p["period_start"] == self.month_a.isoformat()],
                             [(pay1.pk, "DUE", 4)])
        self.assertTrue(Notification.objects.filter(recipient=self.worker, notification_type="WAGE_DUE", related_model="PeriodPay",
                                                    related_id=str(pay1.pk)).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.host_user, notification_type="WAGE_DUE", related_id=str(pay1.pk)).exists())

        # 9. The host records one transfer for the period; every covered day waits for the worker; no per-day acknowledgement.
        with self.at(self.month_b + datetime.timedelta(days=1), 11):
            r = app(self.host_user).post(f"{PP}{pay1.pk}/declare/", {"transaction_reference": "TEST-E2E-0001"}, format="json")
            self.assertEqual((r.status_code, r.json()["status"]), (200, "AWAITING_ACK"))
            wages1 = WageObligation.objects.filter(period_pay_day__period_pay=pay1)
            self.assertEqual(set(wages1.values_list("status", flat=True)), {"AWAITING_ACK"})
            self.assertEqual(PaymentDeclaration.objects.filter(wage_obligation__in=wages1).count(), 4)
            self.assertEqual(set(PaymentDeclaration.objects.filter(wage_obligation__in=wages1).values_list("transaction_reference", flat=True)),
                             {"TEST-E2E-0001"})
            r = app(self.worker).post(f"/api/v1/wages/{wages1.first().pk}/acknowledge/")
            self.assertEqual((r.status_code, r.json()["error"]), (400, "placement_period"))

        # 10. The worker confirms once: every day verified; support owed in the weekly ledger and the period statement.
        with self.at(self.month_b + datetime.timedelta(days=2), 18):
            r = app(self.worker).post(f"{PP}{pay1.pk}/confirm/", {}, format="json")
            self.assertEqual((r.status_code, r.json()["status"]), (200, "VERIFIED"))
        self.assertEqual(set(WageObligation.objects.filter(period_pay_day__period_pay=pay1).values_list("status", "proof_level")),
                         {("VERIFIED_PAID", "WORKER_ACK")})
        for day in (self.start, *days_a[2:5]):
            with self.at(self.month_b + datetime.timedelta(days=2), 19):
                self.assertEqual(self.day_of(seat.pk, day)["state"], "VERIFIED")
        with self.at(self.month_b + datetime.timedelta(days=2), 19):
            weeks = org_api(manager).get(f"/api/v1/org/programmes/{programme.pk}/statements/").json()["weeks"]
            lines = [line for week in weeks for line in week["lines"] if line["business_id"] == self.host.pk]
            self.assertEqual(sum(line["verified_days"] for line in lines), 4)
            self.assertEqual(sum(line["amount_due"]["amount"] for line in lines), 4 * SUPPORT)
            sign_in_member(self.client, manager)
            csv_text = self.client.get(reverse("programmes:period-statement-csv") + f"?period={self.month_a.isoformat()}").content.decode("utf-8-sig")
            self.assertIn(f"{self.month_a.isoformat()},{self.end_a.isoformat()},مكتب هندسي,4,0,0,{4 * WAGE},{4 * SUPPORT}", csv_text)
            self.assertIn(f"TOTAL,4,0,0,{4 * WAGE},{4 * SUPPORT}", csv_text)
            statement = reporting.period_statement(programme, self.month_a, self.end_a)
            self.assertEqual((statement["totals"]["verified_days"], statement["totals"]["support_owed"]), (4, 4 * SUPPORT))
            self.client.logout()

        # 11. A second period: two recorded days, an extension the institution approves, then late anyway: the seat pauses,
        #     the host pays, the pause lifts, and the days missed are never created.
        days_b = self.working(self.month_b, 2)
        for day in days_b:
            self.run_cycle_through(day, day, hours=(7,))
            task = Assignment.objects.get(job__placement_seat=seat, job__work_date=day)
            self.record(day, task.pk)
            cycle.run(gaza(day, 15))
        # the worker stops coming: the untouched days become absences; the host does not ask to end the seat
        self.run_cycle_through(days_b[1] + datetime.timedelta(days=1), self.month_c)
        pay2 = PeriodPay.objects.get(seat=seat, period_start=self.month_b)
        self.assertEqual((pay2.status, pay2.days.count(), pay2.total_amount), (PeriodPayStatus.DUE, 2, 2 * WAGE))
        due2 = self.end_b + datetime.timedelta(days=3)
        self.assertEqual(pay2.due_date, due2)
        until = due2 + datetime.timedelta(days=5)
        with self.at(self.month_c + datetime.timedelta(days=1), 10):
            r = app(self.host_user).post(f"{PP}{pay2.pk}/extension/", {"reason_kind": "CASH_SHORTAGE", "requested_until": until.isoformat(),
                                                                    "note": "تأخر تحصيل"}, format="json")
            self.assertEqual((r.status_code, r.json()["status"], r.json()["decider"]), (201, "PENDING", "INSTITUTION"))
            request_id = r.json()["id"]
            # a technical decision is not the admin's here: the institution decides through its API
            self.assertEqual(app(self.admin).post(f"/api/v1/placements/extension-requests/{request_id}/approve/").json()["error"], "not_admin_turn")
            r = org_api(manager).post(f"/api/v1/org/extension-requests/{request_id}/approve/", {"note": "مرة واحدة"}, format="json")
            self.assertEqual(r.status_code, 200, r.content[:300])
        req = PayExtensionRequest.objects.get(pk=request_id)
        pay2.refresh_from_db()
        self.assertEqual((req.status, req.decided_as, pay2.extended_until, pay2.effective_due_date), (ExtensionStatus.APPROVED, "INSTITUTION", until, until))
        self.assertTrue(Notification.objects.filter(recipient=self.worker, related_model="PayExtensionRequest", related_id=str(req.pk)).count() >= 2)
        # nothing is paid by the new date either: late, the seat pauses, everyone is told the same day
        self.run_cycle_through(self.month_c + datetime.timedelta(days=2), until + datetime.timedelta(days=1))
        pay2.refresh_from_db()
        seat.refresh_from_db()
        late_day = until + datetime.timedelta(days=1)
        self.assertEqual((pay2.status, pay2.late_since, seat.status), (PeriodPayStatus.LATE, late_day, SeatStatus.PAUSED_UNPAID))
        self.assertTrue(Notification.objects.filter(recipient=self.admin, notification_type="WAGE_DUE", related_id=str(pay2.pk)).exists())
        late_note = Notification.objects.filter(recipient=self.worker, notification_type="WAGE_DUE", related_id=str(pay2.pk)).order_by("-created_at").first()
        self.assertIsNotNone(late_note)
        self.assertIn("تأخر", late_note.title + late_note.body)
        from fund.models import OutboxEmail
        self.assertTrue(OutboxEmail.objects.filter(to_email=manager.user.email, kind="placements").exists())  # the members' late-pay email
        with self.at(late_day, 20):
            shown = app(self.worker).get(f"{PP}{pay2.pk}/").json()
            self.assertEqual(shown["status"], "LATE")
            self.assertIn("تأخر", shown["late_message"])  # the plain late message, with the date, for the worker
        # three more days paused: no day record is created
        paused_span = [late_day + datetime.timedelta(days=i) for i in range(1, 4)]
        self.run_cycle_through(paused_span[0], paused_span[-1])
        self.assertFalse(JobListing.objects.filter(placement_seat=seat, work_date__in=paused_span).exists())
        # the host pays: the pause lifts from tomorrow; the missed days stay uncreated; the worker confirms once
        pay_day = paused_span[-1]
        with self.at(pay_day, 11):
            r = app(self.host_user).post(f"{PP}{pay2.pk}/declare/", {"transaction_reference": "TEST-E2E-0002"}, format="json")
            self.assertEqual((r.status_code, r.json()["status"]), (200, "AWAITING_ACK"))
        seat.refresh_from_db()
        self.assertEqual((seat.status, seat.generate_from), (SeatStatus.ACTIVE, pay_day + datetime.timedelta(days=1)))
        resume = demo_seed.first_working_day(pay_day + datetime.timedelta(days=1))
        self.run_cycle_through(pay_day + datetime.timedelta(days=1), resume, hours=(7,))
        self.assertTrue(JobListing.objects.filter(placement_seat=seat, work_date=resume).exists())
        self.assertFalse(JobListing.objects.filter(placement_seat=seat, work_date__gt=days_b[1], work_date__lt=resume,
                                                   work_date__in=paused_span).exists())
        with self.at(resume, 18):
            r = app(self.worker).post(f"{PP}{pay2.pk}/confirm/", {}, format="json")
            self.assertEqual((r.status_code, r.json()["status"]), (200, "VERIFIED"))
        self.assertEqual(set(WageObligation.objects.filter(period_pay_day__period_pay=pay2).values_list("status", flat=True)), {"VERIFIED_PAID"})

        # 12. The final report: recorded versus verified, the absence and its excuse, the late pay, the extension.
        with self.at(resume, 19):
            numbers = reporting.report_numbers(programme)
            # recorded and verified as two numbers: every recorded day of both periods is verified now
            self.assertEqual((numbers["recorded"], numbers["verified"], numbers["other_proof"]), (0, 6, 0))
            self.assertEqual((numbers["late_pays"], numbers["late_pays_open"]), (1, 0))
            totals = numbers["extensions"]["totals"]
            self.assertEqual((totals["requests"], totals["approved"], totals["decided_by_institution"], totals["days_granted"]), (1, 1, 1, 5))
            self.assertEqual(numbers["extensions"]["by_host"][0]["host"], "مكتب هندسي")
            self.assertGreaterEqual(numbers["absent"], 1)
            self.assertEqual((numbers["excused"], numbers["withdrawals"], numbers["terminations"]), (1, 0, 0))
            sign_in_member(self.client, manager)
            r = self.client.get(reverse("programmes:reports") + f"?month={self.month_b.isoformat()}")
            self.assertEqual(r.status_code, 200)
            html = r.content.decode()
            for text in ("متأخر", "تمديد", "غياب"):
                self.assertIn(text, html)
            r = self.client.get(reverse("programmes:dashboard"))
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("مهندسة", html)  # pseudonyms everywhere
