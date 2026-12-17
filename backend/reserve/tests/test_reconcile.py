"""Reconciliation across several accounts: the app's total of Wathb money (the fund, the «وَثْب يدفع عنكم» budgets,
the reserved balances, the operating money) against the sum of one count of every active account; every movement
keeps them equal (a top-up, a payout and its fee, a refund, the operating funding); a difference shows; every active
account must be counted; a count is due within 24h of a week's close."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from fund import chuffed, services
from reserve import closing, reconcile
from reserve.models import MoneyAccount, WagePayout
from reserve.tests.helpers import SHARE_PER_DAY, SUPPORT, PastWeekFixture
from reserve.tests.test_weeks import ON

URL = "/api/v1/admin/reserve/"


@ON
class ReconcileTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(money=200_000)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.wallet = MoneyAccount.objects.create(name="المحفظة التجارية", kind="MERCHANT_WALLET")
        self.bank = MoneyAccount.objects.create(name="حساب الصندوق", kind="BANK")
        self.old = MoneyAccount.objects.create(name="حساب قديم", kind="OTHER", active=False)
        from fund.models import Campaign
        from programmes.models import Institution, InstitutionKind
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        parsed = chuffed.Parsed(donation_id="d-1", campaign_id="", amount=10_000, currency="USD",
                                converted_amount=10_000, donated_at=timezone.now(), email="a@example.com",
                                first_name="A", category="FOOD")
        donation = chuffed.record(parsed, Campaign.objects.create(fund=fund, title_ar="ح", title_en="C",
                                                                   status="LIVE"), "CSV")[0]
        services.record_transfer(timezone.localdate(), 50_000, "B-1", [donation])
        self.share = self.seats[0].share

    def count(self, wallet, bank):
        return self.api.post(f"{URL}reconciliation/", {"balances": [{"account": self.wallet.pk, "balance": wallet},
                                                                     {"account": self.bank.pk, "balance": bank}]},
                             format="json")

    def test_every_part_and_the_counts_add_up_through_the_movements(self):
        held = reconcile.holdings()
        self.assertEqual((held["fund"], held["wathb_programmes"], held["reserved_balances"], held["operating"]),
                         (50_000, 200_000, self.share, 0))
        r = self.count(200_000 + self.share, 50_000)
        self.assertEqual((r.status_code, r.data["matches"]), (201, True), r.data)
        # Wathb funds its fees; a wage is paid (fee 50); a top-up arrives with its fee on Wathb.
        self.api.post(f"{URL}operating/", {"kind": "FUNDING", "amount": 1_000, "reference": "OP-1"}, format="json")
        _create_wage_obligation(self.assignment())
        payout = WagePayout.objects.get()
        self.api.post(f"{URL}payouts/{payout.pk}/sent/", {"reference": "JP-1", "fee": 50}, format="json")
        with self.settings(RESERVE_TOPUP_FEE_BEARER="wathb"):
            self.api.post(f"{URL}topups/", {"business": self.members[0].pk, "programme": self.p.pk,
                                            "amount_sent": 10_000, "fee": 100, "reference": "JP-T",
                                            "source_wallet": "0599"}, format="json")
        refund = closing.request_refund(self.p, self.members[0], self.members[0].user)
        self.api.post(f"{URL}refunds/{refund.pk}/sent/", {"reference": "JP-R", "fee": 30}, format="json")
        wallet = 200_000 + self.share + 1_000 - SUPPORT - SHARE_PER_DAY - 50 + (10_000 - 100) - 10_000
        held = reconcile.holdings()
        self.assertEqual((held["operating"], held["total"]), (1_000 - 50 - 100, wallet + 50_000))
        self.assertTrue(self.count(wallet, 50_000).data["matches"])
        off = self.count(wallet - 700, 50_000).data
        self.assertEqual((off["matches"], off["difference"]["amount"]), (False, -700))

    def test_every_active_account_must_be_counted(self):
        r = self.api.post(f"{URL}reconciliation/", {"balances": [{"account": self.wallet.pk, "balance": 1}]},
                          format="json")
        self.assertEqual(r.data["error"], "missing")
        r = self.api.post(f"{URL}reconciliation/", {"balances": [
            {"account": self.wallet.pk, "balance": 1}, {"account": self.bank.pk, "balance": 1},
            {"account": self.old.pk, "balance": 1}]}, format="json")
        self.assertEqual(r.data["error"], "unknown_account")  # an inactive account is not counted
        self.assertEqual(self.count(-1, 0).data["error"], "balance")

    def test_operating_entries(self):
        self.assertEqual(self.api.post(f"{URL}operating/", {"kind": "FUNDING", "amount": -5},
                                       format="json").data["error"], "amount")
        self.assertEqual(self.api.post(f"{URL}operating/", {"kind": "ADJUSTMENT", "amount": -5},
                                       format="json").data["error"], "note")
        self.assertEqual(self.api.post(f"{URL}operating/", {"kind": "PAYOUT_FEE", "amount": -5, "note": "x"},
                                       format="json").data["error"], "operating_kind")
        self.api.post(f"{URL}operating/", {"kind": "ADJUSTMENT", "amount": -5, "note": "رسوم بنكية"}, format="json")
        self.assertEqual(self.api.get(f"{URL}operating/").data["total"]["amount"], -5)

    def test_a_count_is_due_after_a_weeks_close(self):
        closing.close_weeks(self.week.closes_at + datetime.timedelta(hours=1))
        due = reconcile.due(self.week.closes_at + datetime.timedelta(hours=2))
        self.assertEqual([(w["id"], w["overdue"]) for w in due["reconcile_weeks"]], [(self.week.pk, False)])
        late = reconcile.due(timezone.now() + datetime.timedelta(days=30))
        self.assertTrue(late["reconcile_weeks"][0]["overdue"])
        reconcile.record([{"account": self.wallet.pk, "balance": 0}, {"account": self.bank.pk, "balance": 0}],
                         self.admin, as_of=self.week.closes_at + datetime.timedelta(hours=3))  # the count after it
        self.assertEqual(reconcile.due(timezone.now() + datetime.timedelta(days=30))["reconcile_weeks"], [])

    def test_accounts_are_added_and_turned_off(self):
        r = self.api.post(f"{URL}accounts/", {"name": "حساب بنكي ٢", "kind": "BANK", "last4": "IL12 3456"},
                          format="json")
        self.assertEqual((r.status_code, r.data["last4"]), (201, "3456"))
        self.api.post(f"{URL}accounts/", {"id": r.data["id"], "active": False}, format="json")
        self.assertEqual(len(self.api.get(f"{URL}reconciliation/").data["accounts"]), 2)
