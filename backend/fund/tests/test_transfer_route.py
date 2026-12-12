"""The crypto route of a transfer (Chuffed → crypto → a broker in Gaza → the fund's wallet): optional fields on the
transfer batch, checked; the broker fee split over the donations like ils_received; the audit event; and the donor
portal, which shows a donation's share of the fee but never the crypto transaction id or the receipt reference."""
import re

from audit.models import AuditEvent
from fund import services
from fund.models import Donation, OutboxEmail, TransferBatch
from fund.tests.test_fund import TODAY, FundTestBase
from fund.web import Fmt

URL = "/api/v1/admin/fund/transfers/"
ROUTE = {"crypto_transaction_id": "0xCRYPTO-TX-SECRET", "crypto_asset": "usdt", "crypto_amount": "1250.500000",
         "broker_rate_agorot": 365, "broker_fee_agorot": 451, "broker_receipt_reference": "RECEIPT-SECRET-77"}


class TransferRouteTests(FundTestBase):
    def setUp(self):
        super().setUp()
        self.a = self.donation(amount=2000, converted=2000, category="CONSTRUCTION", email="a@example.com", n=1)
        self.b = self.donation(amount=1000, converted=1000, email="b@example.com", n=2)

    def post(self, **extra):
        body = {"received_on": TODAY.isoformat(), "ils_received": 10_001, "bank_reference": "BOP-9",
                "donation_ids": [self.a.pk, self.b.pk], **extra}
        return self.client.post(URL, body, format="json", **self.auth())

    def test_the_route_is_stored_returned_and_audited(self):
        r = self.post(**ROUTE)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["crypto_transaction_id"], r.data["crypto_asset"], r.data["crypto_amount"]),
                         ("0xCRYPTO-TX-SECRET", "USDT", "1250.500000"))
        self.assertEqual((r.data["broker_rate"]["amount"], r.data["broker_fee"]["amount"]), (365, 451))
        self.assertEqual((r.data["broker_receipt_reference"], r.data["currency"]), ("RECEIPT-SECRET-77", "USD"))
        listed = self.client.get(URL, **self.auth()).data[0]
        self.assertEqual({k: listed[k] for k in r.data}, dict(r.data))
        batch = TransferBatch.objects.get()
        self.assertEqual((batch.broker_rate_agorot, batch.broker_fee_agorot, batch.ils_received), (365, 451, 10_001))
        event = AuditEvent.objects.get(action="fund_transfer_recorded")
        self.assertEqual({k: event.details[k] for k in services.ROUTE_FIELDS},
                         {**ROUTE, "crypto_asset": "USDT"})
        self.assertEqual(event.details["ils_received"], 10_001)

    def test_the_fee_is_split_the_same_way_as_ils_received(self):
        self.post(**ROUTE)
        a, b = Donation.objects.get(pk=self.a.pk), Donation.objects.get(pk=self.b.pk)
        self.assertEqual((a.ils_received, b.ils_received), (6_667, 3_334))  # 10,001 by 2:1, largest remainder
        self.assertEqual((a.broker_fee_share, b.broker_fee_share), (301, 150))  # 451 by 2:1, same rule
        self.assertEqual(a.broker_fee_share + b.broker_fee_share, 451)

    def test_every_field_is_optional_as_before(self):
        r = self.post()
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["crypto_transaction_id"], r.data["crypto_asset"], r.data["crypto_amount"],
                          r.data["broker_rate"], r.data["broker_fee"], r.data["broker_receipt_reference"]),
                         ("", "", "", None, None, ""))
        self.assertEqual(list(Donation.objects.values_list("broker_fee_share", flat=True)), [None, None])
        self.assertEqual(r.data["donations_count"], 2)

    def test_a_zero_fee_is_recorded_as_zero(self):
        self.assertEqual(self.post(broker_fee_agorot=0).status_code, 201)
        self.assertEqual(sorted(Donation.objects.values_list("broker_fee_share", flat=True)), [0, 0])

    def test_bad_values_are_refused_and_nothing_is_recorded(self):
        cases = [
            ("crypto_amount", 1250.5, "bad_crypto_amount"),  # a float: never
            ("crypto_amount", "1e3", "bad_crypto_amount"),
            ("crypto_amount", "-5", "bad_crypto_amount"),
            ("crypto_amount", "0", "bad_crypto_amount"),
            ("crypto_amount", "١٢٥٠", "bad_crypto_amount"),
            ("crypto_asset", "دولار", "bad_crypto_asset"),
            ("crypto_asset", "TOO-LONG-ASSET", "bad_crypto_asset"),
            ("crypto_transaction_id", "x" * 129, "bad_crypto_transaction_id"),
            ("broker_rate_agorot", 0, "bad_broker_rate"),
            ("broker_rate_agorot", "365", "bad_broker_rate"),
            ("broker_fee_agorot", -1, "bad_broker_fee"),
            ("broker_fee_agorot", 4.5, "bad_broker_fee"),
            ("broker_receipt_reference", "r" * 101, "bad_broker_receipt_reference"),
        ]
        for field, value, code in cases:
            with self.subTest(field=field, value=value):
                r = self.post(**{field: value})
                self.assertEqual((r.status_code, r.data["error"]), (400, code))
        self.assertFalse(TransferBatch.objects.exists())
        self.assertFalse(Donation.objects.filter(transfer__isnull=False).exists())

    def test_an_integer_crypto_amount_is_kept_as_text(self):
        self.assertEqual(self.post(crypto_amount=1250).data["crypto_amount"], "1250")


class PortalFeeTests(FundTestBase):
    def setUp(self):
        super().setUp()
        self.a = self.donation(amount=2000, converted=2000, category="CONSTRUCTION", email="a@example.com", n=1)
        self.b = self.donation(amount=1000, converted=1000, email="b@example.com", n=2)

    def sign_in(self, donation):
        body = OutboxEmail.objects.filter(donation=donation).latest("pk").body
        code = re.search(r"WTHB-\w{4}-\w{4}", body).group(0)
        self.client.post("/donor/login/", {"email": donation.donor.email, "code": code})

    def page(self, lang):
        return self.client.get(f"/donor/?lang={lang}").content.decode().replace("&#x27;", "'")

    def test_the_share_of_the_fee_is_shown_next_to_the_gaza_step(self):
        services.record_transfer(TODAY, 10_001, "BOP-9", [self.a, self.b], self.admin, route=ROUTE)
        self.sign_in(self.a)
        en, ar = self.page("en"), self.page("ar")
        self.assertIn(f"{Fmt('en').money(6_667)} (after the exchange office's fee in Gaza, {Fmt('en').money(301)})",
                      en)
        self.assertIn(f"{Fmt('ar').money(6_667)} (بعد رسوم الصرّاف في غزة، {Fmt('ar').money(301)})", ar)
        for html in (en, ar):
            for secret in ("0xCRYPTO-TX-SECRET", "RECEIPT-SECRET-77", "BOP-9", "1250.5"):
                self.assertNotIn(secret, html)

    def test_no_fee_text_without_a_fee(self):
        services.record_transfer(TODAY, 10_001, "BOP-9", [self.a, self.b], self.admin)
        self.sign_in(self.a)
        self.assertNotIn("exchange office", self.page("en"))
        self.assertNotIn("الصرّاف", self.page("ar"))

    def test_a_direct_donation_never_shows_a_broker_fee(self):
        direct = services.record_direct(ils_received=5_000, received_on=TODAY, email="a@example.com",
                                        wallet_reference="JP-1", actor=self.admin)
        Donation.objects.filter(pk=direct.pk).update(broker_fee_share=99)  # never set for direct, and never shown
        self.sign_in(self.a)
        self.assertNotIn("exchange office", self.page("en"))
