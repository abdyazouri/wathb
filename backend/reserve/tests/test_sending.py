"""Sending payouts in manual mode: only from QUEUED; the same reference twice changes nothing (retry, double tap);
another reference for a sent payout is refused, also when two admins send at once; never while a dispute is open; the
fee on Wathb's operating account (the worker gets the full wage); the worker acknowledges as today; a failed transfer
(or the admin's reject on «لم أستلم أجري») is marked, its money held again and the payout queued for a new transfer;
no balance ever goes below zero."""
import threading

from django.db import connection
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from disputes.models import Dispute, DisputeStatus
from reserve import ledger
from reserve.models import EntryKind, OperatingEntry, PayoutStatus, PayoutTransfer, ReserveEntry, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, WAGE, PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.models import PaymentDeclaration, WageObligation, WageObligationStatus

URL = "/api/v1/admin/reserve/payouts/"


class SendingBase(PastWeekFixture):
    def setUp(self):
        self.past_setup()
        self.task = self.assignment()
        _create_wage_obligation(self.task)
        self.payout = WagePayout.objects.get()
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def send(self, reference="JP-OUT-1", fee=0):
        return self.api.post(f"{URL}{self.payout.pk}/sent/", {"reference": reference, "fee": fee}, format="json")


@ON
class SendingTests(SendingBase, TestCase):
    def test_the_queue_then_sent_then_the_worker_acknowledges(self):
        row = self.api.get(URL).data[0]
        self.assertEqual((row["id"], row["wage"]["amount"], row["payee_wallet"]), (self.payout.pk, WAGE,
                                                                                    self.task.worker.phone))
        with self.captureOnCommitCallbacks(execute=True):
            r = self.send(fee=100)
        self.assertEqual((r.status_code, r.data["status"]), (200, "SENT"), r.data)
        self.assertEqual(self.account().held, 0)
        self.assertEqual(OperatingEntry.objects.get().amount, -100)  # Wathb bears the fee: the full wage arrives
        declaration = PaymentDeclaration.objects.get()
        self.assertEqual((declaration.declared_amount, declaration.payee_wallet, declaration.provider_confirmed),
                         (WAGE, self.task.worker.phone, False))
        wage = WageObligation.objects.get()
        self.assertEqual(wage.status, WageObligationStatus.AWAITING_ACK)
        worker = APIClient()
        worker.force_authenticate(self.task.worker)
        r = worker.post(f"/api/v1/wages/{wage.pk}/acknowledge/", {"password": "P@ss1234"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(WageObligation.objects.get().status, WageObligationStatus.VERIFIED_PAID)

    def test_the_same_reference_twice_changes_nothing_another_is_refused(self):
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(self.send().status_code, 200)
        self.assertEqual(PayoutTransfer.objects.count(), 1)
        self.assertEqual(ReserveEntry.objects.filter(kind=EntryKind.PAYOUT).count(), 1)
        r = self.send("JP-OTHER")
        self.assertEqual((r.status_code, r.data["error"]), (409, "already_sent"))

    def test_never_while_a_dispute_is_open(self):
        Dispute.objects.create(category="WAGE_DISPUTED", assignment=self.task, raised_by=self.task.worker,
                               description="x", status=DisputeStatus.OPEN)
        r = self.send()
        self.assertEqual((r.status_code, r.data["error"]), (409, "held"))
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.HELD)
        self.assertEqual(self.account().held, SHARE_PER_DAY)  # still held, both shares

    def test_a_failed_transfer_is_marked_and_queued_again(self):
        self.send()
        r = self.api.post(f"{URL}{self.payout.pk}/failed/", {"reason": "رقم المحفظة خاطئ"}, format="json")
        self.assertEqual((r.status_code, r.data["status"]), (200, "QUEUED"), r.data)
        self.assertEqual(self.account().held, SHARE_PER_DAY)
        self.assertEqual(WageObligation.objects.get().status, WageObligationStatus.DUE)
        r = self.send("JP-OUT-1")  # the failed one stays, and is named as such
        self.assertEqual(r.data["error"], "failed_reference")
        self.assertEqual(r.data["detail"], "هذا رقم التحويل الذي لم يصل. اكتب رقم التحويل الجديد.")
        self.assertEqual(self.send("JP-OUT-2").data["status"], "SENT")
        self.assertEqual(self.account().held, 0)
        transfers = list(PayoutTransfer.objects.order_by("pk").values_list("reference", "failed_at"))
        self.assertEqual([r for r, _ in transfers], ["JP-OUT-1", "JP-OUT-2"])
        self.assertIsNotNone(transfers[0][1])
        self.assertEqual(ledger.entries_total(self.account()), self.account().total)

    def test_the_admins_reject_on_not_received_queues_it_again(self):
        self.send()
        wage = WageObligation.objects.get()
        worker = APIClient()
        worker.force_authenticate(self.task.worker)
        worker.post(f"/api/v1/wages/{wage.pk}/dispute-payment/", {"reason": "لم يصل"}, format="json")
        declaration = PaymentDeclaration.objects.get()
        r = self.api.post(f"/api/v1/wages/{wage.pk}/declarations/{declaration.pk}/verify/",
                          {"action": "reject", "review_notes": "التحويل لم يصل"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)
        self.assertEqual(self.account().held, SHARE_PER_DAY)


@ON
class ConcurrentSendTests(SendingBase, TransactionTestCase):
    def test_two_admins_send_at_once_with_different_references(self):
        barrier = threading.Barrier(2)
        codes = []

        def send(reference):
            try:
                barrier.wait()
                api = APIClient()
                api.force_authenticate(self.admin)
                codes.append(api.post(f"{URL}{self.payout.pk}/sent/", {"reference": reference},
                                      format="json").status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=send, args=(f"JP-C-{i}",)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(codes), [200, 409])
        self.assertEqual(PayoutTransfer.objects.count(), 1)
        self.assertEqual(self.account().held, 0)


@ON
class AppFieldsTests(SendingBase, TestCase):
    def test_the_wage_list_says_wathb_pays_and_the_admin_sees_the_weeks(self):
        business = APIClient()
        business.force_authenticate(self.members[0].user)
        rows = business.get("/api/v1/wages/").data
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        self.assertEqual([r["paid_by_wathb"] for r in rows], [True])
        week = self.api.get("/api/v1/admin/reserve/weeks/").data[0]
        self.assertEqual((week["id"], week["support_used"]["amount"], week["seats"][0]["business"]["id"]),
                         (self.week.pk, 2_000, self.members[0].pk))
