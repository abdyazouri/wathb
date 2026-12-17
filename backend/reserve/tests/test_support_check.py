"""A member business's opportunity on a reserved day that will not be supported is refused once with the reason in
one Arabic sentence (the form stays open); the same press again within 30 minutes publishes it unsupported on purpose;
«مدعومة» / «غير مدعومة» for its business and the admins, never for workers."""
import datetime

from django.test import TestCase
from rest_framework.test import APIClient

from audit.models import AuditEvent
from jobs.models import JobListing
from reserve.tests.helpers import DAY, WAGE, WeekFixture
from reserve.tests.test_weeks import ON


@ON
class SupportedOrNotBeforePublishing(WeekFixture, TestCase):
    def setUp(self):
        self.wathb_setup(members=2)
        self.week = self.run_week(funded=[self.members[0]])
        self.day = self.start if self.start.weekday() != 4 else self.start + DAY
        self.biz = self.client_for(self.members[0].user)

    def client_for(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def body(self, wage=WAGE, workers=1, day=None):
        return {"title": "خبز", "description": "د", "location_address": "غزة", "location_city": "غزة",
                "work_date": str(day or self.day), "start_time": "08:00", "end_time": "16:00",
                "num_workers_needed": workers, "wage_amount": wage, "wage_currency": "ILS", "wage_basis": "PER_DAY"}

    def publish(self, client, body):
        r = client.post("/api/v1/jobs/", body, format="json")
        if r.status_code != 201:
            return r
        client.post(f"/api/v1/jobs/{r.data['id']}/submit/", {}, format="json")
        return client.post(f"/api/v1/jobs/{r.data['id']}/publish/", {}, format="json")

    def test_a_typo_in_the_wage_is_refused_once_with_the_reason(self):
        r = self.publish(self.biz, self.body(wage=4800))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.data["error"], "unsupported_opportunity")
        self.assertIn("لن تكون هذه الفرصة مدعومة لأن أجرها ٤٨", r.data["detail"])
        self.assertIn("أجر البرنامج المرجعي ٥٠", r.data["detail"])  # the fixture's reference wage
        self.assertIn("خلال ٣٠ دقيقة", r.data["detail"])
        self.assertFalse(JobListing.objects.exists())  # the form stays open to fix it
        # Fixed: published supported, no question.
        r = self.publish(self.biz, self.body())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(JobListing.objects.get(pk=r.data["id"]).programme, self.p)
        self.assertTrue(r.data["support"]["supported"])
        self.assertIn("مدعومة", r.data["programme_note"])

    def test_the_same_press_again_publishes_it_unsupported_on_purpose(self):
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 409)
        r = self.publish(self.biz, self.body(wage=4800))
        self.assertEqual(r.status_code, 200, r.data)
        job = JobListing.objects.get(pk=r.data["id"])
        self.assertIsNone(job.programme)
        self.assertFalse(r.data["support"]["supported"])
        self.assertTrue(r.data["programme_note"].startswith("غير مدعومة: أجرها ٤٨"))
        self.assertTrue(AuditEvent.objects.filter(action="job_unsupported_confirmed").exists())
        # The admin sees the same; a worker does not.
        admin = self.client_for(self.admin)
        row = admin.get(f"/api/v1/admin/businesses/{self.members[0].pk}/jobs/").data[0]
        self.assertTrue(row["programme_note"].startswith("غير مدعومة"))
        worker = self.client_for(self.worker())
        self.assertIsNone(worker.get(f"/api/v1/jobs/{job.pk}/").data.get("support"))

    def test_a_confirmation_publishes_one_opportunity_only(self):
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 409)
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 200)
        # A second, separate opportunity with the same values (a duplicate by mistake): warned again.
        r = self.publish(self.biz, self.body(wage=4800))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(JobListing.objects.count(), 1)
        confirmed = AuditEvent.objects.get(action="job_unsupported_confirmed")
        self.assertEqual(confirmed.details["job"], str(JobListing.objects.get().pk))
        self.assertIsNotNone(confirmed.details["warning"])
        # Confirmed again on purpose: the second one is published too.
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 200)
        self.assertEqual(JobListing.objects.count(), 2)

    def test_a_saved_draft_published_later_from_the_list(self):
        r = self.biz.post("/api/v1/jobs/", self.body(wage=4800), format="json")
        self.assertEqual(r.status_code, 409)
        r = self.biz.post("/api/v1/jobs/", self.body(wage=4800), format="json")  # confirmed: a draft
        job_id = r.data["id"]
        self.assertEqual(self.biz.post(f"/api/v1/jobs/{job_id}/submit/", {}, format="json").status_code, 200)
        self.assertEqual(self.biz.post(f"/api/v1/jobs/{job_id}/publish/", {}, format="json").status_code, 200)

    def test_the_warning_expires(self):
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 409)
        from django.utils import timezone
        AuditEvent.objects.filter(action="job_unsupported_warned").update(
            timestamp=timezone.now() - datetime.timedelta(minutes=31))
        self.assertEqual(self.publish(self.biz, self.body(wage=4800)).status_code, 409)

    def test_more_workers_than_the_seat_and_no_funded_seat(self):
        r = self.publish(self.biz, self.body(workers=3))
        self.assertEqual(r.status_code, 409)
        self.assertIn("عدد عمالها ٣ وسعة مقعدكم ٢", r.data["detail"])
        other = self.client_for(self.members[1].user)  # a member whose seat was not funded
        r = self.publish(other, self.body())
        self.assertEqual(r.status_code, 409)
        self.assertIn("لا مقعد مموَّلًا لكم", r.data["detail"])

    def test_other_supported_opportunities_that_day_count(self):
        self.assertEqual(self.publish(self.biz, self.body(workers=2)).status_code, 200)
        r = self.publish(self.biz, self.body(workers=1))
        self.assertEqual(r.status_code, 409)
        self.assertIn("مع فرصكم المدعومة الأخرى ذلك اليوم ٣ وسعة مقعدكم ٢", r.data["detail"])

    def test_the_admin_on_the_business_behalf_gets_the_same_question(self):
        admin = self.client_for(self.admin)
        url = f"/api/v1/admin/businesses/{self.members[0].pk}/jobs/"
        self.assertEqual(admin.post(url, self.body(wage=4800), format="json").status_code, 409)
        r = admin.post(url, self.body(wage=4800), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        r = admin.post(f"/api/v1/admin/jobs/{r.data['id']}/publish/", {"expected_version": r.data["version"]},
                       format="json")
        self.assertEqual(r.status_code, 200, r.data)  # confirmed once, for the same terms

    def test_a_business_no_reserved_week_concerns_is_never_asked(self):
        outside = self.business("خارج البرامج")
        r = self.publish(self.client_for(outside.user), self.body(wage=4800))
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(r.data["support"])
