"""The lists both apps read only the first page of hold everything: an admin's workers and businesses, and the applicants
of an opportunity (the business's, and an admin's acting for it). The shape of the answer is unchanged."""
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from jobs.models import JobApplication
from jobs.tests.test_jobs import make_business, make_job, make_user, make_worker

N = 45


class WholeListTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("+970599061000", Role.ADMIN)
        cls.owner, cls.business = make_business("+970599061001")
        cls.job = make_job(cls.business)
        for n in range(N):
            worker = make_worker(f"+9705990620{n:02d}")
            JobApplication.objects.create(job=cls.job, worker=worker, terms_at_apply={})
            user = make_user(f"+9705990630{n:02d}", Role.BUSINESS)
            BusinessProfile.objects.create(user=user, legal_name=f"منشأة {n}", contact_name="x", contact_phone=user.phone)

    def whole(self, user, url, count, queries):
        self.client.force_authenticate(user)
        with CaptureQueriesContext(connection) as ran:
            r = self.client.get(url)
        self.assertLessEqual(len(ran), queries)
        self.assertEqual(set(r.data), {"count", "next", "previous", "results"})
        self.assertEqual((r.data["count"], len(r.data["results"]), r.data["next"]), (count, count, None))
        return r.data["results"]

    def test_an_admin_sees_every_worker_and_business(self):
        workers = WorkerProfile.objects.count()
        rows = self.whole(self.admin, reverse("admin-worker-list"), workers, 2)
        self.assertEqual(rows[-1]["id"], WorkerProfile.objects.earliest("id").pk)  # the oldest is there too
        self.whole(self.admin, reverse("admin-business-list"), BusinessProfile.objects.count(), 2)
        self.assertGreater(workers, 20)

    def test_every_applicant(self):
        self.whole(self.owner, reverse("job-applications", args=[self.job.pk]), N, 2 * N + 6)
        self.whole(self.admin, reverse("admin-job-applications", args=[self.job.pk]), N, 2 * N + 6)
