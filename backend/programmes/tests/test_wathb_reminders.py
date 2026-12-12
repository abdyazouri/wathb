"""«وَثْب يدفع عنكم», phase e: the reconciliation (Wathb's daily payments in their own sections, references of the
programme's money among the duplicates, programmes with money still to send back) and the reminders to the admins
(4 days before the return deadline, on the day, and money kept for the next programme 60 days after the end), each
once, from the lazy cycle."""
import datetime
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from fund import daily
from fund.models import DailyPayment
from notifications.models import Notification, NotificationType
from programmes import wathb
from programmes.models import BusinessConfirmation
from programmes.tests.helpers import make_day
from programmes.tests.test_wathb_daily import DAY, TODAY, WathbBase
from reporting import reconciliation


class RemindersTests(WathbBase, TestCase):
    def setUp(self):
        self.fixture()
        wathb.record_incoming(self.programme, self.budget, TODAY - 30 * DAY, "IN-1", self.admin)

    def end(self, days_ago):
        self.programme.end_date = TODAY - datetime.timedelta(days=days_ago)
        self.programme.start_date = min(self.programme.start_date, self.programme.end_date)
        self.programme.save(update_fields=["end_date", "start_date"])

    def reminders(self, kind=NotificationType.WATHB_RETURN_DUE):
        return Notification.objects.filter(recipient=self.admin, notification_type=kind)

    def test_four_days_before_and_on_the_day_each_once(self):
        self.end(9)  # deadline in 5 days: not yet
        self.assertEqual(wathb.send_reminders(), 0)
        self.end(10)  # deadline in 4 days
        self.assertEqual(wathb.send_reminders(), 1)
        self.assertEqual(wathb.send_reminders(), 0)
        self.assertIn("قبل", self.reminders().get().body)
        self.end(14)  # the deadline
        self.assertEqual(wathb.send_reminders(), 1)
        self.assertIn("اليوم آخر موعد", self.reminders().order_by("-created_at").first().body)
        self.assertEqual(self.reminders().count(), 2)

    def test_nothing_left_or_kept_means_no_return_reminder(self):
        self.end(14)
        wathb.keep_for_next(self.programme, "طلب كتابي", self.admin)
        self.assertEqual(wathb.send_reminders(), 0)
        self.end(61)  # 60 days after the end: still kept
        self.assertEqual(wathb.send_reminders(), 1)
        self.assertIn("محجوزًا", self.reminders(NotificationType.WATHB_KEPT_MONEY).get().body)
        self.assertEqual(wathb.send_reminders(), 0)

    def test_from_the_lazy_cycle(self):
        from fund import weekly
        self.end(14)
        with mock.patch.object(wathb, "send_reminders", wraps=wathb.send_reminders) as send:
            weekly.lazy()
        send.assert_called_once()
        self.assertEqual(self.reminders().count(), 1)


class ReconciliationTests(WathbBase, TestCase):
    def setUp(self):
        self.fixture()
        wathb.record_incoming(self.programme, self.budget, TODAY - DAY, "BANK-555", self.admin)
        self.funded_from(self.start)
        self.d1 = self.start + DAY
        make_day(self.programme, self.businesses[0], self.worker(), self.d1, "VERIFIED_PAID", "WORKER_ACK")
        self.payment = daily.record_payment(self.programme, self.businesses[0], self.d1, "bank 555", self.admin)

    def test_wathb_payments_in_their_own_sections_and_the_institutions_view(self):
        DailyPayment.objects.filter(pk=self.payment.pk).update(recorded_at=timezone.now() - 4 * DAY)
        report = reconciliation.for_admin(self.d1)
        self.assertEqual([i["id"] for i in report["sections"]["wathb_unconfirmed"]], [str(self.payment.pk)])
        self.assertEqual(report["counts"]["fund_unconfirmed"], 0)
        DailyPayment.objects.filter(pk=self.payment.pk).update(business_status=BusinessConfirmation.NOT_RECEIVED)
        self.assertEqual(reconciliation.for_admin(self.d1)["counts"]["wathb_not_received"], 1)
        mine = reconciliation.for_institution(self.programme, self.d1)
        self.assertEqual(len(mine["not_received"]), 1)

    def test_a_money_reference_among_the_duplicates(self):
        kinds = sorted(u["kind"] for u in reconciliation.for_admin(self.d1)["sections"]["duplicate_references"][0]["uses"])
        self.assertEqual(kinds, ["fund_daily", "programme_money"])

    def test_returns_due_after_the_end(self):
        self.programme.end_date = TODAY - 20 * DAY
        self.programme.start_date = TODAY - 30 * DAY
        self.programme.save(update_fields=["end_date", "start_date"])
        items = reconciliation.for_admin(TODAY)["sections"]["programme_returns_due"]
        self.assertEqual([(i["id"], i["status"]) for i in items], [(str(self.programme.pk), "overdue")])
        self.assertEqual(items[0]["amount"], wathb.returnable(self.programme))
