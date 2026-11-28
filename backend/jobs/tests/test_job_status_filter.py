"""?status= on the job list: admins (every business) and businesses (their own) filter by status;
a worker still sees published jobs only."""
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.models import Role, User
from jobs.models import JobListingStatus as S
from jobs.tests.test_c5_cancel import make_business, make_job, make_worker


class JobStatusFilterTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599800001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.biz_user, bp = make_business("+970599800002")
        _, other = make_business("+970599800003")
        self.jobs = {s: make_job(bp, status=s) for s in (S.DRAFT, S.PUBLISHED, S.FILLED, S.COMPLETED, S.CANCELLED)}
        self.other_published = make_job(other, status=S.PUBLISHED)

    def statuses(self, user, query=""):
        self.client.force_authenticate(user=user)
        results = self.client.get(reverse("job-list") + query).data["results"]
        return sorted(j["status"] for j in results)

    def test_admin_filters_every_business(self):
        self.assertEqual(len(self.statuses(self.admin)), 6)
        self.assertEqual(self.statuses(self.admin, "?status=PUBLISHED"), ["PUBLISHED", "PUBLISHED"])
        self.assertEqual(self.statuses(self.admin, "?status=PUBLISHED,FILLED,IN_PROGRESS"),
                         ["FILLED", "PUBLISHED", "PUBLISHED"])
        self.assertEqual(self.statuses(self.admin, "?status=COMPLETED"), ["COMPLETED"])
        self.assertEqual(self.statuses(self.admin, "?status=IN_PROGRESS"), [])

    def test_business_filters_its_own(self):
        self.assertEqual(self.statuses(self.biz_user, "?status=PUBLISHED"), ["PUBLISHED"])
        self.assertEqual(self.statuses(self.biz_user, "?status=DRAFT,CANCELLED"), ["CANCELLED", "DRAFT"])

    def test_worker_still_sees_published_only(self):
        worker = make_worker("+970599800004")
        self.assertEqual(self.statuses(worker, "?status=DRAFT,COMPLETED"), ["PUBLISHED", "PUBLISHED"])
