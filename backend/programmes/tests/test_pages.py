"""Part 4: the /org/ pages. Role access on the server for every page, nothing forbidden in any page or CSV
(phones, wallets, Jawwal Pay transaction numbers, dispute texts), the audit log, sign-in."""
import datetime
import re
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import BusinessProfile, User
from audit.models import AuditEvent
from programmes.models import Institution, MemberRole, Programme, SupportPayment
from programmes.tests.helpers import HASH_KEY, make_member

PASSWORD = "Local-Demo-Pass-2026"
PAGES = ["programmes:dashboard", "programmes:businesses", "programmes:workers", "programmes:days",
         "programmes:statements", "programmes:reports", "programmes:settings"]
ALLOWED = {
    MemberRole.MANAGER: set(PAGES),
    MemberRole.ME: {"programmes:dashboard", "programmes:businesses", "programmes:workers", "programmes:days",
                    "programmes:reports"},
    MemberRole.FINANCE: {"programmes:statements", "programmes:reports"},
}
DOWNLOADS = ["programmes:report-summary-csv", "programmes:report-days-csv", "programmes:report-print"]
# Never on a page or in a file: phone numbers (+970…, 059…), Jawwal Pay references, dispute texts, wallets.
FORBIDDEN = [re.compile(r"\+97[02]\d{6,}"), re.compile(r"(?<![\d٠-٩])059\d{7}(?!\d)"), re.compile("JP-DEMO"),
             re.compile("نص اعتراض تجريبي"), re.compile("WALLET-0599")]


@override_settings(DEBUG=True, ELIGIBILITY_HASH_KEY=HASH_KEY)
class OrgPagesTests(TestCase):

    @classmethod
    def setUpTestData(cls):
        call_command("seed_institution_demo", stdout=StringIO())
        BusinessProfile.objects.filter(is_test=True).update(jawwal_pay_wallet="WALLET-0599")
        for user in User.objects.filter(email__startswith="demo-"):
            user.set_password(PASSWORD)
            user.save(update_fields=["password"])
        cls.programme = Programme.objects.get()

    def sign_in(self, role):
        email = {MemberRole.MANAGER: "demo-manager@example.org", MemberRole.ME: "demo-me@example.org",
                 MemberRole.FINANCE: "demo-finance@example.org"}[role]
        r = self.client.post(reverse("programmes:login"), {"email": email, "password": PASSWORD})
        self.assertEqual(r.status_code, 302, r.content[:300])

    def assert_clean(self, content, where):
        text = content.decode("utf-8") if isinstance(content, bytes) else content
        for pattern in FORBIDDEN:
            self.assertIsNone(pattern.search(text), f"{pattern.pattern} found in {where}")

    def test_role_access_on_every_page(self):
        for role, allowed in ALLOWED.items():
            self.client.logout()
            self.sign_in(role)
            for name in PAGES:
                with self.subTest(role=role, page=name):
                    r = self.client.get(reverse(name), follow=name == "programmes:dashboard" and role == MemberRole.FINANCE)
                    if name == "programmes:dashboard" and role == MemberRole.FINANCE:
                        self.assertEqual(r.redirect_chain[-1][0], reverse("programmes:statements"))
                        continue
                    self.assertEqual(r.status_code, 200 if name in allowed else 403)
            # The sidebar lists only what the role may open.
            html = self.client.get(reverse("programmes:reports")).content.decode()
            html = html[html.index('<nav class="side"'):html.index("</nav>")]
            for name in PAGES:
                shown = f'href="{reverse(name)}"' in html
                self.assertEqual(shown, name in allowed, (role, name))

    def test_nothing_forbidden_on_any_page_or_download(self):
        self.sign_in(MemberRole.MANAGER)
        for name in PAGES:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200)
            self.assert_clean(r.content, name)
        for page in range(1, 4):
            self.assert_clean(self.client.get(reverse("programmes:days") + f"?page={page}").content, "days page")
        for flt in ("WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED", "AWAITING_ACK", "OPEN_DISPUTE"):
            self.assert_clean(self.client.get(reverse("programmes:days") + f"?filter={flt}").content, flt)
        for name in DOWNLOADS:
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 200)
            self.assert_clean(r.content, name)
        self.client.logout()
        self.sign_in(MemberRole.FINANCE)
        for week in self.weeks():
            self.assert_clean(self.client.get(reverse("programmes:statements") + f"?week={week}").content, "statements")

    def weeks(self):
        from programmes.ledger import programme_weeks
        return [w.isoformat() for w in programme_weeks(self.programme)]

    def test_csv_is_utf8_with_bom_and_integer_agorot(self):
        self.sign_in(MemberRole.ME)
        r = self.client.get(reverse("programmes:report-days-csv"))
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        self.assertTrue(r.content.startswith("﻿".encode()))
        header, first = r.content.decode("utf-8-sig").splitlines()[:2]
        self.assertEqual(header, "work_date,week,business,worker,wage_agorot,support_agorot,day_type,proof")
        self.assertRegex(first.split(",")[4], r"^\d+$")
        self.assertRegex(first.split(",")[3], r"^Worker \d+$")
        summary = self.client.get(reverse("programmes:report-summary-csv")).content.decode("utf-8-sig")
        self.assertIn("verified_days,", summary)

    def test_workers_appear_under_pseudonyms_only(self):
        self.sign_in(MemberRole.MANAGER)
        html = self.client.get(reverse("programmes:workers")).content.decode()
        self.assertNotIn("عامل تجريبي", html)  # the real (demo) names
        self.assertIn("عامل ", html)
        self.assertIn("disabled", html)  # «إظهار الأسماء» is disabled

    def test_views_downloads_and_sign_in_are_audited(self):
        self.sign_in(MemberRole.ME)
        self.client.get(reverse("programmes:days") + "?filter=WORKER_ACK&week=" + self.weeks()[0])
        self.client.get(reverse("programmes:report-days-csv"))
        self.assertTrue(AuditEvent.objects.filter(action="org_login").exists())
        view = AuditEvent.objects.filter(action="org_view", details__page="days").latest("timestamp")
        self.assertEqual(view.details["filters"], {"filter": "WORKER_ACK", "week": self.weeks()[0]})
        self.assertEqual(AuditEvent.objects.filter(action="org_download").latest("timestamp").details["kind"], "days")
        self.client.get(reverse("programmes:statements"))
        self.assertTrue(AuditEvent.objects.filter(action="org_view_denied", details__page="statements").exists())

    def test_finance_records_a_payment_from_the_page_others_cannot(self):
        from programmes import ledger as L
        ledger = L.Ledger(self.programme)
        line = next(l for l in ledger.lines.values() if l.frozen is None and l.amount_due > 0)
        data = {"week": line.week.isoformat(), "business": line.business_id, "reference": "BANK-77"}
        for role in (MemberRole.MANAGER, MemberRole.ME):
            self.client.logout()
            self.sign_in(role)
            self.assertEqual(self.client.post(reverse("programmes:statements"), data).status_code, 403)
        self.client.logout()
        self.sign_in(MemberRole.FINANCE)
        before = SupportPayment.objects.count()
        r = self.client.post(reverse("programmes:statements"), data)
        self.assertContains(r, "سُجّلت الدفعة")
        self.assertEqual(SupportPayment.objects.count(), before + 1)
        payment = SupportPayment.objects.latest("recorded_at")
        self.assertEqual((payment.amount, payment.reference), (line.amount_due, "BANK-77"))
        r = self.client.post(reverse("programmes:statements"), {**data, "reference": ""})
        self.assertEqual(SupportPayment.objects.count(), before + 1)

    def test_only_the_manager_uploads_the_list_and_no_phone_comes_back(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_file = lambda: SimpleUploadedFile("list.csv", "phone,ref\n0599777001,N-1\nbad,N-2\n٠٥٩٩-٧٧٧-٠٠٢,N-3\n".encode(), "text/csv")
        self.sign_in(MemberRole.ME)
        self.assertEqual(self.client.post(reverse("programmes:workers"), {"file": csv_file()}).status_code, 403)
        self.client.logout()
        self.sign_in(MemberRole.MANAGER)
        r = self.client.post(reverse("programmes:workers"), {"file": csv_file()})
        self.assertContains(r, "غير مسجّل بعد")
        self.assertContains(r, "أرقام نُظّفت قبل المطابقة (حُذفت مسافات أو شرطات، أو قُرئت أرقام عربية): ١")
        self.assertNotContains(r, "0599777001")
        self.assertNotContains(r, "0599777002")
        self.assertNotIn("0599777001", str(list(AuditEvent.objects.values_list("details", flat=True))))

    def test_sign_in_lockout_and_other_accounts(self):
        for _ in range(5):
            self.client.post(reverse("programmes:login"), {"email": "demo-me@example.org", "password": "wrong"})
        r = self.client.post(reverse("programmes:login"), {"email": "demo-me@example.org", "password": PASSWORD})
        self.assertEqual(r.status_code, 429)
        # A worker or business cannot sign in here.
        worker = User.objects.filter(role="WORKER").first()
        worker.email = "w@example.org"
        worker.set_password(PASSWORD)
        worker.save()
        r = self.client.post(reverse("programmes:login"), {"email": "w@example.org", "password": PASSWORD},
                             REMOTE_ADDR="10.0.0.9")
        self.assertEqual(r.status_code, 401)

    def test_members_stay_inside_org(self):
        self.sign_in(MemberRole.MANAGER)
        self.assertEqual(self.client.get("/observer/").status_code, 403)
        self.assertEqual(self.client.get(reverse("notification-list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("programmes:dashboard"))["X-Robots-Tag"], "noindex, nofollow")

    def test_anonymous_goes_to_sign_in(self):
        for name in PAGES + DOWNLOADS:
            self.assertRedirects(self.client.get(reverse(name)), reverse("programmes:login"), fetch_redirect_response=False)

    def test_english(self):
        from programmes.models import InstitutionMember
        InstitutionMember.objects.filter(user__email="demo-manager@example.org").update(language="en")
        self.sign_in(MemberRole.MANAGER)
        html = self.client.get(reverse("programmes:dashboard")).content.decode()
        self.assertIn('dir="ltr"', html)
        self.assertIn("Verified days", html)

    def test_fonts_are_self_hosted(self):
        self.sign_in(MemberRole.MANAGER)
        html = self.client.get(reverse("programmes:dashboard")).content.decode()
        self.assertNotIn("googleapis", html)
        self.assertNotIn("cdn", html.lower())
        css = b"".join(self.client.get(reverse("programmes:asset", args=["fonts.css"])).streaming_content).decode()
        self.assertIn("IBM Plex Sans Arabic", css)
        self.assertEqual(self.client.get(reverse("programmes:asset", args=["ibm-plex-sans-arabic-400-arabic.woff2"])).status_code, 200)
        self.assertEqual(self.client.get("/org/assets/..%2Fviews.py").status_code, 404)


class DemoSeedRefusalTests(TestCase):

    @override_settings(DEBUG=False, ELIGIBILITY_HASH_KEY=HASH_KEY)
    def test_refused_without_debug_or_allow_flag(self):
        with self.assertRaises(CommandError):
            call_command("seed_institution_demo", stdout=StringIO())
        self.assertFalse(Institution.objects.exists())

    @override_settings(DEBUG=True, IS_PRODUCTION=True, ELIGIBILITY_HASH_KEY=HASH_KEY)
    def test_never_in_production_even_with_the_flag(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"ALLOW_DEMO_SEED": "1"}), self.assertRaises(CommandError):
            call_command("seed_institution_demo", stdout=StringIO())
        self.assertFalse(Institution.objects.exists())

    @override_settings(DEBUG=False, ELIGIBILITY_HASH_KEY=HASH_KEY)
    def test_allowed_with_the_flag_outside_production(self):
        import os
        from unittest import mock
        with mock.patch.dict(os.environ, {"ALLOW_DEMO_SEED": "1"}):
            call_command("seed_institution_demo", stdout=StringIO())
        self.assertTrue(BusinessProfile.objects.filter(is_test=True).count() == 6)
        self.assertFalse(BusinessProfile.objects.filter(is_test=False).exists())
