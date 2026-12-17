"""Payouts on reserved days: created only when the completion is confirmed (by the business, or automatically 24h
after the work day ends, from the cron cycle), once per wage whatever the retries; the business share held from the
reserved balance and the support share from the week; SHORT when either side cannot cover it (no negative balance),
retried later; the business can no longer declare or start a transfer for these wages, and is not reminded to pay."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from assignments.models import CompletionRecord, CompletionStatus
from assignments.views import _create_wage_obligation
from notifications.models import Notification
from reserve import cycle, payouts
from reserve.models import PayoutStatus, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, SUPPORT, WAGE, PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.models import WageObligation


@ON
class PayoutCreationTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()

    def business_api(self):
        api = APIClient()
        api.force_authenticate(self.members[0].user)
        return api

    def test_none_before_the_completion_is_confirmed_then_one_payout(self):
        task = self.assignment()
        self.assertEqual(task.job.programme, self.p)
        worker = APIClient()
        worker.force_authenticate(task.worker)
        worker.post(f"/api/v1/assignments/{task.pk}/completion/", {"notes": ""}, format="json")
        self.assertFalse(WagePayout.objects.exists())  # submitted, not confirmed
        r = self.business_api().post(f"/api/v1/assignments/{task.pk}/business-complete/", {}, format="json")
        self.assertIn(r.status_code, (200, 201), r.data)
        payout = WagePayout.objects.get()
        self.assertEqual((payout.status, payout.wage, payout.business_share, payout.support_share),
                         (PayoutStatus.QUEUED, WAGE, SHARE_PER_DAY, SUPPORT))
        self.assertEqual(payout.payee_wallet, task.worker.phone)
        account = self.account()
        self.assertEqual((account.held, account.committed), (SHARE_PER_DAY, 2 * 6 * SHARE_PER_DAY - SHARE_PER_DAY))
        self.assertAlmostEqual((payout.due_at - timezone.now()).total_seconds() / 3600, 24, delta=0.1)

    def test_once_per_wage_whatever_the_retries(self):
        task = self.assignment()
        _create_wage_obligation(task)
        _create_wage_obligation(task)
        obligation = WageObligation.objects.get()
        payouts.create_for(obligation)
        self.assertEqual(WagePayout.objects.count(), 1)
        self.assertEqual(self.account().held, SHARE_PER_DAY)

    def test_short_without_enough_balance_then_retried(self):
        from reserve.models import ReserveSeat
        ReserveSeat.objects.filter(pk=self.seats[0].pk).update(committed=0)  # as if the week's share were used up
        from reserve.models import ReserveAccount
        ReserveAccount.objects.filter(pk=self.account().pk).update(committed=0)
        task = self.assignment()
        _create_wage_obligation(task)
        payout = WagePayout.objects.get()
        self.assertEqual((payout.status, payout.short_reason), (PayoutStatus.SHORT, "business"))
        self.assertTrue(Notification.objects.filter(notification_type="RESERVE_SHORT").exists())
        self.assertEqual(self.account().held, 0)  # nothing held, nothing negative
        from django.db import transaction
        from reserve import ledger
        from reserve.models import EntryKind
        with transaction.atomic():
            ledger.move(ledger.account_for(self.p, self.members[0]), EntryKind.TOPUP, SHARE_PER_DAY)
        payouts.retry_short()
        payout.refresh_from_db()
        self.assertEqual(payout.status, PayoutStatus.QUEUED)

    def test_short_when_the_weeks_support_is_used_up(self):
        from reserve.models import ReserveWeek
        ReserveWeek.objects.filter(pk=self.week.pk).update(support_reserved=0)
        _create_wage_obligation(self.assignment())
        self.assertEqual(WagePayout.objects.get().short_reason, "support")

    def test_the_business_cannot_declare_or_transfer_and_is_not_reminded(self):
        task = self.assignment()
        _create_wage_obligation(task)
        wage = WageObligation.objects.get()
        api = self.business_api()
        r = api.post(f"/api/v1/wages/{wage.pk}/declare-payment/", {"transaction_reference": "X-1"}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (409, "wathb_pays"))
        info = api.get(f"/api/v1/wages/{wage.pk}/payment/").data
        self.assertEqual((info["mode"], info["payable"]), ("wathb", False))
        WageObligation.objects.filter(pk=wage.pk).update(created_at=timezone.now() - datetime.timedelta(days=2))
        api.get("/api/v1/notifications/")
        self.assertFalse(Notification.objects.filter(notification_type__startswith="WAGE_UNPAID").exists())


@ON
class AutoConfirmTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()

    def test_auto_confirmed_24h_after_the_work_day_ends_from_the_cycle(self):
        task = self.assignment()
        CompletionRecord.objects.create(assignment=task, submitted_by=task.worker, status=CompletionStatus.SUBMITTED)
        end = payouts.day_end(task.job)
        submitted = CompletionRecord.objects.get().submitted_at
        cutoff = payouts.confirm_cutoff(task.job, submitted)
        self.assertGreaterEqual(cutoff, end + datetime.timedelta(hours=24))
        cycle.tick(cutoff - datetime.timedelta(minutes=5))
        self.assertFalse(WagePayout.objects.exists())
        cycle.tick(cutoff + datetime.timedelta(minutes=5))
        self.assertEqual(CompletionRecord.objects.get().status, CompletionStatus.CONFIRMED)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)


