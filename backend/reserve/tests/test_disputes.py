"""Disputes on reserved days: a dispute holds only its own day (the business's other days are sent as usual) for as
long as it is open, with no time limit; then the admin pays it (back to the queue) or releases it (the business share
back to the free balance, the support share back to the week, the wage cancelled). Never paid and released both."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from disputes.models import Dispute, DisputeStatus
from reserve import cycle, ledger, support
from reserve.models import PayoutStatus, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, SUPPORT, PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.models import WageObligationStatus

URL = "/api/v1/admin/reserve/payouts/"


@ON
class DisputeHoldTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        self.disputed = self.assignment()
        self.other = self.assignment(day=self.day - datetime.timedelta(days=1) if self.day > self.start
                                     else self.day)
        _create_wage_obligation(self.disputed)
        _create_wage_obligation(self.other)
        self.payout = WagePayout.objects.get(obligation__assignment=self.disputed)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def open_dispute(self):
        business = APIClient()
        business.force_authenticate(self.members[0].user)
        r = business.post("/api/v1/disputes/", {"category": "WORK_INCOMPLETE", "assignment": str(self.disputed.pk),
                                                 "description": "لم يكمل العمل"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return Dispute.objects.get()

    def decide(self, decision, note="حُسم"):
        return self.api.post(f"{URL}{self.payout.pk}/decide/", {"decision": decision, "note": note}, format="json")

    def test_holds_only_that_day_while_open_with_no_time_limit(self):
        self.open_dispute()
        self.payout.refresh_from_db()
        self.assertEqual(self.payout.status, PayoutStatus.HELD)
        r = self.api.post(f"{URL}{self.payout.pk}/sent/", {"reference": "JP-1"}, format="json")
        self.assertEqual(r.status_code, 409)
        other = WagePayout.objects.get(obligation__assignment=self.other)
        self.assertEqual(self.api.post(f"{URL}{other.pk}/sent/", {"reference": "JP-2"}, format="json").status_code,
                         200)
        cycle.tick(timezone.now() + datetime.timedelta(days=60))  # no time limit: still held
        self.payout.refresh_from_db()
        self.assertEqual(self.payout.status, PayoutStatus.HELD)
        self.assertEqual((self.decide("pay").status_code, self.decide("pay").data["error"]), (409, "dispute_open"))

    def test_resolved_then_paid(self):
        dispute = self.open_dispute()
        Dispute.objects.filter(pk=dispute.pk).update(status=DisputeStatus.RESOLVED)
        r = self.decide("pay", "تبيّن أن العمل تمّ")
        self.assertEqual((r.status_code, r.data["status"]), (200, "QUEUED"), r.data)
        self.assertEqual(self.api.post(f"{URL}{self.payout.pk}/sent/", {"reference": "JP-3"},
                                       format="json").data["status"], "SENT")
        self.assertEqual(self.decide("release").data["error"], "not_held")

    def test_resolved_then_released(self):
        dispute = self.open_dispute()
        Dispute.objects.filter(pk=dispute.pk).update(status=DisputeStatus.RESOLVED)
        before = self.account()
        used = support.used(self.week)
        self.assertEqual(self.decide("release", "").data["error"], "note")
        r = self.decide("release", "لم يتم العمل")
        self.assertEqual((r.status_code, r.data["status"]), (200, "RELEASED"), r.data)
        after = self.account()
        self.assertEqual((after.free - before.free, before.held - after.held), (SHARE_PER_DAY, SHARE_PER_DAY))
        self.assertEqual(used - support.used(self.week), SUPPORT)
        self.payout.refresh_from_db()
        self.assertEqual(self.payout.obligation.status, WageObligationStatus.CANCELLED)
        self.assertEqual(ledger.entries_total(after), after.total)
        self.assertEqual(self.decide("pay").data["error"], "not_held")

    def test_the_cycle_holds_a_dispute_opened_elsewhere(self):
        Dispute.objects.create(category="OTHER", assignment=self.disputed, raised_by=self.disputed.worker,
                               description="x", status=DisputeStatus.OPEN)
        cycle.tick(timezone.now())
        self.payout.refresh_from_db()
        self.assertEqual(self.payout.status, PayoutStatus.HELD)
