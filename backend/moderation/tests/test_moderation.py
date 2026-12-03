"""Reports and blocks (Google Play UGC): who may do what, what a block hides both ways, that agreed work is
never touched, test-data isolation, the admin's «البلاغات», and the audit log."""
import datetime

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from assignments.models import Assignment, AssignmentStatus
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeCategory
from jobs.models import ApplicationStatus, JobApplication, JobListingStatus
from jobs.tests.test_jobs import make_business, make_job, make_worker
from moderation.models import Block, Report, ReportStatus
from notifications.models import Notification
from wages.models import PaymentDeclaration, PaymentDeclarationStatus, WageObligation, WageObligationStatus

REASON = "FAKE_OR_SCAM"


def rows(response):
    data = response.data
    return data["results"] if isinstance(data, dict) and "results" in data else data


class ModerationBase(APITestCase):

    def setUp(self):
        self.biz_user, self.biz = make_business("+970599019001")
        self.other_biz_user, self.other_biz = make_business("+970599019002")
        self.worker = make_worker("+970599019003", is_verified=True)
        self.other_worker = make_worker("+970599019004", is_verified=True)
        self.job = make_job(self.biz, title="فرصة المخبز", status=JobListingStatus.PUBLISHED, num_workers_needed=3)
        self.second_job = make_job(self.biz, title="فرصة ثانية", status=JobListingStatus.PUBLISHED, num_workers_needed=3)
        self.other_job = make_job(self.other_biz, title="فرصة أخرى", status=JobListingStatus.PUBLISHED)
        # Open: a pending application and a pending offer. Agreed: an accepted task with its wage, a
        # payment declaration, a dispute and a wage reminder.
        self.pending = JobApplication.objects.create(job=self.job, worker=self.worker)
        self.offered = JobApplication.objects.create(job=self.second_job, worker=self.worker, status=ApplicationStatus.OFFERED)
        self.offer = Assignment.objects.create(job=self.second_job, worker=self.worker, application=self.offered,
                                               terms_snapshot={}, status=AssignmentStatus.OFFERED)
        past = make_job(self.biz, title="يوم سابق", status=JobListingStatus.COMPLETED,
                        work_date=datetime.date.today() - datetime.timedelta(days=2))
        agreed_app = JobApplication.objects.create(job=past, worker=self.worker, status=ApplicationStatus.ACCEPTED)
        self.task = Assignment.objects.create(job=past, worker=self.worker, application=agreed_app,
                                              terms_snapshot={}, status=AssignmentStatus.ACCEPTED)
        self.wage = WageObligation.objects.create(assignment=self.task, amount=5000, currency="ILS",
                                                  due_date=past.work_date, status=WageObligationStatus.AWAITING_ACK)
        self.declaration = PaymentDeclaration.objects.create(
            wage_obligation=self.wage, declared_amount=5000, currency="ILS", payment_date=past.work_date,
            payment_method="JAWWAL_PAY", declared_by=self.biz_user, status=PaymentDeclarationStatus.SUBMITTED)
        self.dispute = Dispute.objects.create(category=DisputeCategory.OTHER, assignment=self.task,
                                              raised_by=self.worker, description="خلاف")
        self.job_note = Notification.objects.create(recipient=self.worker, notification_type="JOB_OFFER", title="عرض",
                                                    body="", related_model="JobListing", related_id=str(self.second_job.pk))
        self.agreed_note = Notification.objects.create(recipient=self.worker, notification_type="JOB_OFFER", title="مهمة",
                                                       body="", related_model="JobListing", related_id=str(past.pk))
        self.wage_note = Notification.objects.create(recipient=self.worker, notification_type="WAGE_DUE", title="أجر",
                                                     body="", related_model="WageObligation", related_id=str(self.wage.pk))

    def as_user(self, user):
        self.client.force_authenticate(user=user)

    def agreed_state(self):
        self.task.refresh_from_db(); self.wage.refresh_from_db(); self.declaration.refresh_from_db(); self.dispute.refresh_from_db()
        return (self.task.status, self.wage.status, self.wage.amount, self.declaration.status, self.dispute.status)

    def worker_job_titles(self):
        self.as_user(self.worker)
        return {row["title"] for row in rows(self.client.get(reverse("job-list")))}

    def applicant_names(self, job):
        self.as_user(self.biz_user)
        return {row["id"] for row in rows(self.client.get(reverse("job-applications", args=[job.pk])))}


class PermissionTests(ModerationBase):

    def test_anonymous_and_admin_cannot_report_or_block(self):
        self.assertEqual(self.client.post(reverse("report-create"), {}).status_code, status.HTTP_401_UNAUTHORIZED)
        admin = User.objects.create_user("+970599019009", "P@ss1234", role=Role.ADMIN, is_staff=True)
        self.as_user(admin)
        self.assertEqual(self.client.post(reverse("report-create"), {"job": str(self.job.pk), "reason": REASON},
                                          format="json").status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(reverse("block-list")).status_code, status.HTTP_403_FORBIDDEN)

    def test_only_admins_see_and_resolve_reports(self):
        for user in (self.worker, self.biz_user):
            self.as_user(user)
            self.assertEqual(self.client.get(reverse("admin-report-list")).status_code, status.HTTP_403_FORBIDDEN)

    def test_a_business_cannot_block_directly(self):
        self.as_user(self.biz_user)
        response = self.client.post(reverse("block-list"), {"job": str(self.job.pk)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Block.objects.exists())

    def test_reason_and_note_are_checked(self):
        self.as_user(self.worker)
        for body in ({"job": str(self.job.pk), "reason": "BAD"},
                     {"job": str(self.job.pk), "reason": REASON, "note": "x" * 501},
                     {"job": "not-a-uuid", "reason": REASON}):
            with self.subTest(body=body):
                self.assertIn(self.client.post(reverse("report-create"), body, format="json").status_code,
                              (status.HTTP_400_BAD_REQUEST, status.HTTP_404_NOT_FOUND))
        self.assertFalse(Report.objects.exists())

    def test_a_business_reports_only_its_own_applicants(self):
        foreign = JobApplication.objects.create(job=self.other_job, worker=self.other_worker)
        self.as_user(self.biz_user)
        response = self.client.post(reverse("report-create"), {"application": str(foreign.pk), "reason": REASON},
                                    format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_only_the_blocker_can_unblock(self):
        block = Block.objects.create(blocker=self.worker, blocked=self.biz_user)
        self.as_user(self.biz_user)
        self.assertEqual(self.client.delete(reverse("block-delete", args=[block.pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertTrue(Block.objects.filter(pk=block.pk).exists())


class WorkerReportTests(ModerationBase):

    def test_reporting_an_opportunity(self):
        self.as_user(self.worker)
        response = self.client.post(reverse("report-create"),
                                    {"job": str(self.job.pk), "reason": REASON, "note": "يطلب دفع رسوم"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["detail"], "وصل بلاغك، وسيراجعه فريق وَثْب.")
        report = Report.objects.get()
        self.assertEqual((report.target_type, report.target_user, report.job, report.status, report.blocked),
                         ("JOB", self.biz_user, self.job, ReportStatus.OPEN, False))
        self.assertTrue(AuditEvent.objects.filter(action="report_created", object_id=str(report.pk)).exists())
        # A report alone hides nothing.
        self.assertIn("فرصة المخبز", self.worker_job_titles())


class WorkerBlocksBusinessTests(ModerationBase):

    def block(self):
        self.as_user(self.worker)
        response = self.client.post(reverse("block-list"), {"job": str(self.job.pk)}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def test_the_business_disappears_for_the_worker(self):
        before = self.agreed_state()
        self.block()
        self.assertEqual(self.worker_job_titles(), {"فرصة أخرى"})
        self.as_user(self.worker)
        self.assertEqual(self.client.get(reverse("job-detail", args=[self.job.pk])).status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(reverse("job-apply", args=[self.job.pk]), {}, format="json").status_code,
                         status.HTTP_404_NOT_FOUND)
        notes = {row["id"] for row in rows(self.client.get(reverse("notification-list")))}
        self.assertNotIn(str(self.job_note.pk), notes)       # about a blocked business's opportunity
        self.assertIn(str(self.agreed_note.pk), notes)       # about agreed work: stays
        self.assertIn(str(self.wage_note.pk), notes)         # wage reminder: stays
        self.assertEqual(self.agreed_state(), before)

    def test_open_applications_withdrawn_offer_declined_and_the_business_no_longer_sees_him(self):
        self.block()
        self.pending.refresh_from_db(); self.offered.refresh_from_db(); self.offer.refresh_from_db()
        self.assertEqual(self.pending.status, ApplicationStatus.WITHDRAWN)
        self.assertEqual(self.offered.status, ApplicationStatus.WITHDRAWN)
        self.assertEqual(self.offer.status, AssignmentStatus.DECLINED)
        self.assertEqual(self.applicant_names(self.job), set())
        # His agreed task is still on the business's tasks.
        self.as_user(self.biz_user)
        self.assertIn(str(self.task.pk), {row["id"] for row in rows(self.client.get(reverse("assignment-list")))})

    def test_listing_and_unblocking(self):
        self.block()
        again = self.client.post(reverse("block-list"), {"job": str(self.second_job.pk)}, format="json")
        self.assertEqual(again.status_code, status.HTTP_200_OK)  # same business: one block
        listed = self.client.get(reverse("block-list")).data
        self.assertEqual([(row["name"], row["role"]) for row in listed], [("Test Co", "BUSINESS")])
        self.assertEqual(self.client.delete(reverse("block-delete", args=[listed[0]["id"]])).status_code,
                         status.HTTP_204_NO_CONTENT)
        self.assertIn("فرصة المخبز", self.worker_job_titles())
        actions = set(AuditEvent.objects.values_list("action", flat=True))
        self.assertTrue({"block_created", "block_removed"} <= actions)


class BusinessReportsWorkerTests(ModerationBase):

    def report(self, application, block):
        self.as_user(self.biz_user)
        response = self.client.post(reverse("report-create"), {"application": str(application.pk), "reason": "HARASSMENT",
                                                               "note": "", "block": block}, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return response

    def test_report_without_blocking_hides_nothing(self):
        self.report(self.pending, block=False)
        self.assertFalse(Block.objects.exists())
        self.assertEqual(self.applicant_names(self.job), {str(self.pending.pk)})

    def test_report_with_blocking_works_both_ways_and_leaves_agreed_work(self):
        before = self.agreed_state()
        self.report(self.pending, block=True)
        report = Report.objects.get()
        self.assertTrue(report.blocked)
        self.assertEqual(Block.objects.get().report, report)
        self.pending.refresh_from_db(); self.offered.refresh_from_db(); self.offer.refresh_from_db()
        self.assertEqual(self.pending.status, ApplicationStatus.REJECTED)
        self.assertEqual(self.offered.status, ApplicationStatus.REJECTED)
        self.assertEqual(self.offer.status, AssignmentStatus.CANCELLED)
        self.assertEqual(self.applicant_names(self.second_job), set())
        self.assertEqual(self.worker_job_titles(), {"فرصة أخرى"})  # the worker no longer sees the business
        self.assertEqual(self.agreed_state(), before)
        # Unblocking from the business's «المحظورون».
        self.as_user(self.biz_user)
        listed = self.client.get(reverse("block-list")).data
        self.assertEqual([(row["name"], row["role"]) for row in listed], [("Test Worker", "WORKER")])
        self.client.delete(reverse("block-delete", args=[listed[0]["id"]]))
        self.assertIn("فرصة المخبز", self.worker_job_titles())


class TestDataTests(ModerationBase):

    def test_reports_and_blocks_by_test_accounts_are_test_data(self):
        BusinessProfile.objects.filter(pk=self.biz.pk).update(is_test=True)
        WorkerProfile.objects.filter(user=self.worker).update(is_test=True)
        worker = User.objects.get(pk=self.worker.pk)
        business = User.objects.get(pk=self.biz_user.pk)
        self.as_user(worker)
        self.assertEqual(self.client.post(reverse("report-create"), {"job": str(self.job.pk), "reason": REASON},
                                          format="json").status_code, status.HTTP_201_CREATED)
        self.as_user(business)
        self.client.post(reverse("report-create"), {"application": str(self.pending.pk), "reason": REASON,
                                                    "block": True}, format="json")
        self.assertEqual(set(Report.objects.values_list("is_test", flat=True)), {True})
        self.assertEqual(set(Block.objects.values_list("is_test", flat=True)), {True})

    def test_a_real_worker_cannot_report_or_block_a_test_opportunity(self):
        BusinessProfile.objects.filter(pk=self.other_biz.pk).update(is_test=True)
        self.as_user(self.worker)
        self.assertEqual(self.client.post(reverse("report-create"), {"job": str(self.other_job.pk), "reason": REASON},
                                          format="json").status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(self.client.post(reverse("block-list"), {"job": str(self.other_job.pk)},
                                          format="json").status_code, status.HTTP_404_NOT_FOUND)


class AdminReportTests(ModerationBase):

    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("+970599019010", "P@ss1234", role=Role.ADMIN, is_staff=True)
        self.old = Report.objects.create(reporter=self.worker, target_type="JOB", target_user=self.biz_user,
                                         job=self.job, reason=REASON, status=ReportStatus.DISMISSED)
        self.job_report = Report.objects.create(reporter=self.worker, target_type="JOB", target_user=self.biz_user,
                                                job=self.job, reason=REASON)
        self.worker_report = Report.objects.create(reporter=self.biz_user, target_type="WORKER",
                                                   target_user=self.worker, job=self.job, reason="HARASSMENT")

    def resolve(self, report, action, expect=status.HTTP_200_OK):
        self.as_user(self.admin)
        response = self.client.post(reverse("admin-report-resolve", args=[report.pk]), {"action": action, "note": "راجعناه"},
                                    format="json")
        self.assertEqual(response.status_code, expect, response.data)
        return response

    def test_open_first_newest_first(self):
        self.as_user(self.admin)
        ids = [row["id"] for row in self.client.get(reverse("admin-report-list")).data]
        self.assertEqual(ids, [str(self.worker_report.pk), str(self.job_report.pk), str(self.old.pk)])
        row = self.client.get(reverse("admin-report-list"), {"status": "OPEN"}).data[0]
        self.assertEqual((row["reporter"]["name"], row["target"]["name"], row["job"]["title"]),
                         ("Test Co", "Test Worker", "فرصة المخبز"))

    def test_actions(self):
        self.resolve(self.job_report, "cancel_job")
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobListingStatus.CANCELLED)
        self.resolve(self.worker_report, "deactivate_worker")
        self.worker.refresh_from_db()
        self.assertFalse(self.worker.is_verified)
        third = Report.objects.create(reporter=self.worker, target_type="JOB", target_user=self.biz_user,
                                      job=self.second_job, reason=REASON)
        self.resolve(third, "suspend_business")
        self.biz.refresh_from_db()
        self.assertEqual(self.biz.verification_status, "SUSPENDED")
        self.assertEqual(Report.objects.filter(status=ReportStatus.ACTIONED).count(), 3)
        self.assertEqual(AuditEvent.objects.filter(action="report_resolved").count(), 3)
        self.assertTrue(AuditEvent.objects.filter(action="business_suspended").exists())
        self.assertTrue(AuditEvent.objects.filter(action="worker_suspended").exists())

    def test_dismiss_closed_and_mismatched_actions(self):
        self.resolve(self.job_report, "dismiss")
        self.job_report.refresh_from_db()
        self.assertEqual(self.job_report.status, ReportStatus.DISMISSED)
        self.resolve(self.job_report, "dismiss", expect=status.HTTP_400_BAD_REQUEST)       # already closed
        self.resolve(self.worker_report, "cancel_job", expect=status.HTTP_400_BAD_REQUEST)  # not about a job
        self.resolve(self.worker_report, "nonsense", expect=status.HTTP_400_BAD_REQUEST)


class AccountDeletionTests(ModerationBase):

    def test_a_deleted_account_leaves_no_blocks_but_reports_stay(self):
        from accounts.deletion import _anonymize
        Block.objects.create(blocker=self.other_worker, blocked=self.other_biz_user)
        Report.objects.create(reporter=self.other_worker, target_type="JOB", target_user=self.other_biz_user,
                              job=self.other_job, reason=REASON)
        _anonymize(self.other_worker)
        self.assertFalse(Block.objects.exists())
        self.assertEqual(Report.objects.count(), 1)
