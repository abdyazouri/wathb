"""«وَثْب يدفع عنكم» for institution members who chose English: «رصيد البرنامج» names the entries in the member's
language; the balance emails (in, return, carry, correction, with the fee line) come in each member's language; and
they come from «وَثْب» / "Wathb" at DEFAULT_FROM_EMAIL's address, never under the fund's name."""
from email.header import decode_header, make_header
from email.utils import parseaddr

from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from fund.models import OutboxEmail
from fund.tests.test_mailer import ON
from programmes import wathb
from programmes.models import MemberRole, Payer
from programmes.tests.helpers import make_member, make_programme
from programmes.tests.test_wathb_daily import DAY, TODAY, WathbBase

PASSWORD = "Strong-Pass-2026!"


class LanguageBase(WathbBase):
    def setUp(self):
        self.fixture()
        self.english = make_member(self.programme, MemberRole.MANAGER, email="manager-en@example.org",
                                   password=PASSWORD)
        self.english.language = "en"
        self.english.save(update_fields=["language"])
        self.arabic = make_member(self.programme, MemberRole.FINANCE, email="finance-ar@example.org",
                                  password=PASSWORD)

    def emails(self, to):
        return OutboxEmail.objects.filter(kind="programme_money", to_email=to).order_by("pk")


class EmailLanguageTests(LanguageBase, TestCase):
    def test_each_member_in_their_language_with_the_fee_line(self):
        entry = wathb.record_incoming(self.programme, 12_000, TODAY - DAY, "BANK-778899", self.admin)
        wathb.record_return(self.programme, 2_000, TODAY, "RET-4455", self.admin)
        wathb.void(entry.__class__.objects.get(reference="RET-4455"), "خطأ", self.admin)
        nxt = make_programme(institution=self.programme.institution, name="Next", payer=Payer.WATHB,
                             start=TODAY + 10 * DAY, support_budget=self.budget)
        wathb.carry(self.programme, nxt, 1_000, self.admin)
        en, ar = list(self.emails("manager-en@example.org")), list(self.emails("finance-ar@example.org"))
        self.assertEqual([e.subject.split(" ")[0] for e in en], ["Your", "Returned", "Correction", "Moved"])
        self.assertTrue(all(e.language == "en" and e.from_name == "Wathb" for e in en))
        self.assertTrue(all(e.language == "ar" and e.from_name == "وَثْب" for e in ar))
        self.assertIn("Wathb recorded your transfer", en[0].body)
        self.assertIn("••••8899", en[0].body)
        self.assertNotIn("BANK-778899", en[0].body)
        for e in en:
            self.assertTrue(e.body.endswith("Wathb's fee is invoiced separately and never taken from this balance."))
            text = e.body.replace(self.programme.name, "")  # names are as their owners wrote them
            self.assertNotRegex(text, "[؀-ۿ]{3,}")  # no Arabic words in an English email
        for e in ar:
            self.assertTrue(e.body.endswith("رسوم وَثْب بفاتورة منفصلة، ولا تُخصم من هذا الرصيد."))
        self.assertTrue(ar[2].subject.startswith("تصحيح"))


@override_settings(**ON)
class SenderTests(LanguageBase, TestCase):
    def test_from_wathb_at_the_same_address_never_the_fund(self):
        with self.captureOnCommitCallbacks(execute=True):
            wathb.record_incoming(self.programme, 12_000, TODAY - DAY, "BANK-1", self.admin)
        sent = {m.to[0]: m for m in mail.outbox}
        for to, name, direction in (("manager-en@example.org", "Wathb", 'dir="ltr"'),
                                    ("finance-ar@example.org", "وَثْب", 'dir="rtl"')):
            display, address = parseaddr(sent[to].from_email)
            self.assertEqual(address, "fund@example.org")
            self.assertEqual(str(make_header(decode_header(display))), name)
            self.assertNotIn("Fund", str(make_header(decode_header(display))))
            self.assertIn(direction, sent[to].alternatives[0][0])

    def test_the_donors_emails_keep_the_fund_sender(self):
        from fund import mailer
        self.assertEqual(mailer.sender(), "Wathb Fund <fund@example.org>")


class PageLanguageTests(LanguageBase, TestCase):
    def test_the_entry_types_in_the_members_language(self):
        wathb.record_incoming(self.programme, 12_000, TODAY - DAY, "BANK-1", self.admin)
        for member, shown, hidden in ((self.english, "Your transfer", "تحويل منكم"),
                                      (self.arabic, "تحويل منكم", "Your transfer")):
            self.client.logout()
            self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})
            page = self.client.get(reverse("programmes:balance")).content.decode()
            self.assertIn(shown, page)
            self.assertNotIn(hidden, page)
            self.assertNotIn("تحويل من المؤسسة", page)  # the model's own label is not shown
