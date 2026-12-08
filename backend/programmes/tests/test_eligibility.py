"""Part 3: supported opportunities are attached at publishing and open only to the programme's list."""
import datetime

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from jobs.models import JobListing
from jobs.views import PROGRAMME_LIST_ONLY
from programmes import services
from programmes.tests.helpers import HASH_KEY, make_business, make_programme, make_worker


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class EligibilityTests(APITestCase):

    def setUp(self):
        self.programme = make_programme(start=timezone.localdate() - datetime.timedelta(days=3))
        self.biz_user, self.biz = make_business("+970599300001")
        services.add_business(self.programme, self.biz, self.programme.start_date)
        self.listed = make_worker("+970599300002")
        self.outsider = make_worker("+970599300003")
        services.import_workers(self.programme, "phone,ref\n0599300002,A\n")

    def publish(self, work_date):
        self.client.force_authenticate(user=self.biz_user)
        job = self.client.post(reverse("job-list"), {
            "title": "ترتيب", "description": "d", "location_address": "غزة", "location_city": "غزة",
            "work_date": work_date.isoformat(), "start_time": "08:00", "end_time": "14:00", "wage_amount": 5000,
        }, format="json").data
        self.client.post(reverse("job-submit", args=[job["id"]]))
        self.assertEqual(self.client.post(reverse("job-publish", args=[job["id"]])).status_code, 200)
        return JobListing.objects.get(pk=job["id"])

    def listed_titles(self, worker):
        self.client.force_authenticate(user=worker)
        rows = self.client.get(reverse("job-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        return [r["id"] for r in rows]

    def test_publishing_within_the_programme_makes_a_supported_opportunity(self):
        inside = self.publish(timezone.localdate() + datetime.timedelta(days=1))
        outside = self.publish(self.programme.end_date + datetime.timedelta(days=2))
        self.assertEqual(inside.programme, self.programme)
        self.assertIsNone(outside.programme)

    def test_only_listed_workers_see_and_apply(self):
        job = self.publish(timezone.localdate() + datetime.timedelta(days=1))
        self.assertIn(str(job.pk), self.listed_titles(self.listed))
        self.assertNotIn(str(job.pk), self.listed_titles(self.outsider))
        self.client.force_authenticate(user=self.outsider)
        r = self.client.post(reverse("job-apply", args=[job.pk]), {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data["detail"], PROGRAMME_LIST_ONLY)
        self.assertEqual(PROGRAMME_LIST_ONLY, "هذه الفرصة ضمن برنامج دعم، والتقديم لها لمن في قائمة البرنامج فقط.")
        detail = self.client.get(reverse("job-detail", args=[job.pk]))
        self.assertEqual((detail.status_code, detail.data["detail"]), (404, PROGRAMME_LIST_ONLY))
        self.client.force_authenticate(user=self.listed)
        self.assertEqual(self.client.post(reverse("job-apply", args=[job.pk]), {}, format="json").status_code, 201)

    def test_a_worker_who_registers_later_becomes_eligible(self):
        job = self.publish(timezone.localdate() + datetime.timedelta(days=1))
        services.import_workers(self.programme, "phone,ref\n0599300009,B\n")
        newcomer = make_worker("+970599300009")
        self.assertIn(str(job.pk), self.listed_titles(newcomer))

    def test_other_opportunities_are_unchanged(self):
        _, other = make_business("+970599300010")
        self.client.force_authenticate(user=other.user)
        job = self.client.post(reverse("job-list"), {
            "title": "عادية", "description": "d", "location_address": "غزة", "location_city": "غزة",
            "work_date": (timezone.localdate() + datetime.timedelta(days=1)).isoformat(), "start_time": "08:00",
            "end_time": "14:00", "wage_amount": 5000}, format="json").data
        self.client.post(reverse("job-submit", args=[job["id"]]))
        self.client.post(reverse("job-publish", args=[job["id"]]))
        self.assertIn(job["id"], self.listed_titles(self.outsider))
