"""No past dates: a work date before today (Gaza time) is refused on create and on edit, with an Arabic error."""
import datetime

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_c5_cancel import make_business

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
