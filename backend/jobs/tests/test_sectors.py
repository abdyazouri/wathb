"""A sector on every opportunity.
- The server lists the sectors with their Arabic labels; "default" is the business's own (or, for an admin acting
  for a business, that business's).
- An opportunity without a sector takes the business's own; one on a programme day must be of the programme's sector
  (an Arabic error otherwise), for the business and for the admin on its behalf. Outside programmes any sector goes.
"""
import datetime

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Role, User
from jobs import categories
from jobs.models import JobListing
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_c5_cancel import make_business
from programmes.tests.helpers import make_programme
from programmes import services as programme_services

DAY = datetime.timedelta(days=1)


class SectorTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599720001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.user, self.bp = make_business("+970599720002")
        self.bp.category = "FOOD"
        self.bp.save(update_fields=["category"])
        self.client.force_authenticate(self.user)

    def create(self, **extra):
        return self.client.post(reverse("job-list"), job_body(**extra), format="json")

    def test_the_list_comes_from_the_server_with_the_businesss_default(self):
        rows = self.client.get(reverse("job-categories")).data
        self.assertEqual({r["value"]: r["label"] for r in rows}, categories.labels())
        self.assertEqual([r["value"] for r in rows if r["default"]], ["FOOD"])
        other_user, other = make_business("+970599720003")
        self.client.force_authenticate(self.admin)
        rows = self.client.get(reverse("job-categories"), {"business": other.pk}).data
        self.assertEqual([r["value"] for r in rows if r["default"]], ["OTHER"])

    def test_defaults_to_the_businesss_sector(self):
        r = self.create()
        self.assertEqual((r.status_code, r.data["category"]), (201, "FOOD"), r.data)
        self.assertEqual(self.create(category="CLEANING").data["category"], "CLEANING")  # no programme: any sector

    def test_a_programme_day_must_be_of_the_programmes_sector(self):
        start = timezone.localdate() + DAY
        programme = make_programme(start=start, weeks=4, category="FOOD", name="دعم المطاعم")
        programme_services.add_business(programme, self.bp, start)
        day = str(start + 2 * DAY)
        r = self.create(category="CLEANING", work_date=day)
        self.assertEqual(r.status_code, 400)
        self.assertIn("قطاع «مطاعم ومطابخ»", str(r.data["fields"]["category"]))
        self.assertEqual(self.create(category="FOOD", work_date=day).status_code, 201)
        job = JobListing.objects.get()
        edit = self.client.patch(reverse("job-detail", args=[job.pk]), {"category": "RETAIL"}, format="json")
        self.assertEqual(edit.status_code, 400)
        # The admin on the business's behalf: the same rule.
        self.client.force_authenticate(self.admin)
        r = self.client.post(reverse("admin-business-jobs", args=[self.bp.pk]),
                             job_body(category="CLEANING", work_date=day), format="json")
        self.assertEqual(r.status_code, 400)


class OldAppTests(APITestCase):
    """An app before the sector picker sends no category: a programme business still posts on its programme days."""

    def setUp(self):
        self.user, self.bp = make_business("+970599720031")  # no sector of its own, as a business that registered
        self.client.force_authenticate(self.user)
        start = timezone.localdate() + DAY
        self.programme = make_programme(start=start, weeks=4, category="FOOD", name="دعم المطاعم")
        programme_services.add_business(self.programme, self.bp, start)
        self.day = str(start + 2 * DAY)

    def test_no_category_takes_the_programmes_sector(self):
        r = self.client.post(reverse("job-list"), job_body(work_date=self.day), format="json")
        self.assertEqual((r.status_code, r.data["category"]), (201, "FOOD"), r.data)

    def test_outside_the_programme_its_own_or_other(self):
        r = self.client.post(reverse("job-list"), job_body(work_date=str(timezone.localdate())), format="json")
        self.assertEqual((r.status_code, r.data["category"]), (201, "OTHER"), r.data)

    def test_an_edit_moving_into_the_programme_follows_its_sector(self):
        r = self.client.post(reverse("job-list"), job_body(work_date=str(timezone.localdate())), format="json")
        edit = self.client.patch(reverse("job-detail", args=[r.data["id"]]), {"work_date": self.day}, format="json")
        self.assertEqual((edit.status_code, edit.data["category"]), (200, "FOOD"), edit.data)
