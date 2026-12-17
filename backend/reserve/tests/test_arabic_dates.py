"""Dates in notifications read «٣ يناير ٢٠٢٧», never 2027-01-03: the task's cancellation, attendance, an opportunity
the admin added on the business's behalf, an offer to the worker."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from notifications.models import Notification
from reserve.tests.helpers import PastWeekFixture
from yawmiyati.money import ar_date


class ArabicDatesInNotifications(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        self.day = timezone.localdate() + datetime.timedelta(days=3)
        self.task = self.assignment(business=self.business("خارج البرامج"), day=self.day)

    def api(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def assertArabicDate(self, recipient):
        body = Notification.objects.filter(recipient=recipient).latest("created_at")
        text = f"{body.title} {body.body}"
        self.assertIn(ar_date(self.day), text)
        self.assertNotIn(self.day.isoformat(), text)

    def test_the_task_cancelled_by_the_worker(self):
        r = self.api(self.task.worker).post(f"/api/v1/assignments/{self.task.pk}/cancel/", {"reason": "مرض"},
                                               format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertArabicDate(self.task.job.business.user)

    def test_attendance(self):
        r = self.api(self.task.worker).post(f"/api/v1/assignments/{self.task.pk}/attendance/",
                                               {"work_date": str(self.day), "notes": ""}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertArabicDate(self.task.job.business.user)

    def test_an_opportunity_the_admin_adds_on_the_business_behalf(self):
        business = self.business("مخبز")
        body = {"title": "خبز", "description": "د", "location_address": "غزة", "location_city": "غزة",
                "work_date": str(self.day), "start_time": "08:00", "end_time": "16:00", "num_workers_needed": 1,
                "wage_amount": 4000, "wage_currency": "ILS", "wage_basis": "PER_DAY"}
        r = self.api(self.admin).post(f"/api/v1/admin/businesses/{business.pk}/jobs/", body, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertArabicDate(business.user)
        self.assertIn("٣", ar_date(datetime.date(2027, 1, 3)))
        self.assertEqual(ar_date(datetime.date(2027, 1, 3)), "٣ يناير ٢٠٢٧")
