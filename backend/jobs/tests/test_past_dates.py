"""No past dates: a work date before today (Gaza time) is refused on create and on edit, with an Arabic error."""
import datetime

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import BusinessProfile, User, WorkerProfile
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.models import JobListing
from jobs.tests.test_c5_cancel import make_business
from jobs.tests.test_jobs import make_worker

DAY = datetime.timedelta(days=1)


class PastDateTests(APITestCase):
    def setUp(self):
        self.user, self.bp = make_business("+970599720011")
        self.client.force_authenticate(self.user)

    def test_no_past_dates_on_create_or_edit(self):
        today = timezone.localdate()
        r = self.client.post(reverse("job-list"), job_body(work_date=str(today - DAY)), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("في الماضي", str(r.data["fields"]["work_date"]))
        ok = self.client.post(reverse("job-list"), job_body(work_date=str(today)), format="json")
        self.assertEqual(ok.status_code, 201, ok.data)
        edit = self.client.patch(reverse("job-detail", args=[ok.data["id"]]), {"work_date": str(today - DAY)},
                                 format="json")
        self.assertEqual(edit.status_code, 400)
        self.assertEqual(self.client.patch(reverse("job-detail", args=[ok.data["id"]]), {"title": "جديد"},
                                           format="json").status_code, 200)


class PastDaysForWorkersTests(APITestCase):
    """An opportunity nobody filled leaves the workers' list when its day has passed, and takes no more applications."""

    def setUp(self):
        self.owner, self.business = make_business("+970599720021")
        self.worker = make_worker("+970599720022")
        User.objects.filter(pk=self.worker.pk).update(is_verified=True)
        self.worker.refresh_from_db()
        self.client.force_authenticate(self.owner)
        r = self.client.post(reverse("job-list"), job_body(work_date=str(timezone.localdate())), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.job = r.data["id"]
        JobListing.objects.filter(pk=self.job).update(status="PUBLISHED")

    def seen(self, user):
        self.client.force_authenticate(user)
        return [j["id"] for j in self.client.get(reverse("job-list")).data["results"]]

    def test_today_shows_yesterday_does_not(self):
        self.assertEqual(self.seen(self.worker), [self.job])
        JobListing.objects.filter(pk=self.job).update(work_date=timezone.localdate() - DAY)
        self.assertEqual(self.seen(self.worker), [])
        self.assertEqual(self.seen(self.owner), [self.job])  # the business still sees its own
        self.client.force_authenticate(self.worker)
        r = self.client.post(reverse("job-apply", args=[self.job]))
        self.assertEqual((r.status_code, r.data["detail"]), (400, "مضى يوم هذه الفرصة، فلا يمكن التقدّم لها."))
        self.assertEqual(self.client.get(reverse("job-detail", args=[self.job])).status_code, 200)  # an old link still opens

    def test_the_stores_reviewers_always_find_theirs(self):
        BusinessProfile.objects.filter(pk=self.business.pk).update(is_test=True)
        WorkerProfile.objects.filter(user=self.worker).update(is_test=True)
        JobListing.objects.filter(pk=self.job).update(work_date=timezone.localdate() - DAY)
        worker = User.objects.get(pk=self.worker.pk)
        self.assertEqual(self.seen(worker), [self.job])
        self.assertEqual(self.client.post(reverse("job-apply", args=[self.job])).status_code, 201)
