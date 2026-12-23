"""«وَثْب يدفع عنكم», phase d: the institution's «رصيد البرنامج» (MANAGER and FINANCE only, this path only): transfers,
Wathb's payments (references' last 4 only, no wallets, no workers), what was spent and what is left, the fee line,
money held for the next programme, and its CSV; the weekly statements no longer take payments for this programme."""
from django.test import TestCase
from django.urls import reverse

from fund import daily
from programmes import wathb
from programmes.models import MemberRole
from programmes.tests.helpers import make_day, make_member, make_programme
from programmes.tests.test_wathb_daily import DAY, TODAY, WathbBase

PASSWORD = "Strong-Pass-2026!"


class BalancePageTests(WathbBase, TestCase):
    def setUp(self):
        self.fixture()
        self.members = {role: make_member(self.programme, role, email=f"{role.lower()}-bal@example.org",
                                          password=PASSWORD)
                        for role in (MemberRole.MANAGER, MemberRole.FINANCE, MemberRole.ME)}
        wathb.record_incoming(self.programme, self.budget, TODAY - DAY, "BANK-778899", self.admin)
        self.funded_from(self.start)
        self.worker_user = self.worker()
        make_day(self.programme, self.businesses[0], self.worker_user, self.start + DAY, "VERIFIED_PAID", "WORKER_ACK")
        daily.record_payment(self.programme, self.businesses[0], self.start + DAY, "JP-PAY-445566", self.admin)

    def sign_in(self, role):
        self.client.logout()
        r = self.client.post(reverse("programmes:login"), {"email": self.members[role].user.email,
                                                           "password": PASSWORD})
        self.assertEqual(r.status_code, 302)

    def test_manager_and_finance_only(self):
        for role, status in ((MemberRole.MANAGER, 200), (MemberRole.FINANCE, 200), (MemberRole.ME, 403)):
            self.sign_in(role)
            self.assertEqual(self.client.get(reverse("programmes:balance")).status_code, status, role)
        self.sign_in(MemberRole.FINANCE)
        page = self.client.get(reverse("programmes:statements")).content.decode()
        self.assertIn(reverse("programmes:balance"), page)  # in the sidebar

    def test_the_page_without_wallets_or_workers_or_full_references(self):
        self.sign_in(MemberRole.MANAGER)
        page = self.client.get(reverse("programmes:balance")).content.decode()
        for text in ("رصيد البرنامج", "••••8899", "••••5566", "منشأة 1", "لا تُخصم أي رسوم لوَثْب من هذا الرصيد.",
                     "لم تؤكد بعد"):
            self.assertIn(text, page)
        self.assertNotIn("فاتورة", page)  # the trial programme is free: no invoice
        for secret in ("BANK-778899", "JP-PAY-445566", self.businesses[0].support_wallet, "عامل 1",
                       self.worker_user.phone):
            self.assertNotIn(secret, page)

    def test_kept_for_the_next_programme(self):
        self.programme.end_date = TODAY - 2 * DAY
        self.programme.save(update_fields=["end_date"])
        wathb.keep_for_next(self.programme, "طلب كتابي", self.admin)
        self.sign_in(MemberRole.FINANCE)
        self.assertIn("محجوز لبرنامجكم القادم بطلبكم", self.client.get(reverse("programmes:balance")).content.decode())

    def test_the_csv(self):
        self.sign_in(MemberRole.FINANCE)
        r = self.client.get(reverse("programmes:balance-csv"))
        text = r.content.decode("utf-8")
        self.assertEqual(r.status_code, 200)
        self.assertIn("kind,date,business,workers,amount_ils,reference,status,programme", text)
        self.assertIn("incoming", text)
        self.assertIn("payment", text)
        self.assertIn("••••5566", text)
        for secret in ("BANK-778899", "JP-PAY-445566", self.businesses[0].support_wallet, "عامل 1"):
            self.assertNotIn(secret, text)

    def test_the_statements_take_no_payment_for_this_programme(self):
        self.sign_in(MemberRole.FINANCE)
        page = self.client.get(reverse("programmes:statements"), {"week": self.start.isoformat()}).content.decode()
        self.assertIn("يدفع وَثْب حصة المؤسسة لكل منشأة يوميًا", page)
        self.assertNotIn('name="reference"', page)
        r = self.client.post(reverse("programmes:statements"), {"week": self.start.isoformat(),
                                                                 "business": self.businesses[0].pk,
                                                                 "reference": "X-1"})
        self.assertIn("يدفع وَثْب حصص هذا البرنامج يوميًا من رصيده.", r.content.decode())


class OtherPathTests(TestCase):
    def test_no_balance_for_an_institution_paying_itself(self):
        programme = make_programme()
        member = make_member(programme, MemberRole.MANAGER, password=PASSWORD)
        self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})
        page = self.client.get(reverse("programmes:statements")).content.decode()
        self.assertNotIn(reverse("programmes:balance"), page)
        self.assertIn("هذا البرنامج تدفع المؤسسة حصصه بنفسها.",
                      self.client.get(reverse("programmes:balance")).content.decode())
        self.assertEqual(self.client.get(reverse("programmes:balance-csv")).status_code, 404)
