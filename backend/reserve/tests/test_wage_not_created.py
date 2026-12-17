"""A wage (or its reserved-day payout) that cannot be created rolls the confirmation back: nothing is confirmed
without its wage, it is retried, and the admins are told once a day. Only the duplicate-wage race returns quietly."""
import datetime
from unittest import mock

from django.db import IntegrityError
from django.test import TestCase
from rest_framework.test import APIClient

from assignments.models import AssignmentStatus, CompletionRecord, CompletionStatus
from assignments.views import _auto_confirm_pending, _create_wage_obligation
from notifications.models import Notification, NotificationType
from reserve.models import PayoutStatus, WagePayout
from reserve.tests.helpers import PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.models import WageObligation

H = datetime.timedelta(hours=1)


@ON
class WageNotCreatedRollsBack(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        self.task = self.assignment()
        CompletionRecord.objects.create(assignment=self.task, submitted_by=self.task.worker)
        self.task.status = AssignmentStatus.ACTIVE
        self.task.save(update_fields=["status"])

    def admins_told(self):
        return Notification.objects.filter(notification_type=NotificationType.WAGE_NOT_CREATED,
                                           recipient=self.admin).count()

    def test_the_business_press_is_rolled_back_and_the_admins_told(self):
        biz = APIClient()
        biz.force_authenticate(self.task.job.business.user)
        with mock.patch("reserve.payouts.create_for", side_effect=IntegrityError("reserve_account_never_negative")), \
                self.assertLogs("assignments.views", "ERROR"):
            r = biz.post(f"/api/v1/assignments/{self.task.pk}/business-complete/", {}, format="json")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.data["error"], "wage_not_created")
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.SUBMITTED)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, AssignmentStatus.ACTIVE)
        self.assertFalse(WageObligation.objects.exists())
        self.assertFalse(WagePayout.objects.exists())
        self.assertEqual(self.admins_told(), 1)
        # Fixed: the next press confirms it, with its wage and payout.
        r = biz.post(f"/api/v1/assignments/{self.task.pk}/business-complete/", {}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)

    def test_the_automatic_confirmation_is_retried_and_tells_the_admins_once(self):
        later = datetime.datetime.now(datetime.timezone.utc) + 30 * 24 * H
        with mock.patch("reserve.payouts.create_for", side_effect=RuntimeError("ledger down")), \
                self.assertLogs("yawmiyati.lazy", "ERROR"):
            _auto_confirm_pending(self.task, now=later)
            _auto_confirm_pending(self.task, now=later)  # retried: still failing
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.SUBMITTED)
        self.assertFalse(WageObligation.objects.exists())
        self.assertEqual(self.admins_told(), 1)
        _auto_confirm_pending(self.task, now=later)
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.CONFIRMED)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)

    def test_only_the_duplicate_race_returns_quietly(self):
        rows = mock.MagicMock()
        rows.exists.side_effect = [False, True]  # none before; the other request's after the conflict
        with mock.patch("wages.models.WageObligation.objects.filter", return_value=rows), \
                mock.patch("wages.models.WageObligation.objects.create", side_effect=IntegrityError("duplicate")):
            _create_wage_obligation(self.task)  # no exception
        with mock.patch("wages.models.WageObligation.objects.create", side_effect=IntegrityError("amount_positive")), \
                self.assertLogs("assignments.views", "ERROR"):
            from wages.not_created import WageNotCreated
            with self.assertRaises(WageNotCreated):
                _create_wage_obligation(self.task)
