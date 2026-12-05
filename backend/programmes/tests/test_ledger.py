"""Part 3: days, weeks (Saturday–Friday), what is due, freezing and adjustments, budget."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from audit.models import AuditEvent
from notifications.models import Notification
from programmes import ledger as L
from programmes import services
from programmes.models import BusinessConfirmation, StatementAdjustment, StatementLine, SupportPayment
from programmes.tests.helpers import (
    HASH_KEY, make_business, make_day, make_member, make_programme, make_worker, saturday_on_or_before,
)
from programmes.models import MemberRole

VP = "VERIFIED_PAID"


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class LedgerTests(TestCase):

    def setUp(self):
        self.start = saturday_on_or_before(timezone.localdate()) - datetime.timedelta(days=14)  # 3rd week is now
        self.programme = make_programme(start=self.start, weeks=4, support_per_day=2500, support_cap_per_day=2000,
                                        support_budget=20000)
        _, self.biz = make_business("+970599200001", name="مخبز")
        _, self.biz2 = make_business("+970599200002", name="بقالة")
        services.add_business(self.programme, self.biz, self.start)
        services.add_business(self.programme, self.biz2, self.start)
        self.workers = [make_worker(f"+9705992001{i:02d}") for i in range(6)]
        self.finance = make_member(self.programme, MemberRole.FINANCE, email="fin@example.org")

    def day(self, offset, status=None, proof="", business=None, worker=0):
        return make_day(self.programme, business or self.biz, self.workers[worker], self.start + datetime.timedelta(days=offset),
                        status, proof)

    def test_week_runs_saturday_to_friday(self):
        sat = datetime.date(2026, 12, 5)  # a Saturday
        self.assertEqual(sat.weekday(), 5)
        for offset in range(7):
            self.assertEqual(L.week_start(sat + datetime.timedelta(days=offset)), sat)
        self.assertEqual(L.week_start(sat - datetime.timedelta(days=1)), sat - datetime.timedelta(days=7))
        self.assertEqual(len(L.programme_weeks(self.programme)), 4)

    def test_day_types(self):
        self.day(0, VP, "WORKER_ACK")
        self.day(1, VP, "ADMIN_PHONE", worker=1)
        self.day(2, VP, "DISPUTE_RESOLVED", worker=2)
        self.day(3, "AWAITING_ACK", worker=3)
        self.day(4, "DISPUTED", worker=4)
        self.day(5, None, worker=5)  # accepted, not finished
        make_day(self.programme, self.biz, self.workers[0], timezone.localdate() + datetime.timedelta(days=2))  # future
        c = L.count(L.days(self.programme))
        self.assertEqual((c.verified, c.other_proof, c.pending, c.awaiting_ack, c.open_dispute), (1, 2, 3, 1, 1))
        self.assertEqual(c.wages_paid, 3 * 5000)

    def test_due_is_verified_days_times_capped_share(self):
        for i in range(3):
            self.day(i, VP, "WORKER_ACK", worker=i)
        self.day(3, VP, "ADMIN_PHONE", worker=3)  # never counted automatically
        ledger = L.Ledger(self.programme)
        line = ledger.line(self.start, self.biz.pk)
        self.assertEqual((line.verified_days, line.rate, line.amount_due), (3, 2000, 6000))  # min(2500, 2000)
        self.assertEqual(ledger.line(self.start, self.biz2.pk).amount_due, 0)

    def test_weekly_cap_per_business(self):
        self.programme.weekly_days_cap_per_business = 2
        self.programme.save()
        for i in range(4):
            self.day(i, VP, "WORKER_ACK", worker=i)
        line = L.Ledger(self.programme).line(self.start, self.biz.pk)
        self.assertEqual((line.verified_raw, line.verified_days, line.amount_due), (4, 2, 4000))

    def test_payment_freezes_the_line_and_notifies_the_business(self):
        self.day(0, VP, "WORKER_ACK")
        payment = L.record_payment(self.programme, self.start, self.biz.pk, " TRX-55 ", self.finance.user)
        self.assertEqual((payment.amount, payment.reference, payment.business_status), (2000, "TRX-55", "PENDING"))
        stored = StatementLine.objects.get()
        self.assertEqual((stored.verified_days, stored.amount_due), (1, 2000))
        note = Notification.objects.get(recipient=self.biz.user)
        self.assertEqual(note.notification_type, "SUPPORT_PAYMENT_RECORDED")
        self.assertEqual(note.body, "سجّلت جمعية الأمل دفعة دعم بقيمة ٢٠ شيكل عن الأسبوع ١. أكّد استلامها.")
        self.assertEqual((note.related_model, note.related_id), ("SupportPayment", str(payment.pk)))
        event = AuditEvent.objects.get(action="org_payment_recorded")
        self.assertEqual(event.details["amount"], 2000)
        # Frozen: a day verified later does not change this line.
        self.day(1, VP, "WORKER_ACK", worker=1)
        line = L.Ledger(self.programme).line(self.start, self.biz.pk)
        self.assertEqual((line.verified_days, line.amount_due), (1, 2000))

    def test_late_day_goes_to_the_next_open_week_as_an_adjustment(self):
        self.day(0, VP, "WORKER_ACK")
        L.record_payment(self.programme, self.start, self.biz.pk, "T1", self.finance.user)
        self.day(1, VP, "WORKER_ACK", worker=1)  # verified after its week was frozen
        self.day(7, VP, "WORKER_ACK", worker=2)  # week 2's own day
        ledger = L.Ledger(self.programme)
        week2 = self.start + datetime.timedelta(days=7)
        line = ledger.line(week2, self.biz.pk)
        self.assertEqual((line.verified_days, line.adjustment_days, line.amount_due), (1, 1, 4000))
        L.record_payment(self.programme, week2, self.biz.pk, "T2", self.finance.user)
        adj = StatementAdjustment.objects.get()
        self.assertEqual((adj.days, adj.amount, adj.source_line.statement.week_start), (1, 2000, self.start))
        # Settled once: nothing moves to week 3.
        week3 = self.start + datetime.timedelta(days=14)
        self.assertEqual(L.Ledger(self.programme).line(week3, self.biz.pk).adjustment_days, 0)

    def test_cannot_pay_twice_or_nothing_or_without_reference(self):
        self.day(0, VP, "WORKER_ACK")
        with self.assertRaisesMessage(L.PaymentError, "reference_required"):
            L.record_payment(self.programme, self.start, self.biz.pk, "  ", self.finance.user)
        L.record_payment(self.programme, self.start, self.biz.pk, "T", self.finance.user)
        with self.assertRaisesMessage(L.PaymentError, "already_paid"):
            L.record_payment(self.programme, self.start, self.biz.pk, "T", self.finance.user)
        with self.assertRaisesMessage(L.PaymentError, "nothing_due"):
            L.record_payment(self.programme, self.start, self.biz2.pk, "T", self.finance.user)
        self.assertEqual(SupportPayment.objects.count(), 1)

    def test_business_confirms_or_says_not_received(self):
        self.day(0, VP, "WORKER_ACK")
        payment = L.record_payment(self.programme, self.start, self.biz.pk, "T", self.finance.user)
        L.respond_to_payment(payment, self.biz.user, received=False)
        payment.refresh_from_db()
        self.assertEqual(payment.business_status, BusinessConfirmation.NOT_RECEIVED)
        with self.assertRaises(L.PaymentError):
            L.respond_to_payment(payment, self.biz.user, received=True)
        self.assertTrue(AuditEvent.objects.filter(action="support_payment_not_received").exists())

    def test_budget_percent(self):
        for i in range(5):
            self.day(i, VP, "WORKER_ACK", worker=i)
        ledger = L.Ledger(self.programme)
        self.assertEqual((ledger.budget_used, ledger.budget_percent), (10000, 50))
        self.day(7, VP, "WORKER_ACK", worker=5)
        for i in range(3):
            self.day(8 + i, VP, "WORKER_ACK", business=self.biz2, worker=i)
        self.assertEqual(L.Ledger(self.programme).budget_percent, 90)
