"""The admin acts for a business on its opportunity's applicants: the same list and order the business sees, offer
or reject under exactly the business's rules (no offer once the opportunity has all its workers), audited with the
admin as actor on behalf of the business, the worker and the business both told. Admins only."""
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Role, User
from assignments.models import Assignment, AssignmentStatus
from audit.models import AuditEvent
from jobs.models import ApplicationStatus, JobApplication
from jobs.tests.test_c5_cancel import make_business, make_job, make_worker
from notifications.models import Notification, NotificationType


class AdminApplicantsTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599710001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.biz_user, self.bp = make_business("+970599710002")
        self.job = make_job(self.bp)
        self.workers = [make_worker(f"+97059971001{i}") for i in range(3)]
        self.apps = [JobApplication.objects.create(job=self.job, worker=w) for w in self.workers]
        self.client.force_authenticate(self.admin)

    def act(self, app, action, user=None):
        if user:
            self.client.force_authenticate(user)
        return self.client.patch(reverse("admin-application-action", args=[self.job.pk, app.pk]), {"action": action},
                                 format="json")

    def test_the_admin_sees_the_applicants_and_offers_on_behalf(self):
        rows = self.client.get(reverse("admin-job-applications", args=[self.job.pk])).data
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        self.assertEqual(len(rows), 3)
        r = self.act(self.apps[0], "offer")
        self.assertEqual((r.status_code, r.data["status"]), (200, "OFFERED"), r.data)
        self.assertEqual(Assignment.objects.get(worker=self.workers[0]).status, AssignmentStatus.OFFERED)
        self.assertTrue(Notification.objects.filter(recipient=self.workers[0], notification_type="JOB_OFFER").exists())
        note = Notification.objects.get(recipient=self.biz_user,
                                        notification_type=NotificationType.APPLICANT_DECIDED_BY_ADMIN)
        self.assertEqual((note.related_model, note.related_id), ("JobListing", str(self.job.pk)))
        event = AuditEvent.objects.get(action="application_offer_by_admin")
        self.assertEqual((event.actor, event.details["on_behalf_of_business"]), (self.admin, self.bp.pk))

    def test_reject_and_the_business_rules(self):
        self.assertEqual(self.act(self.apps[1], "reject").data["status"], "REJECTED")
        self.assertEqual(self.act(self.apps[1], "offer").status_code, 400)  # no longer pending, as for the business
        self.assertEqual(self.act(self.apps[2], "hire").status_code, 400)
        # Full: one worker needed and taken: no more offers, for the admin or the business.
        self.act(self.apps[0], "offer")
        Assignment.objects.filter(worker=self.workers[0]).update(status=AssignmentStatus.ACCEPTED)
        r = self.act(self.apps[2], "offer")
        self.assertEqual((r.status_code, r.data["detail"]), (400, "اكتمل عدد العمال المطلوب لفرصة العمل هذه."))
        self.client.force_authenticate(self.biz_user)
        own = self.client.patch(reverse("application-action", args=[self.job.pk, self.apps[2].pk]), {"action": "offer"},
                                format="json")
        self.assertEqual(own.status_code, 400)
        self.assertEqual(JobApplication.objects.get(pk=self.apps[2].pk).status, ApplicationStatus.PENDING)

    def test_admins_only(self):
        for user in (self.biz_user, self.workers[0]):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(reverse("admin-job-applications", args=[self.job.pk])).status_code, 403)
            self.assertEqual(self.act(self.apps[0], "offer", user).status_code, 403)
        self.assertEqual(JobApplication.objects.get(pk=self.apps[0].pk).status, ApplicationStatus.PENDING)
