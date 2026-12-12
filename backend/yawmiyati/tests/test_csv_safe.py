"""Every CSV the server writes opens safely in Excel: text that people typed never runs as a formula (a leading '),
and wallet numbers and digit-only references keep their digits (="0599123456": no lost leading zero, no scientific
notation). Unit tests, then each file: the institution's /org/ files, the admin's reconciliation, fund daily and pilot
summary files."""
import csv
import datetime
import io

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Role, User
from programmes import ledger as L
from programmes import services
from programmes.models import FundingPath, MemberRole, ProgrammeBusiness
from programmes.tests.helpers import make_business, make_day, make_member, make_programme, make_worker, \
    saturday_on_or_before
from yawmiyati import csv_safe

EVIL = "=HYPERLINK(\"http://x\",\"y\")"
PASSWORD = "Strong-Pass-2026!"


def parse(content):
    text = content.decode("utf-8") if isinstance(content, bytes) else content
    return list(csv.reader(io.StringIO(text.lstrip("﻿"))))


class CellTests(SimpleTestCase):
    def test_text_that_starts_like_a_formula(self):
        for value in ("=1+1", "+972", "-2", "@SUM(A1)", "\tx", "\rx"):
            self.assertEqual(csv_safe.text(value), "'" + value, repr(value))
        for value in ("منشأة", "a=b", "", 12, None, "1-2"):
            self.assertEqual(csv_safe.text(value), value)

    def test_digits_kept_as_text(self):
        self.assertEqual(csv_safe.digits_as_text("0599123456"), '="0599123456"')
        self.assertEqual(csv_safe.digits_as_text("+970599123456"), '="+970599123456"')
        self.assertEqual(csv_safe.digits_as_text("123456789012345"), '="123456789012345"')
        self.assertEqual(csv_safe.digits_as_text(""), "")
        self.assertEqual(csv_safe.digits_as_text("JP-1"), "JP-1")
        self.assertEqual(csv_safe.digits_as_text("=1+1"), "'=1+1")  # not digits: the formula rule

    def test_write_only_the_named_columns(self):
        out = io.StringIO()
        csv_safe.write(out, ["business", "wallet", "reference", "count"],
                       [[EVIL, "0599123456", "00123", 7], ["-x", "", "=bad", 0]])
        header, first, second = parse(out.getvalue())
        self.assertEqual(first, ["'" + EVIL, '="0599123456"', '="00123"', "7"])
        self.assertEqual(second, ["'-x", "", "'=bad", "0"])


class FilesTests(TestCase):
    def setUp(self):
        self.programme = make_programme(funding_path=FundingPath.INSTITUTION_DIRECT, name="+برنامج")
        week = saturday_on_or_before(self.programme.start_date)
        self.week = week if week >= self.programme.start_date else week + datetime.timedelta(days=7)
        self.biz_user, self.business = make_business("+970599770901", name=EVIL)
        self.business.support_wallet, self.business.support_wallet_provider = "0599000111", "PALPAY"
        self.business.save(update_fields=["support_wallet", "support_wallet_provider"])
        m = services.add_business(self.programme, self.business, self.programme.start_date)
        ProgrammeBusiness.objects.filter(pk=m.pk).update(payout_wallet_consent_at=self.programme.start_date,
                                                         payout_wallet_consent_note="x")
        make_day(self.programme, self.business, make_worker("+970599770902"), self.week + datetime.timedelta(days=1),
                 "VERIFIED_PAID", "WORKER_ACK")
        self.admin = User.objects.create_user("+970599770909", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)

    def org(self, role):
        member = make_member(self.programme, role, email=f"{role.lower()}-csv@example.org", password=PASSWORD)
        self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})

    def assert_safe(self, rows):
        cells = [c for row in rows for c in row]
        self.assertIn("'" + EVIL, cells)
        self.assertNotIn(EVIL, cells)

    def test_the_institution_files(self):
        self.org(MemberRole.FINANCE)
        week = {"week": self.week.isoformat()}
        rows = parse(self.client.get(reverse("programmes:statement-payments-csv"), week).content)
        self.assert_safe(rows)
        self.assertIn("'+برنامج", rows[1])
        self.assertIn('="0599000111"', rows[1])
        self.client.logout()
        self.org(MemberRole.MANAGER)
        for name in ("programmes:report-days-csv", "programmes:report-summary-csv"):
            rows = parse(self.client.get(reverse(name)).content)
            self.assertFalse(any(c.startswith(csv_safe.FORMULA_START) for row in rows for c in row), name)
        payment = L.record_payment(self.programme, self.week, self.business.pk, "000123456", self.admin)
        from programmes.models import SupportPayment
        SupportPayment.objects.filter(pk=payment.pk).update(
            recorded_at=payment.recorded_at - datetime.timedelta(days=4))
        rows = parse(self.client.get(reverse("programmes:statement-unmatched-csv"), week).content)
        self.assert_safe(rows)
        self.assertIn('="000123456"', rows[1])  # the reference keeps its zeros

    def test_the_admin_files(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        payment = L.record_payment(self.programme, self.week, self.business.pk, "BANK-1", self.admin)
        from programmes.models import SupportPayment
        SupportPayment.objects.filter(pk=payment.pk).update(
            recorded_at=payment.recorded_at - datetime.timedelta(days=4))
        rows = parse(api.get("/api/v1/admin/reconciliation/export/",
                             {"week": (self.week + datetime.timedelta(days=1)).isoformat()}).content)
        self.assert_safe(rows)
        rows = parse(api.get("/api/v1/admin/reports/pilot-summary/export/").content)
        self.assertEqual(rows[0], ["Metric", "Value"])
        self.assertFalse(any(c.startswith(csv_safe.FORMULA_START) for row in rows for c in row))
