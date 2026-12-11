"""Direct donations: money that reached the fund's wallet without Chuffed. Received at once, into the category's
pool (or waiting for the donor's choice), thanked with a reference code, shown as direct to the admin and the
donor, no fee unless entered, corrected only by reversing entries before use, audited without the email."""
import datetime
import json
import re
from types import SimpleNamespace
from unittest import mock

from django.utils import timezone

from accounts.models import Role, User
from audit.models import AuditEvent
from fund import services
from fund.models import (
    FEE_ACCOUNT, CategorySource, Donation, DonationSource, EntryKind, FundSettings, OutboxEmail, OutboxStatus,
    PoolEntry,
)
from fund.tests.test_fund import FundTestBase
from programmes.models import FundingPath, Programme

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
CODE = re.compile(r"WTHB-[0-9A-Z]{4}-[0-9A-Z]{4}")
URL = "/api/v1/admin/fund/donations/direct/"


class DirectTestBase(FundTestBase):
    def setUp(self):
        super().setUp()
        Programme.objects.create(
            institution=self.fund, name="Fund construction", start_date=TODAY, end_date=TODAY + 60 * DAY,
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=1_000_000,
            category="CONSTRUCTION", funding_path=FundingPath.FUND, share_payment_method="x")
        FundSettings.objects.create(fee_percent=5)  # Chuffed donations pay it; direct ones do not

    def record(self, **changes):
        body = {"ils_received": 30_000, "received_on": TODAY.isoformat(), "email": "Rana@Example.org",
                "first_name": "Rana", "category": "CONSTRUCTION", "wallet_reference": "JP-552901", **changes}
        return self.client.post(URL, body, format="json", **self.auth())

    def code(self, donation):
        return CODE.search(OutboxEmail.objects.filter(donation=donation).latest("pk").body).group(0)


class RecordTests(DirectTestBase):
    def test_received_at_once_into_the_pool_without_a_fee(self):
        r = self.record()
        self.assertEqual(r.status_code, 201, r.data)
        d = Donation.objects.get(pk=r.data["id"])
        self.assertEqual((d.source, d.state, d.campaign, d.amount, d.currency), (DonationSource.DIRECT, "RECEIVED",
                                                                                 None, 30_000, "ILS"))
        self.assertTrue(d.transfer.direct)
        self.assertEqual((d.transfer.ils_received, d.transfer.bank_reference, d.transfer.received_on),
                         (30_000, "JP-552901", TODAY))
        self.assertEqual((d.category, d.category_source), ("CONSTRUCTION", CategorySource.ADMIN))
        self.assertEqual(services.balance("CONSTRUCTION"), 30_000)
        self.assertEqual(services.balance(FEE_ACCOUNT), 0)
        self.assertEqual(d.donor.email, "rana@example.org")
        self.assertEqual((r.data["direct"], r.data["campaign_id"], r.data["campaign"], r.data["wallet_reference"]),
                         (True, 0, "تبرع مباشر", "JP-552901"))
        self.assertEqual((r.data["source_display"], r.data["fee"]["amount"], r.data["can_reverse"]),
                         ("مباشر إلى محفظة الصندوق", 0, True))
        email = OutboxEmail.objects.get(donation=d)
        self.assertEqual(email.kind, "donation_thanks")
        self.assertIn("donation of ₪300.00", email.body)
        self.assertEqual(d.reference_hash, services.reference_hash(self.code(d)))

    def test_an_entered_fee_and_an_original_amount(self):
        r = self.record(fee=1_500, original_amount=10_000, original_currency="usd")
        self.assertEqual(r.status_code, 201, r.data)
        d = Donation.objects.get(pk=r.data["id"])
        self.assertEqual((d.amount, d.currency, d.ils_received), (10_000, "USD", 30_000))
        self.assertEqual(services.balance("CONSTRUCTION"), 28_500)
        self.assertEqual(services.balance(FEE_ACCOUNT), 1_500)
        self.assertIn("donation of $100.00", OutboxEmail.objects.get(donation=d).body)

    def test_without_a_category_it_waits_for_the_donor(self):
        r = self.record(category="")
        d = Donation.objects.get(pk=r.data["id"])
        self.assertEqual(d.state, "UNASSIGNED")
        self.assertFalse(PoolEntry.objects.filter(donation=d).exists())
        self.assertEqual(services.unassigned_total(), 30_000)
        login = self.client.post("/donor/login/", {"email": "rana@example.org", "code": self.code(d)})
        self.assertRedirects(login, "/donor/choose/", fetch_redirect_response=False)
        self.client.post("/donor/choose/", {"donation": d.pk, "category": "CONSTRUCTION"})
        d.refresh_from_db()
        self.assertEqual((d.category, d.category_source), ("CONSTRUCTION", CategorySource.DONOR))
        self.assertEqual(services.balance("CONSTRUCTION"), 30_000)  # no fee here either

    def test_the_donor_sees_it_arrive_directly(self):
        d = Donation.objects.get(pk=self.record().data["id"])
        self.client.post("/donor/login/", {"email": "rana@example.org", "code": self.code(d)})
        page = self.client.get("/donor/?lang=ar").content.decode()
        self.assertIn("وصل مباشرة إلى صندوق غزة", page)
        self.assertIn("تبرع مباشر", page)
        self.assertNotIn("وصل على Chuffed", page)
        self.assertNotIn("في الطريق إلى غزة", page)
        english = self.client.get("/donor/?lang=en").content.decode()
        self.assertIn("Arrived directly in the Gaza fund", english)
        self.assertNotIn("Received on Chuffed", english)

    def test_refused(self):
        cases = [
            (dict(category="CLEANING"), "category_without_programme"),  # no fund programme
            (dict(wallet_reference=" "), "wallet_reference_required"),
            (dict(received_on=(TODAY + DAY).isoformat()), "future_date"),
            (dict(ils_received=0), "ils_required"),
            (dict(ils_received="300"), "ils_required"),
            (dict(fee=30_000), "bad_fee"),
            (dict(original_amount=10_000), "original_amount_and_currency"),
            (dict(original_amount=10_000, original_currency="DOLLARS"), "original_amount_and_currency"),
            (dict(email="not-an-email"), "donor_email_required"),
        ]
        for changes, code in cases:
            r = self.record(**changes)
            self.assertEqual((r.status_code, r.data.get("error")), (400, code), changes)
        self.assertFalse(Donation.objects.exists())
        self.assertEqual(self.record().status_code, 201)
        self.assertEqual(self.record(email="other@example.org").data["error"], "duplicate_wallet_reference")

    def test_admin_only(self):
        worker = User.objects.create_user("+970599900077", "Worker-Pass-2026", role=Role.WORKER, is_verified=True)
        from rest_framework_simplejwt.tokens import RefreshToken
        token = {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(worker).access_token}"}
        r = self.client.post(URL, {"ils_received": 100}, format="json", **token)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get(URL, **token).status_code, 403)

    def test_categories_and_the_admin_lists(self):
        self.assertEqual(self.client.get(URL, **self.auth()).data,
                         {"categories": [{"value": "CONSTRUCTION", "label": "بناء وترميم"}]})
        self.record()
        self.donation()  # a Chuffed one
        rows = self.client.get("/api/v1/admin/fund/donations/?source=DIRECT", **self.auth()).data
        self.assertEqual([r["source"] for r in rows], ["DIRECT"])
        both = self.client.get("/api/v1/admin/fund/donations/", **self.auth()).data
        self.assertEqual(sorted(r["direct"] for r in both), [False, True])
        transfers = self.client.get("/api/v1/admin/fund/transfers/", **self.auth()).data
        self.assertEqual([t["direct"] for t in transfers], [True])

    def test_audited_without_the_email(self):
        d = Donation.objects.get(pk=self.record().data["id"])
        event = AuditEvent.objects.get(action="fund_direct_donation_recorded")
        self.assertEqual(event.actor, self.admin)
        self.assertEqual((event.details["ils_received"], event.details["received_on"]), (30_000, TODAY.isoformat()))
        stored = json.dumps(list(AuditEvent.objects.values("details")), default=str).lower()
        self.assertNotIn("rana@example.org", stored)
        self.assertEqual(event.object_id, str(d.pk))


class ReverseTests(DirectTestBase):
    def reverse(self, donation, reason="مبلغ خاطئ"):
        return self.client.post(f"/api/v1/admin/fund/donations/{donation.pk}/reverse/", {"reason": reason},
                                format="json", **self.auth())

    def test_a_mistake_before_use_is_reversed_never_deleted(self):
        d = Donation.objects.get(pk=self.record(fee=1_000).data["id"])
        code = self.code(d)
        r = self.reverse(d)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["reversed"], r.data["reversal_reason"], r.data["can_reverse"]),
                         (True, "مبلغ خاطئ", False))
        self.assertTrue(Donation.objects.filter(pk=d.pk).exists())
        self.assertEqual(services.balance("CONSTRUCTION"), 0)
        self.assertEqual(services.balance(FEE_ACCOUNT), 0)
        reversals = PoolEntry.objects.filter(donation=d, kind=EntryKind.REVERSAL)
        self.assertEqual(sorted(reversals.values_list("account", "amount")), [("CONSTRUCTION", -29_000),
                                                                              (FEE_ACCOUNT, -1_000)])
        self.assertEqual(PoolEntry.objects.filter(donation=d).count(), 4)  # the originals stay
        self.assertIsNone(services.find_by_reference(code))  # its code no longer opens the portal
        login = self.client.post("/donor/login/", {"email": "rana@example.org", "code": code})
        self.assertEqual(login.status_code, 401)
        event = AuditEvent.objects.get(action="fund_direct_donation_reversed")
        self.assertEqual((event.actor, event.details["ils_received"]), (self.admin, 30_000))
        again = self.reverse(d)
        self.assertEqual(again.data["error"], "reversed")
        self.assertEqual(self.client.post(f"/api/v1/admin/fund/donations/{d.pk}/category/",
                                          {"category": "CONSTRUCTION"}, format="json", **self.auth()).status_code, 400)

    def test_an_unsent_thank_you_is_not_sent(self):
        d = Donation.objects.get(pk=self.record(category="").data["id"])
        self.reverse(d)
        email = OutboxEmail.objects.get(donation=d)
        self.assertEqual(email.status, OutboxStatus.FAILED)
        self.assertNotRegex(email.body, CODE)
        self.assertEqual(services.unassigned_total(), 0)
        # the fallback never gives a reversed donation a category
        Donation.objects.filter(pk=d.pk).update(donated_at=timezone.now() - 90 * DAY,
                                                created_at=timezone.now() - 90 * DAY)
        self.assertEqual(services.apply_fallbacks(), 0)

    def test_not_once_used(self):
        d = Donation.objects.get(pk=self.record().data["id"])
        with mock.patch("fund.attribution.load", return_value=({d.pk: SimpleNamespace(used=2_000)}, {})):
            r = self.reverse(d)
            listed = self.client.get("/api/v1/admin/fund/donations/", **self.auth()).data[0]
        self.assertEqual((r.status_code, r.data["error"]), (409, "already_used"))
        self.assertFalse(listed["can_reverse"])
        self.assertEqual(services.balance("CONSTRUCTION"), 30_000)

    def test_not_while_reserved_for_programmes(self):
        d = Donation.objects.get(pk=self.record().data["id"])
        services.append_entry("CONSTRUCTION", EntryKind.RESERVE, -20_000, note="week")
        r = self.reverse(d)
        self.assertEqual((r.status_code, r.data["error"]), (409, "pool_below_zero"))
        self.assertIsNone(Donation.objects.get(pk=d.pk).reversed_at)

    def test_only_direct_ones_and_with_a_reason(self):
        chuffed_one = self.donation(category="CONSTRUCTION")
        self.assertEqual(self.reverse(chuffed_one).data["error"], "not_direct")
        d = Donation.objects.get(pk=self.record().data["id"])
        self.assertEqual(self.reverse(d, reason=" ").data["error"], "reason_required")

    def test_attribution_drops_a_reversed_credit(self):
        from fund import attribution
        d = Donation.objects.get(pk=self.record().data["id"])
        self.reverse(d)
        self.assertNotIn(d.pk, attribution.load()[0])
