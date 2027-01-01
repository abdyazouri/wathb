"""A generated placement day is never cancelled or edited one by one (placements.days.refusal): every daily endpoint that
changes a task or its opportunity refuses it for the worker, the host and the admin with the sentence that points to the
seat's own exits («الانسحاب من المقعد», «طلب إنهاء المقعد», an excuse on the seat page), and the endpoints whose own
status rules already keep a generated day out are pinned as such. Nothing here leaves a CANCELLED generated day."""
from django.test import override_settings
from django.urls import reverse

from assignments.models import Assignment, AssignmentStatus
from jobs.models import ApplicationStatus, JobListing, JobListingStatus
from moderation.models import Report, ReportReason, ReportStatus, ReportTarget
from placements import days
from placements.tests.helpers import api, make_admin
from placements.tests.test_days import DayBase, gaza


class DayGuardTests(DayBase):

    def setUp(self):
        super().setUp()
        self.admin = make_admin()
        first = self.working_day()
        self.accept(gaza(first, 9))
        # the next working day: before its work date, so the daily cancel rule alone would let it through
        self.day = days.next_working_day(self.placement, first)
        self.listing, created = days.ensure_day(self.seat, self.day)
        self.assertTrue(created)
        self.task = Assignment.objects.get(job=self.listing)
        self.application = self.task.application
        self.wage = self.listing.wage_amount

    def untouched(self):
        self.task.refresh_from_db()
        self.listing.refresh_from_db()
        self.application.refresh_from_db()
        self.assertEqual((self.task.status, self.listing.status, self.application.status, self.listing.wage_amount),
                         (AssignmentStatus.ACCEPTED, JobListingStatus.FILLED, ApplicationStatus.ACCEPTED, self.wage))
        self.assertFalse(Assignment.objects.filter(job__placement_seat__isnull=False,
                                                   status=AssignmentStatus.CANCELLED).exists())

    def refused(self, r, message):
        self.assertEqual(r.status_code, 400, r.content[:300])
        self.assertEqual((r.json().get("error"), r.json()["detail"]), ("placement_day", message))
        self.untouched()

    # ── the task's cancel ────────────────────────────────────────────────────────

    def test_the_worker_cannot_cancel_a_generated_day_and_is_pointed_to_the_seat(self):
        r = api(self.worker).post(reverse("assignment-cancel", args=[self.task.pk]), {"reason": "سفر"}, format="json")
        self.refused(r, days.NO_CANCEL["WORKER"])
        self.assertIn("«الانسحاب من المقعد»", r.json()["detail"])
        self.assertIn("عذرًا", r.json()["detail"])

    def test_the_host_cannot_cancel_a_generated_day_and_is_pointed_to_termination(self):
        r = api(self.host_user).post(reverse("assignment-cancel", args=[self.task.pk]), {"reason": "لا حاجة"},
                                     format="json")
        self.refused(r, days.NO_CANCEL["BUSINESS"])
        self.assertIn("«طلب إنهاء المقعد»", r.json()["detail"])

    def test_the_admin_cannot_cancel_a_generated_day_either(self):
        r = api(self.admin).post(reverse("assignment-cancel", args=[self.task.pk]), {"reason": "خطأ"}, format="json")
        self.refused(r, days.NO_CANCEL["ADMIN"])

    # ── the opportunity's cancel, edit and delete ────────────────────────────────

    def test_the_generated_opportunity_is_not_cancelled_by_the_host_or_the_admin(self):
        self.refused(api(self.host_user).post(reverse("job-cancel", args=[self.listing.pk]), {"reason": "x"},
                                              format="json"), days.NO_CANCEL["BUSINESS"])
        self.refused(api(self.admin).post(reverse("job-cancel", args=[self.listing.pk]), {"reason": "x"},
                                          format="json"), days.NO_CANCEL["ADMIN"])

    def test_the_generated_opportunity_is_not_edited_or_deleted(self):
        change = {"wage_amount": 1, "work_date": str(self.day)}
        self.refused(api(self.host_user).patch(reverse("job-detail", args=[self.listing.pk]), change, format="json"),
                     days.NO_EDIT["BUSINESS"])
        self.refused(api(self.host_user).put(reverse("job-detail", args=[self.listing.pk]), change, format="json"),
                     days.NO_EDIT["BUSINESS"])
        self.refused(api(self.admin).patch(reverse("job-detail", args=[self.listing.pk]), change, format="json"),
                     days.NO_EDIT["ADMIN"])
        r = api(self.host_user).delete(reverse("job-detail", args=[self.listing.pk]))
        self.assertEqual(r.status_code, 400, r.content[:300])
        self.assertIn(days.NO_EDIT["BUSINESS"], str(r.json()))
        self.assertTrue(JobListing.objects.filter(pk=self.listing.pk).exists())
        self.untouched()

    def test_a_report_about_a_generated_day_cannot_cancel_it(self):
        report = Report.objects.create(reporter=self.worker, target_type=ReportTarget.JOB, target_user=self.host_user,
                                       job=self.listing, reason=ReportReason.OTHER, note="بلاغ")
        r = api(self.admin).post(reverse("admin-report-resolve", args=[report.pk]), {"action": "cancel_job"},
                                 format="json")
        self.refused(r, days.NO_CANCEL["ADMIN"])
        report.refresh_from_db()
        self.assertEqual(report.status, ReportStatus.OPEN)

    # ── the endpoints a generated day never reaches by their own rules ───────────

    def test_the_application_and_publishing_endpoints_keep_a_generated_day_out_by_their_own_rules(self):
        action = reverse("application-action", args=[self.listing.pk, self.application.pk])
        self.assertEqual(api(self.worker).patch(action, {"action": "withdraw"}, format="json").status_code, 400)
        self.assertEqual(api(self.worker).delete(action).status_code, 400)
        for what in ("offer", "reject"):
            self.assertEqual(api(self.host_user).patch(action, {"action": what}, format="json").status_code, 400)
            self.assertEqual(api(self.admin).patch(reverse("admin-application-action",
                                                           args=[self.listing.pk, self.application.pk]),
                                                   {"action": what}, format="json").status_code, 400)
        # a browse or apply never sees the day; submit and the admin's publish want a draft, the day is FILLED
        self.assertEqual(api(self.worker).post(reverse("job-apply", args=[self.listing.pk])).status_code, 404)
        self.assertEqual(api(self.host_user).post(reverse("job-submit", args=[self.listing.pk])).status_code, 400)
        self.assertEqual(api(self.admin).post(reverse("admin-job-publish", args=[self.listing.pk]),
                                              {"expected_version": self.listing.version}, format="json").status_code, 400)
        self.untouched()

    def test_the_host_cannot_republish_a_generated_day(self):
        """FILLED may go back to PUBLISHED (a freed place), so the host's publish would re-announce the day: refused."""
        before = self.listing.published_at  # the generation moment
        self.refused(api(self.host_user).post(reverse("job-publish", args=[self.listing.pk])), days.NO_EDIT["BUSINESS"])
        self.assertEqual(JobListing.objects.get(pk=self.listing.pk).published_at, before)

    def test_an_ordinary_day_keeps_its_cancel(self):
        self.assertIsNone(days.refusal(JobListing(placement_seat=None), "WORKER"))

    def test_no_generated_day_can_exist_while_placements_are_off(self):
        """Production keeps PLACEMENTS_ENABLED off: the cycle generates nothing and the seat routes answer 404, so no
        generated day, hence no cancelled one, can exist there."""
        with override_settings(PLACEMENTS_ENABLED=False):
            self.assertEqual(days.generate(), 0)
            r = api(self.worker).post(f"/api/v1/placements/seats/{self.seat.pk}/accept/")
            self.assertEqual(r.status_code, 404)
