"""The Wathb Fund: webhook signature, duplicates, payload parsing, CSV, the largest-remainder split, fees, pools,
the fallback rule, reference codes, the demo endpoint, and that no address or phone is ever stored."""
import datetime
import json
import re

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role, User
from audit.models import AuditEvent
from fund import chuffed, services
from fund.models import (
    FEE_ACCOUNT, Campaign, CampaignStatus, CategorySource, Donation, Donor, EntryKind, OutboxEmail, PoolEntry,
)
from programmes.models import FundingPath, Institution, InstitutionKind, Programme

SECRET = "test-webhook-secret"
KEYS = dict(CHUFFED_WEBHOOK_SECRET=SECRET, DONOR_REF_HASH_KEY="test-reference-key")
TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)

# Built from the field list of the developer guide (its own example JSON has syntax errors): one key, "data"; money
# objects in minor units.
CONFIRMED = {"data": {
    "id": 9001, "created_at": "2026-12-01T10:00:00Z",
    "donation": {"amount": 1295, "currency": "USD"}, "total": {"amount": 1495, "currency": "USD"},
    "donation_converted": {"amount": 895, "currency": "USD"},
    "recurring": False, "recurring_period": "monthly", "recurring_iteration": 0,
    "payment_type": "stripe", "payment_vendor": {"name": "stripe", "reference": "pi_123"},
    "visibility": "anonymous", "recipient": {"type": "campaign", "id": "c-123"},
    "campaign": {"id": "c-123", "title": "Back a day of work"},
    "identity": {"email": "Ada@Example.com", "first_name": "Ada", "last_name": "Lovelace",
                 "address": "1 Secret Street, Springfield 12345", "phone": "+15551234567",
                 "subscriptions": {"campaign": True}},
    "perk": {"title": "A day of construction work", "multiplier": 1, "answer": "Construction"},
}}


def with_data(**changes):
    return {"data": {**CONFIRMED["data"], **changes}}


def sign(payload):
    raw = json.dumps(payload).encode()
    return raw, chuffed.signature(raw, SECRET)


@override_settings(**KEYS)
class FundTestBase(APITestCase):
    def setUp(self):
        self.fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        self.campaign = Campaign.objects.create(fund=self.fund, title_ar="حملة", title_en="Campaign",
                                                status=CampaignStatus.LIVE, currency="USD", chuffed_campaign_id="c-123")
        self.admin = User.objects.create_user("+970599900001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)

    def post_hook(self, payload, signature=None):
        raw, good = sign(payload)
        return self.client.post("/hooks/chuffed/", raw, content_type="application/json",
                                HTTP_SIGNATURE=good if signature is None else signature)

    def donation(self, amount=1000, converted=1000, category="", currency="USD", email="d@example.com", n=1):
        parsed = chuffed.Parsed(donation_id=f"t-{n}-{email}", campaign_id="", amount=amount, currency=currency,
                                converted_amount=converted, donated_at=timezone.now(), email=email, first_name="D",
                                category=category)
        return chuffed.record(parsed, self.campaign, "CSV")[0]

    def auth(self):
        return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(self.admin).access_token}"}


class WebhookTests(FundTestBase):
    def test_signature_hex_and_base64_valid_others_refused(self):
        import base64
        import hashlib
        import hmac as hmac_module
        raw = json.dumps(CONFIRMED).encode()
        digest = hmac_module.new(SECRET.encode(), raw, hashlib.sha256).digest()
        post = lambda sig: self.client.post("/hooks/chuffed/", raw, content_type="application/json", HTTP_SIGNATURE=sig)
        self.assertEqual(post("0" * 64).status_code, 401)
        self.assertEqual(post("").status_code, 401)
        self.assertEqual(post(base64.b64encode(b"x" * 32).decode()).status_code, 401)
        self.assertEqual(post(base64.b64encode(digest).decode()).json()["status"], "created")
        self.assertEqual(post(digest.hex()).json()["status"], "duplicate")
        self.assertEqual(post(digest.hex().upper()).json()["status"], "duplicate")
        with override_settings(CHUFFED_WEBHOOK_SECRET=""):
            self.assertEqual(post(digest.hex()).status_code, 503)

    def test_duplicate_delivery_is_a_no_op(self):
        self.assertEqual(self.post_hook(CONFIRMED).json()["status"], "created")
        self.assertEqual(self.post_hook(CONFIRMED).json()["status"], "duplicate")
        self.assertEqual(Donation.objects.count(), 1)
        self.assertEqual(OutboxEmail.objects.count(), 1)

    def test_accepted_without_the_trailing_slash(self):
        """Chuffed posts to /hooks/chuffed and follows no redirect: a 301 there lost a real donation."""
        raw, good = sign(CONFIRMED)
        post = lambda path, sig: self.client.post(path, raw, content_type="application/json", HTTP_SIGNATURE=sig)
        self.assertEqual(post("/hooks/chuffed", "0" * 64).status_code, 401)
        self.assertEqual(Donation.objects.count(), 0)
        first = post("/hooks/chuffed", good)
        self.assertEqual((first.status_code, first.json()["status"]), (200, "created"))
        self.assertEqual(post("/hooks/chuffed/", good).json()["status"], "duplicate")
        self.assertEqual(Donation.objects.count(), 1)
        self.assertEqual(self.client.get("/hooks/chuffed").status_code, 405)

    def test_the_payload_chuffed_really_sends(self):
        """The shape of the first real donation (23 Dec 2026, read in Chuffed's webhook log, all values changed):
        amounts are strings of minor units, ids are UUIDs, and the optional fields are null."""
        campaign_id = "01a29bcb-0000-7000-8000-000000000001"
        Campaign.objects.filter(pk=self.campaign.pk).update(chuffed_campaign_id="")
        real = {"data": {
            "id": "01a2a45f-0000-7000-8000-000000000002", "created_at": "2026-12-23T19:27:24Z",
            "donation": {"amount": "500", "currency": "USD"}, "total": {"amount": "500", "currency": "USD"},
            "donation_converted": None, "recurring": False, "recurring_period": None, "recurring_iteration": None,
            "payment_type": "stripe", "visibility": "visible",
            "payment_vendor": {"name": "stripe", "reference": "pi_000000000000000000000000"},
            "recipient": {"type": "campaign", "id": campaign_id},
            "campaign": {"id": campaign_id, "title": "Support a Day of Work in Gaza"}, "perk": None,
            "identity": {"email": "Ada@Example.com", "first_name": "Ada", "last_name": "Lovelace",
                         "subscriptions": {"campaign": True}, "address": None, "phone": None}}}
        raw, good = sign(real)
        r = self.client.post("/hooks/chuffed", raw, content_type="application/json", HTTP_SIGNATURE=good)
        self.assertEqual((r.status_code, r.json()["status"]), (200, "created"))
        donation = Donation.objects.get()
        self.assertEqual((donation.amount, donation.currency, donation.converted_amount), (500, "USD", 500))
        self.assertEqual(donation.chuffed_donation_id, real["data"]["id"])
        self.assertEqual(donation.donated_at, datetime.datetime(2026, 12, 23, 19, 27, 24, tzinfo=datetime.timezone.utc))
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.chuffed_campaign_id, campaign_id)
        self.assertEqual(OutboxEmail.objects.get().to_email, "ada@example.com")
        self.assertEqual(self.post_hook(real).json()["status"], "duplicate")

    def test_amount_strings_that_are_not_minor_units_are_refused(self):
        for amount in ("5.00", "5,00", "-500", "+500", " 500", "", "5e2", "٥٠٠", 5.0, None):
            r = self.post_hook(with_data(donation={"amount": amount, "currency": "USD"}))
            self.assertEqual((r.status_code, r.json()["status"]), (400, "donation_amount_not_integer"), repr(amount))
        self.assertEqual(Donation.objects.count(), 0)

    def test_payload_parsing(self):
        p = chuffed.parse(CONFIRMED)  # no event field needed
        self.assertEqual((p.donation_id, p.campaign_id, p.amount, p.currency, p.converted_amount),
                         ("9001", "c-123", 1295, "USD", 895))
        self.assertEqual((p.email, p.first_name, p.category), ("ada@example.com", "Ada", "CONSTRUCTION"))
        self.assertEqual(p.donated_at, datetime.datetime(2026, 12, 1, 10, tzinfo=datetime.timezone.utc))
        minimal = {"data": {"id": 7, "created_at": "2026-12-02T08:00:00Z",
                            "donation": {"amount": 2500, "currency": "gbp"},
                            "identity": {"email": "grace@example.com", "first_name": "Grace"}, "perk": None}}
        p = chuffed.parse(minimal)
        self.assertEqual((p.donation_id, p.amount, p.currency, p.converted_amount, p.category, p.campaign_id),
                         ("7", 2500, "GBP", None, "", ""))
        self.assertEqual(chuffed.parse(with_data(perk={"title": "تنظيف", "multiplier": 2, "answer": None})).category,
                         "CLEANING")

    def test_units_are_never_guessed(self):
        for donation, reason in (({"amount": "12.95", "currency": "USD"}, "donation_amount_not_integer"),
                                 ({"amount": 12.95, "currency": "USD"}, "donation_amount_not_integer"),
                                 ({"amount": True, "currency": "USD"}, "donation_amount_not_integer"),
                                 ({"amount": -5, "currency": "USD"}, "donation_amount_not_integer"),
                                 ({"amount": 1295}, "donation_currency_missing"),
                                 (None, "donation_missing")):
            with self.subTest(donation=donation):
                with self.assertLogs("fund.chuffed", "WARNING") as logs:
                    r = self.post_hook(with_data(id=f"u-{reason}-{donation}", donation=donation))
                self.assertEqual((r.status_code, r.json()["status"]), (400, reason))
                self.assertIn(reason, logs.output[0])
        r = self.post_hook(with_data(donation_converted={"amount": "8.95", "currency": "USD"}))
        self.assertEqual(r.json()["status"], "donation_converted_amount_not_integer")
        for bad in ({"id": 1}, [1, 2], {"data": "x"}, {"data": {"id": 1, "donation": {"amount": 5, "currency": "USD"}}}):
            with self.subTest(bad=bad):
                self.assertEqual(self.post_hook(bad).status_code, 400)
        self.assertFalse(Donation.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(action="fund_webhook_unparsed").exists())

    def test_no_address_or_phone_is_stored(self):
        self.post_hook(CONFIRMED)
        stored = json.dumps([
            list(Donation.objects.values()), list(Donor.objects.values()), list(OutboxEmail.objects.values()),
            list(AuditEvent.objects.values("details")),
        ], default=str)
        for secret in ("Secret Street", "Springfield", "12345", "5551234567", "Lovelace", "pi_123", "phone",
                       "address"):
            self.assertNotIn(secret, stored)
        self.assertEqual(sorted(f.name for f in Donor._meta.get_fields() if f.concrete),
                         ["created_at", "email", "first_name", "id", "language"])



class CampaignBindingTests(FundTestBase):
    """Webhooks are set per Chuffed campaign in a partner's account that has other campaigns: a donation is recorded
    only on the Campaign carrying its campaign id; an unknown id binds the only unbound LIVE campaign, else 400."""

    def unbound(self, title="Pilot"):
        return Campaign.objects.create(fund=self.fund, title_ar="حملة", title_en=title, status=CampaignStatus.LIVE)

    def refused(self, payload):
        """400 no_campaign, and nothing stored: no donation, donor, email or campaign change."""
        before = (Donation.objects.count(), Donor.objects.count(), OutboxEmail.objects.count(),
                  list(Campaign.objects.values_list("pk", "chuffed_campaign_id")))
        r = self.post_hook(payload)
        self.assertEqual((r.status_code, r.json()["status"]), (400, "no_campaign"))
        self.assertEqual((Donation.objects.count(), Donor.objects.count(), OutboxEmail.objects.count(),
                          list(Campaign.objects.values_list("pk", "chuffed_campaign_id"))), before)

    def test_an_id_that_matches_is_recorded_on_it(self):
        other = self.unbound()  # a second LIVE campaign does not matter
        self.assertEqual(self.post_hook(CONFIRMED).json()["status"], "created")
        self.assertEqual(Donation.objects.get().campaign, self.campaign)
        other.refresh_from_db()
        self.assertEqual(other.chuffed_campaign_id, "")
        self.assertFalse(AuditEvent.objects.filter(action="fund_campaign_bound").exists())

    def test_the_first_donation_binds_the_only_unbound_live_campaign(self):
        self.campaign.status = CampaignStatus.CLOSED  # bound campaigns that are not LIVE are not candidates
        self.campaign.save()
        pilot = self.unbound()
        Campaign.objects.create(fund=self.fund, title_ar="مسودة", title_en="Draft")  # unbound but not LIVE
        r = self.post_hook(with_data(id=701, campaign={"id": "777", "title": "Back a day of work"}))
        self.assertEqual(r.json()["status"], "created")
        pilot.refresh_from_db()
        self.assertEqual(pilot.chuffed_campaign_id, "777")
        self.assertEqual(Donation.objects.get(chuffed_donation_id="701").campaign, pilot)
        bound = AuditEvent.objects.get(action="fund_campaign_bound")
        self.assertEqual((bound.model_name, bound.object_id), ("Campaign", str(pilot.pk)))
        self.assertEqual(bound.details, {"chuffed_campaign_id": "777", "chuffed_campaign_title": "Back a day of work"})
        # the next one from the same campaign matches without binding again
        self.assertEqual(self.post_hook(with_data(id=702, campaign={"id": "777"})).json()["status"], "created")
        self.assertEqual(AuditEvent.objects.filter(action="fund_campaign_bound").count(), 1)

    def test_after_binding_another_campaign_id_is_refused(self):
        self.campaign.delete()
        pilot = self.unbound()
        self.post_hook(with_data(id=701, campaign={"id": "777", "title": "Ours"}))
        self.refused(with_data(id=801, campaign={"id": "888", "title": "Someone else's campaign"}))
        pilot.refresh_from_db()
        self.assertEqual((pilot.status, pilot.chuffed_campaign_id), (CampaignStatus.LIVE, "777"))
        self.assertEqual(Donation.objects.count(), 1)
        refused = AuditEvent.objects.get(action="fund_webhook_no_campaign")
        self.assertEqual(refused.details, {"chuffed_donation_id": "801", "chuffed_campaign_id": "888",
                                           "chuffed_campaign_title": "Someone else's campaign"})

    def test_an_unknown_id_with_two_unbound_live_campaigns_is_refused(self):
        first, second = self.unbound("One"), self.unbound("Two")
        self.refused(with_data(id=901, campaign={"id": "999", "title": "x"}))
        self.assertEqual(Campaign.objects.filter(pk__in=[first.pk, second.pk], chuffed_campaign_id="").count(), 2)
        self.assertFalse(AuditEvent.objects.filter(action="fund_campaign_bound").exists())

    def test_an_unknown_id_with_no_unbound_live_campaign_is_refused(self):
        self.refused(with_data(id=902, campaign={"id": "999", "title": "x"}))  # self.campaign is LIVE but bound

    def test_no_campaign_id_uses_the_single_live_campaign(self):
        r = self.post_hook(with_data(id=1001, campaign=None, recipient=None))
        self.assertEqual(r.json()["status"], "created")
        self.assertEqual(Donation.objects.get(chuffed_donation_id="1001").campaign, self.campaign)
        self.assertFalse(AuditEvent.objects.filter(action="fund_campaign_bound").exists())
        self.unbound()  # two LIVE campaigns: refused as before
        self.refused(with_data(id=1002, campaign=None))

    def test_the_audit_events_carry_no_personal_data(self):
        self.campaign.delete()
        self.unbound()
        self.post_hook(with_data(id=1101, campaign={"id": "777", "title": "Ours"}))
        self.post_hook(with_data(id=1102, campaign={"id": "888", "title": "Theirs"}))
        events = AuditEvent.objects.filter(action__in=["fund_campaign_bound", "fund_webhook_no_campaign"])
        self.assertEqual(events.count(), 2)
        details = json.dumps(list(events.values_list("details", flat=True)))
        identity = CONFIRMED["data"]["identity"]
        for personal in (identity["email"], identity["email"].lower(), identity["first_name"], identity["last_name"],
                         "Secret Street", "5551234567", "email", "name", "address", "phone"):
            self.assertNotIn(personal, details)


class CsvTests(FundTestBase):
    CSV = ("ID,First Name,Last Name,Donation,Date,Email,Address,Locality,Postcode,Currency,Converted amount,"
           "Date (UTC),Perk answer,Phone\n"
           "501,Mary,Smith,$40.00,02/12/2026 10:00,mary@example.com,7 Lane,Town,999,AUD,26.40,2026-12-01 23:00:00,"
           "Cleaning,0400 000 000\n"
           "502,Omar,K,25.00,02/12/2026 11:00,omar@example.com,,,,USD,,2026-12-02 00:00:00,,\n"
           "503,Bad,Row,,02/12/2026 11:00,bad@example.com,,,,USD,,,,\n")

    def test_import_is_idempotent_on_id(self):
        first = chuffed.import_csv(self.CSV, self.campaign)
        self.assertEqual((first["created"], first["existing"], first["invalid_rows"]), (2, 0, [4]))
        mary = Donation.objects.get(chuffed_donation_id="501")
        self.assertEqual((mary.amount, mary.currency, mary.converted_amount, mary.category, mary.source),
                         (4000, "AUD", 2640, "CLEANING", "CSV"))
        self.assertEqual(Donation.objects.get(chuffed_donation_id="502").converted_amount, 2500)  # same currency
        again = chuffed.import_csv(self.CSV, self.campaign)
        self.assertEqual((again["created"], again["existing"]), (0, 2))
        self.assertEqual(Donation.objects.count(), 2)
        stored = json.dumps([list(Donation.objects.values()), list(Donor.objects.values())], default=str)
        for secret in ("7 Lane", "Town", "0400 000 000"):
            self.assertNotIn(secret, stored)

    def test_csv_fills_a_missing_converted_amount(self):
        self.post_hook(with_data(id=601, donation={"amount": 5000, "currency": "EUR"}, donation_converted=None))
        self.assertIsNone(Donation.objects.get(chuffed_donation_id="601").converted_amount)
        csv_text = "ID,Email,Donation,Currency,Converted amount\n601,ada@example.com,50.00,EUR,54.00\n"
        self.assertEqual(chuffed.import_csv(csv_text, self.campaign)["updated"], 1)
        self.assertEqual(Donation.objects.get(chuffed_donation_id="601").converted_amount, 5400)

    def test_webhook_cents_and_csv_whole_units_store_the_same(self):
        self.post_hook(with_data(id=111, donation={"amount": 1295, "currency": "USD"},
                                 donation_converted={"amount": 1295, "currency": "USD"}))
        csv_text = ("ID,Email,Donation,Currency,Converted amount\n"
                    "111,ada@example.com,12.95,USD,12.95\n"
                    "112,bo@example.com,12.95,USD,12.95\n"
                    "113,cy@example.com,\"$1,025.50\",USD,\n"
                    "114,di@example.com,12.955,USD,\n")
        summary = chuffed.import_csv(csv_text, self.campaign)
        self.assertEqual((summary["created"], summary["existing"], summary["invalid_rows"]), (2, 1, [5]))
        self.assertEqual(Donation.objects.get(chuffed_donation_id="111").amount, 1295)  # by webhook
        self.assertEqual(Donation.objects.get(chuffed_donation_id="112").amount, 1295)  # by CSV
        self.assertEqual(Donation.objects.get(chuffed_donation_id="113").amount, 102550)
        self.assertEqual(chuffed.whole_units_to_minor("0.1"), 10)  # exact, never through floats
        self.assertEqual(chuffed.whole_units_to_minor("19.99"), 1999)
        self.assertIsNone(chuffed.whole_units_to_minor("abc"))


class MoneyTests(FundTestBase):
    def test_largest_remainder_split_adds_up_exactly(self):
        self.assertEqual(services.split_largest_remainder(100, {"a": 1, "b": 1, "c": 1}), {"a": 34, "b": 33, "c": 33})
        weights = {1: 2550, 2: 13024, 3: 5400, 4: 1}
        parts = services.split_largest_remainder(1_000_003, weights)
        self.assertEqual(sum(parts.values()), 1_000_003)
        whole = sum(weights.values())
        floors = {k: 1_000_003 * w // whole for k, w in weights.items()}
        for k in weights:  # each part is its exact share rounded down, or one more
            self.assertIn(parts[k] - floors[k], (0, 1))
        extra = {k for k in weights if parts[k] > floors[k]}
        rest = {k for k in weights if k not in extra}
        fraction = {k: 1_000_003 * w % whole for k, w in weights.items()}
        self.assertTrue(all(fraction[a] >= fraction[b] for a in extra for b in rest))  # the largest remainders
        with self.assertRaises(services.FundError):
            services.split_largest_remainder(100, {"a": 0})

    def test_transfer_fees_and_pool_balances(self):
        services.fund_settings()
        settings_row = services.fund_settings()
        settings_row.fee_percent = 5
        settings_row.save()
        a = self.donation(converted=3000, category="CONSTRUCTION", email="a@example.com")
        b = self.donation(converted=1000, category="", email="b@example.com")
        c = self.donation(converted=1000, category="CLEANING", email="c@example.com")
        self.assertEqual(services.balance("CONSTRUCTION"), 0)  # in transit: nothing in the pools yet
        batch = services.record_transfer(TODAY, 50_001, "BANK-1", [a, b, c])
        a.refresh_from_db(); b.refresh_from_db(); c.refresh_from_db()
        self.assertEqual((a.ils_received, b.ils_received, c.ils_received), (30_001, 10_000, 10_000))
        self.assertEqual(sum(d.ils_received for d in (a, b, c)), batch.ils_received)
        self.assertEqual(services.balance("CONSTRUCTION"), 30_001 - 1_500)  # 5% fee, floor
        self.assertEqual(services.balance("CLEANING"), 10_000 - 500)
        self.assertEqual(services.balance(FEE_ACCOUNT), 1_500 + 500)
        self.assertEqual(services.unassigned_total(), 10_000)
        kinds = sorted(PoolEntry.objects.filter(donation=a).values_list("account", "kind", "amount"))
        self.assertEqual(kinds, [("CONSTRUCTION", EntryKind.CREDIT, 28_501), (FEE_ACCOUNT, EntryKind.FEE, 1_500)])
        services.set_category(b, "CONSTRUCTION", CategorySource.ADMIN)
        self.assertEqual(services.unassigned_total(), 0)
        self.assertEqual(services.balance("CONSTRUCTION"), 28_501 + 9_500)
        with self.assertRaises(services.FundError):
            services.set_category(b, "CLEANING", CategorySource.ADMIN)  # already in its pool
        with self.assertRaises(services.FundError):
            services.append_entry("CLEANING", EntryKind.RESERVE, -9_501)  # never below zero
        services.append_entry("CLEANING", EntryKind.RESERVE, -9_500)
        self.assertEqual(services.balance("CLEANING"), 0)
        with self.assertRaises(services.FundError):
            services.record_transfer(TODAY, 100, "BANK-2", [a])  # already transferred
        self.assertTrue(AuditEvent.objects.filter(action="fund_transfer_recorded").exists())
        self.assertTrue(AuditEvent.objects.filter(action="fund_pool_credited").exists())

    def test_entries_are_append_only(self):
        a = self.donation(category="FOOD")
        services.record_transfer(TODAY, 100, "B", [a])
        entry = PoolEntry.objects.first()
        with self.assertRaises(Exception):
            entry.save()
        with self.assertRaises(Exception):
            entry.delete()


class FallbackTests(FundTestBase):
    def test_unassigned_after_the_fallback_hours_goes_to_the_neediest_category(self):
        for category, budget in (("CONSTRUCTION", 500_000), ("CLEANING", 200_000)):
            Programme.objects.create(institution=self.fund, name=category, start_date=TODAY + DAY,
                                     end_date=TODAY + 30 * DAY, reference_daily_wage=4000, support_per_day=2000,
                                     support_cap_per_day=2000, support_budget=budget, category=category,
                                     funding_path=FundingPath.FUND, share_payment_method="x")
        services.record_transfer(TODAY - 10 * DAY, 400_000, "OLD", [self.donation(category="CONSTRUCTION", n=9)])
        late = self.donation(email="late@example.com")
        services.record_transfer(TODAY - 31 * DAY, 10_000, "B", [late])
        recent = self.donation(email="recent@example.com")
        services.record_transfer(TODAY - 5 * DAY, 10_000, "C", [recent])
        thirteen, eleven = timezone.now() - datetime.timedelta(hours=13), timezone.now() - datetime.timedelta(hours=11)
        Donation.objects.filter(pk=late.pk).update(donated_at=thirteen, created_at=thirteen)
        Donation.objects.filter(pk=recent.pk).update(donated_at=eleven, created_at=eleven)
        self.assertEqual(services.apply_fallbacks(), 1)
        late.refresh_from_db(); recent.refresh_from_db()
        # Construction lacks 500,000 − 400,000 = 100,000; cleaning lacks 200,000: cleaning is the neediest.
        self.assertEqual((late.category, late.category_source), ("CLEANING", CategorySource.FALLBACK))
        self.assertEqual(recent.category, "")
        self.assertEqual(services.balance("CLEANING"), 10_000)
        self.assertTrue(OutboxEmail.objects.filter(donation=late, kind="category_fallback").exists())

    def test_no_waiting_fund_programme_keeps_it_unassigned(self):
        late = self.donation()
        services.record_transfer(TODAY - 60 * DAY, 10_000, "B", [late])
        Donation.objects.filter(pk=late.pk).update(donated_at=timezone.now() - 60 * DAY,
                                                   created_at=timezone.now() - 60 * DAY)
        self.assertEqual(services.apply_fallbacks(), 0)
        late.refresh_from_db()
        self.assertEqual(late.category, "")


class ReferenceCodeTests(FundTestBase):
    def test_code_format_hash_only_and_renewal(self):
        code = services.new_reference_code()
        self.assertRegex(code, r"^WTHB-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$")
        d = self.donation()
        email = OutboxEmail.objects.get(donation=d)
        first = re.search(r"WTHB-\w{4}-\w{4}", email.body).group(0)
        self.assertEqual(d.reference_hash, services.reference_hash(first))
        self.assertNotIn(first, json.dumps(list(Donation.objects.values()), default=str))
        self.assertEqual(services.find_by_reference(first.lower()), d)
        second = services.issue_reference(d, kind="reference_renewed")
        self.assertIsNone(services.find_by_reference(first))  # a new code voids the old one
        self.assertEqual(services.find_by_reference(second), d)
        self.assertIn("Thank you", email.body)
        self.assertIn("شكرًا", email.body)
        self.assertNotIn("Tech for Palestine", email.body)


class AdminApiTests(FundTestBase):
    def test_demo_endpoint_refused_outside_demo_mode(self):
        r = self.client.post("/api/v1/admin/fund/demo/simulate-donation/",
                             {"email": "s@example.com", "amount": 2500, "currency": "USD"}, format="json", **self.auth())
        self.assertEqual(r.status_code, 403)
        self.assertFalse(Donation.objects.exists())

    @override_settings(DEMO_MODE=True)
    def test_demo_donation_goes_through_the_webhook_handler(self):
        r = self.client.post("/api/v1/admin/fund/demo/simulate-donation/",
                             {"email": "S@example.com", "first_name": "Sam", "amount": 2500, "currency": "GBP",
                              "category": "CONSTRUCTION"}, format="json", **self.auth())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["source"], r.data["state"], r.data["category"], r.data["converted"]["amount"]),
                         ("DEMO", "IN_TRANSIT", "CONSTRUCTION", 3175))
        self.assertTrue(OutboxEmail.objects.filter(to_email="s@example.com").exists())

    def test_transfer_pools_and_permissions(self):
        self.donation(converted=2000, category="CONSTRUCTION", email="x@example.com")
        self.donation(converted=2000, email="y@example.com")
        url = "/api/v1/admin/fund/"
        self.assertEqual(len(self.client.get(url + "donations/?state=in_transit", **self.auth()).data), 2)
        r = self.client.post(url + "transfers/", {"received_on": TODAY.isoformat(), "ils_received": 14_000,
                                                  "bank_reference": "BOP-1", "all_in_transit": True},
                             format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["donations_count"]), (201, 2))
        pools = self.client.get(url + "pools/", **self.auth()).data
        self.assertEqual([(c["category"], c["balance"]["amount"]) for c in pools["categories"]], [("CONSTRUCTION", 7000)])
        self.assertEqual((pools["unassigned"]["amount"], pools["in_transit"]["count"]), (7000, 0))
        unassigned = self.client.get(url + "donations/?state=unassigned", **self.auth()).data
        r = self.client.post(url + f"donations/{unassigned[0]['id']}/category/", {"category": "CONSTRUCTION"},
                             format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["state"], r.data["category_source"]), (200, "RECEIVED", "ADMIN"))
        self.assertEqual(self.client.get(url + "pools/", **self.auth()).data["categories"][0]["balance"]["amount"], 14000)
        worker = User.objects.create_user("+970599900002", "x-pass-2026", role=Role.WORKER)
        token = {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(worker).access_token}"}
        for path in ("campaigns/", "donations/", "transfers/", "pools/", "outbox/", "settings/"):
            self.assertEqual(self.client.get(url + path, **token).status_code, 403, path)
            self.assertEqual(self.client.get(url + path).status_code, 401, path)
