"""«تحويل الأجر» by hand at Jawwal Pay: Jawwal Pay's own transfer code (*268*1*<number>*<shekels>#) as a button that
opens the dialer and as a copyable line, behind JAWWAL_PAY_USSD_SHORTCUT_ENABLED. Never the form with a PIN in it."""
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from accounts.models import WalletProvider
from wages.models import WageObligationStatus
from wages.payments.collect import DEMO_NO_DIAL, local_number, tel_uri, ussd_transfer_code
from wages.tests.test_payments import AUTOMATIC, PaymentTestBase

ON = override_settings(JAWWAL_PAY_USSD_SHORTCUT_ENABLED=True)


class TransferCodeTests(SimpleTestCase):

    def test_the_code_for_a_whole_number_of_shekels(self):
        self.assertEqual(ussd_transfer_code("+970599030002", 8500), "*268*1*0599030002*85#")
        self.assertEqual(ussd_transfer_code("+970569030002", 100), "*268*1*0569030002*1#")  # an Ooredoo number
        self.assertEqual(ussd_transfer_code("+972599030002", 12000), "*268*1*0599030002*120#")

    def test_no_code_for_a_fraction_of_a_shekel_or_a_bad_number(self):
        for recipient, amount in (("+970599030002", 8550), ("+970599030002", 1), ("+970599030002", 0),
                                  ("+970599030002", None), ("+970529030002", 8500), ("", 8500), (None, 8500)):
            self.assertIsNone(ussd_transfer_code(recipient, amount), (recipient, amount))

    def test_local_number(self):
        self.assertEqual(local_number("+970599030002"), "0599030002")
        self.assertEqual(local_number("0569030002"), "0569030002")
        self.assertIsNone(local_number("+15551234567"))

    def test_the_hash_is_escaped_in_the_link(self):
        self.assertEqual(tel_uri("*268*1*0599030002*85#"), "tel:*268*1*0599030002*85%23")


class WageCardShortcutTests(PaymentTestBase):
    """The fixture: a worker on +970599030002 (Jawwal Pay, the default), a wage of 85 ₪ due."""

    def card(self):
        r = self.info()
        self.assertEqual(r.status_code, 200)
        return r.data["collect"]

    def test_off_by_default(self):
        self.assertIsNone(self.card())

    @ON
    def test_the_button_and_the_copyable_code(self):
        card = self.card()
        self.assertEqual(card["button"]["url"], "tel:*268*1*0599030002*85%23")
        lines = {l["label"]: l for l in card["lines"]}
        self.assertEqual(lines["رمز التحويل"]["value"], "\u2066*268*1*0599030002*85#\u2069")  # shown left to right
        self.assertEqual(lines["رمز التحويل"]["copy"], "*268*1*0599030002*85#")  # the full code, # and all
        self.assertEqual(lines["رقم محفظة العامل"]["copy"], "0599030002")
        self.assertEqual(lines["المبلغ"]["copy"], "85")
        self.assertIn("رقمك السري على شاشة Jawwal Pay نفسها", card["note"])
        # Never the form that carries the wallet PIN, and nothing on the card asks for one.
        self.assertNotIn("*110*", str(card))

    @ON
    def test_a_fraction_of_a_shekel_leaves_the_card_as_before(self):
        self.obligation.amount = 8550
        self.obligation.save(update_fields=["amount"])
        self.assertIsNone(self.card())

    @ON
    def test_the_wallet_frozen_at_acceptance(self):
        self.assignment.payee_wallet, self.assignment.payee_wallet_provider = "+970569030007", WalletProvider.JAWWAL_PAY
        self.assignment.save(update_fields=["payee_wallet", "payee_wallet_provider"])
        self.assertEqual(self.card()["button"]["url"], "tel:*268*1*0569030007*85%23")
        self.assignment.payee_wallet_provider = WalletProvider.PALPAY  # not at Jawwal Pay: no Jawwal Pay code
        self.assignment.save(update_fields=["payee_wallet_provider"])
        self.assertIsNone(self.card())

    @ON
    def test_not_once_paid(self):
        self.obligation.status = WageObligationStatus.AWAITING_ACK
        self.obligation.save(update_fields=["status"])
        self.assertIsNone(self.card())

    @ON
    @AUTOMATIC
    def test_not_when_the_server_transfers_automatically(self):
        self.assertIsNone(self.card())

    @ON
    @override_settings(DEMO_MODE=True)
    def test_the_demo_shows_the_code_but_never_dials(self):
        """Seeded numbers nobody owns: no tel: url to hand to the system, and the code is not offered for copying."""
        card = self.card()
        self.assertIsNone(card["button"])
        self.assertNotIn("tel:", str(card))
        code = card["lines"][0]
        self.assertEqual((code["label"], code["value"], code["copy"]), ("رمز التحويل", "\u2066*268*1*0599030002*85#\u2069", None))
        self.assertEqual(card["note"], DEMO_NO_DIAL)
