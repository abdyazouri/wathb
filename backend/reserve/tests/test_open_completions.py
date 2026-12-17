"""Supported days never stay open: at the end of a supported work day the server opens the completion itself (as if
the worker had pressed) and tells the business; the 24-hour rule then confirms it unless the business answers «لم يتم
العمل». Regular opportunities keep today's behaviour."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from assignments.models import CompletionRecord, CompletionStatus
from assignments.supported_days import open_completions
from assignments.views import _auto_confirm_pending
from audit.models import AuditEvent
from notifications.models import Notification
from reserve.models import PayoutStatus, WagePayout
from reserve.tests.helpers import PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.models import WageObligation

H = datetime.timedelta(hours=1)


@ON
class OpenCompletionTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()

    def test_a_supported_day_opens_at_its_end_and_confirms_24h_later(self):
        task = self.assignment()
        self.assertEqual(open_completions(), 1)
        record = CompletionRecord.objects.get()
        self.assertEqual((record.status, record.submitted_by), (CompletionStatus.SUBMITTED, task.worker))
        self.assertTrue(Notification.objects.filter(recipient=self.members[0].user,
                                                    notification_type="COMPLETION_SUBMITTED").exists())
        self.assertTrue(AuditEvent.objects.filter(action="completion_auto_opened").exists())
        self.assertEqual(open_completions(), 0)  # once
        _auto_confirm_pending(task, now=timezone.now() + 25 * H)
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.CONFIRMED)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)

    def test_the_business_answer_stops_it(self):
        task = self.assignment()
        open_completions()
        api = APIClient()
        api.force_authenticate(self.members[0].user)
        r = api.patch(f"/api/v1/assignments/{task.pk}/completion/dispute/", {"category": "WORK_INCOMPLETE",
                                                                             "description": "لم يأتِ"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        _auto_confirm_pending(task, now=timezone.now() + 48 * H)
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.DISPUTED)
        self.assertFalse(WageObligation.objects.exists())

    def test_not_before_the_day_ends_and_never_for_regular_opportunities(self):
        from assignments.supported_days import day_end, due
        task = self.assignment()
        self.assertEqual([a.pk for a in due(day_end(task.job) - H)], [])  # the day has not ended yet
        self.assertEqual([a.pk for a in due(day_end(task.job) + H)], [task.pk])
        regular = self.assignment(business=self.business("خارج البرامج"))
        self.assertIsNone(regular.job.programme)
        self.assertNotIn(regular.pk, [a.pk for a in due(timezone.now() + 48 * H)])
