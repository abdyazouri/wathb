"""The FINANCE payments file of a weekly statement (/org/statements/payments.csv) and the business's consent to share
its support wallet with the programme's institution (recorded and withdrawn by the admin, audited). The wallet appears
only with consent; never a worker's name, phone, wallet or count; FINANCE only; not for a fund programme."""
import csv
import datetime
import io

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Role, User
from audit.models import AuditEvent
from programmes import ledger as L
from programmes import services
from programmes.models import FundingPath, MemberRole, ProgrammeBusiness
from programmes.tests.helpers import make_business, make_day, make_member, make_programme, make_worker, \
    saturday_on_or_before

PASSWORD = "Strong-Pass-2026!"


class PayoutBase(TestCase):
    def setUp(self):
        self.programme = make_programme(funding_path=FundingPath.INSTITUTION_DIRECT)
        self.week = saturday_on_or_before(self.programme.start_date)
        if self.week < self.programme.start_date:
            self.week += datetime.timedelta(days=7)
        self.businesses = []
        for i, (wallet, consent) in enumerate([("0599000111", True), ("0599000222", False), ("", True)]):
            _, b = make_business(f"+97059977{i:04d}", name=f"منشأة {i}")
            b.support_wallet, b.support_wallet_provider = wallet, "PALPAY" if wallet else ""
            b.save(update_fields=["support_wallet", "support_wallet_provider"])
            m = services.add_business(self.programme, b, self.programme.start_date)
            if consent:
                ProgrammeBusiness.objects.filter(pk=m.pk).update(payout_wallet_consent_note="x",
                                                                 payout_wallet_consent_at=self.programme.start_date)
            worker = make_worker(f"+97059988{i:04d}", name=f"عامل سري {i}")
            make_day(self.programme, b, worker, self.week + datetime.timedelta(days=1),
                     "VERIFIED_PAID", "WORKER_ACK")
            self.businesses.append(b)
        self.finance = make_member(self.programme, MemberRole.FINANCE, password=PASSWORD)
        self.manager = make_member(self.programme, MemberRole.MANAGER, password=PASSWORD)

    def sign_in(self, member):
        self.client.logout()
        r = self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})
        self.assertEqual(r.status_code, 302)

    def download(self):
        return self.client.get(reverse("programmes:statement-payments-csv"), {"week": self.week.isoformat()})


class FinanceFileTests(PayoutBase):
    def rows(self, response):
        text = response.content.decode("utf-8").lstrip("﻿")
        header, *lines = list(csv.reader(io.StringIO(text)))
        return [dict(zip(header, line)) for line in lines], header

    def test_the_wallet_only_with_consent(self):
        self.sign_in(self.finance)
        r = self.download()
        self.assertEqual(r.status_code, 200)
        rows, header = self.rows(r)
        self.assertEqual(header, ["statement_reference", "programme", "week_start", "week_end", "business_id",
                                  "business", "amount_ils", "wallet", "wallet_provider", "status"])
        by_business = {row["business"]: row for row in rows}
        self.assertEqual((by_business["منشأة 0"]["wallet"], by_business["منشأة 0"]["wallet_provider"],
                          by_business["منشأة 0"]["status"]), ('="0599000111"', "PALPAY", "ready"))  # Excel keeps the 0
        self.assertEqual((by_business["منشأة 1"]["wallet"], by_business["منشأة 1"]["status"]), ("", "no_consent"))
        self.assertEqual((by_business["منشأة 2"]["wallet"], by_business["منشأة 2"]["status"]), ("", "no_wallet"))
        self.assertEqual(by_business["منشأة 0"]["amount_ils"], "25.00")
        self.assertEqual(by_business["منشأة 0"]["statement_reference"],
                         f"WTHB-P{self.programme.pk}-{self.week.isoformat()}-B{self.businesses[0].pk}")
        content = r.content.decode("utf-8")
        self.assertNotIn("0599000222", content)  # no consent: never shown
        for i in range(3):
            self.assertNotIn(f"عامل سري {i}", content)
            self.assertNotIn(f"059988{i:04d}", content)
        self.assertTrue(AuditEvent.objects.filter(action="org_download").exists())

    def test_a_paid_line_leaves_the_file(self):
        L.record_payment(self.programme, self.week, self.businesses[0].pk, "BANK-1", self.finance.user)
        self.sign_in(self.finance)
        rows, _ = self.rows(self.download())
        self.assertEqual(sorted(r["business"] for r in rows), ["منشأة 1", "منشأة 2"])

    def test_finance_only_and_the_link(self):
        self.sign_in(self.manager)
        self.assertEqual(self.download().status_code, 403)
        self.assertNotIn("payments.csv", self.client.get(reverse("programmes:statements"),
                                                         {"week": self.week.isoformat()}).content.decode())
        self.sign_in(self.finance)
        page = self.client.get(reverse("programmes:statements"), {"week": self.week.isoformat()}).content.decode()
        self.assertIn("payments.csv", page)
        self.assertNotIn("0599000111", page)  # the wallet is in the file only

    def test_not_for_a_fund_programme(self):
        self.programme.funding_path = FundingPath.FUND
        self.programme.save(update_fields=["funding_path"])
        self.sign_in(self.finance)
        self.assertEqual(self.download().status_code, 403)


class ConsentTests(PayoutBase):
    def setUp(self):
        super().setUp()
        self.admin = User.objects.create_user("+970599955601", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.membership = ProgrammeBusiness.objects.get(business=self.businesses[1])
        self.url = f"/api/v1/admin/programmes/{self.programme.pk}/businesses/{self.membership.pk}/payout-consent/"

    def test_recorded_with_a_note_then_withdrawn_both_audited(self):
        self.assertEqual(self.api.post(self.url, {}, format="json").status_code, 400)
        r = self.api.post(self.url, {"note": "وافق بالتلفون يوم ١٢ ديسمبر"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["payout_wallet_consent"]["note"], "وافق بالتلفون يوم ١٢ ديسمبر")
        m = ProgrammeBusiness.objects.get(pk=self.membership.pk)
        self.assertEqual(m.payout_wallet_consent_by, self.admin)
        detail = self.api.get(f"/api/v1/admin/programmes/{self.programme.pk}/").data
        listed = {b["id"]: b for b in detail["businesses"]}[self.membership.pk]
        self.assertIsNotNone(listed["payout_wallet_consent"])
        r = self.api.post(self.url + "withdraw/", {"note": "طلب المالك"}, format="json")
        self.assertEqual((r.status_code, r.data["payout_wallet_consent"]), (200, None))
        self.assertEqual(self.api.post(self.url + "withdraw/", {}, format="json").status_code, 409)
        actions = list(AuditEvent.objects.filter(model_name="ProgrammeBusiness", action__startswith="payout_wallet")
                       .values_list("action", flat=True))
        self.assertEqual(sorted(actions), ["payout_wallet_consent_recorded", "payout_wallet_consent_withdrawn"])
        for event in AuditEvent.objects.filter(action__startswith="payout_wallet"):
            self.assertNotIn("0599000222", str(event.details))

    def test_consent_then_the_wallet_reaches_the_file(self):
        self.api.post(self.url, {"note": "وافق كتابيًا"}, format="json")
        self.sign_in(self.finance)
        self.assertIn("0599000222", self.download().content.decode())

    def test_admins_only_and_not_for_a_fund_programme(self):
        worker = make_worker("+970599955602")
        api = APIClient()
        api.force_authenticate(worker)
        self.assertEqual(api.post(self.url, {"note": "x"}, format="json").status_code, 403)
        self.programme.funding_path = FundingPath.FUND
        self.programme.save(update_fields=["funding_path"])
        self.assertEqual(self.api.post(self.url, {"note": "x"}, format="json").status_code, 400)
