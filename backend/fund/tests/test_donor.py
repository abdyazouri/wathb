"""The donor portal and the public page: sign-in and lockout, the category chooser and its lock after first use,
privacy, the business-name consent, both languages, the PWA files and the portal link in the emails."""
import datetime
import re

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role, User
from fund import chuffed, services, weekly
from fund.models import Campaign, CampaignStatus, CheckTrigger, Donation, OutboxEmail, WeeklyCheck
from programmes import ledger as L
from programmes import services as programme_services
from programmes.models import FundingPath, Institution, InstitutionKind, Programme
from programmes.tests.helpers import make_business, make_day, make_worker, saturday_on_or_before

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
PAST = saturday_on_or_before(TODAY) - 21 * DAY
SECRETS = ("+970599123456", "PS99WALLET", "عامل سري", "شارع الأسرار", "نص اعتراض سري", "FUND-REF-SECRET",
           "other@example.com")


def code_of(donation):
    return re.search(r"WTHB-\w{4}-\w{4}", OutboxEmail.objects.filter(donation=donation).latest("pk").body).group(0)


class DonorTestBase(TestCase):
    def setUp(self):
        WeeklyCheck.objects.create(target_week=weekly.check_moment()[1], trigger=CheckTrigger.SCHEDULE)
        self.admin = User.objects.create_user("+970599940001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        self.campaign = Campaign.objects.create(fund=fund, title_ar="حملة", title_en="Back a day of work",
                                                status=CampaignStatus.LIVE, currency="USD")
        self.programme = Programme.objects.create(
            institution=fund, name="Fund construction", start_date=PAST - 14 * DAY, end_date=TODAY + 60 * DAY,
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=10_000_000,
            category="CONSTRUCTION", funding_path=FundingPath.FUND, share_payment_method="x")
        user, self.business = make_business("+970599940002", name="ورشة سرية للبناء", is_test=True)
        self.business.capacity, self.business.category = 1, "CONSTRUCTION"
        self.business.location_address, self.business.jawwal_pay_wallet = "شارع الأسرار", "PS99WALLET"
        self.business.save()
        programme_services.add_business(self.programme, self.business, self.programme.start_date)
        self.donation = self.give("ada@example.com", 10_000, "CONSTRUCTION", n=1)
        self.other = self.give("other@example.com", 10_000, "CONSTRUCTION", n=2)
        self.unassigned = self.give("ada@example.com", 5_000, "", n=3)
        services.record_transfer(PAST - 3 * DAY, 100_000, "BOP-1", [self.donation, self.other, self.unassigned])
        weekly.run_check(PAST, CheckTrigger.DEMO)  # reserves 12,000 (1 worker × 6 days × 2,000)
        self.worker = make_worker("+970599123456", name="عامل سري")
        make_day(self.programme, self.business, self.worker, PAST + DAY, "VERIFIED_PAID", "WORKER_ACK")
        week_line = L.Ledger(self.programme).line(PAST, self.business.pk)
        L.record_payment(self.programme, PAST, self.business.pk, "FUND-REF-SECRET", self.admin)
        self.paid = week_line.amount_due

    def give(self, email, amount, category, n):
        parsed = chuffed.Parsed(donation_id=f"t-{n}", campaign_id="", amount=amount, currency="USD",
                                converted_amount=amount, email=email, first_name="Ada", category=category,
                                donated_at=timezone.now() - datetime.timedelta(days=30 - n))
        return chuffed.record(parsed, self.campaign, "CSV")[0]

    def sign_in(self, email="ada@example.com", code=None, **extra):
        return self.client.post("/donor/login/", {"email": email, "code": code or code_of(self.donation)}, **extra)


class SignInTests(DonorTestBase):
    def test_sign_in_opens_the_chooser_then_the_portal(self):
        r = self.sign_in()
        self.assertRedirects(r, "/donor/choose/", fetch_redirect_response=False)
        self.assertEqual(self.client.session.get_expiry_age(), 7 * 24 * 3600)
        page = self.client.get("/donor/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["X-Robots-Tag"], "noindex, nofollow")
        self.assertContains(page, "Your donations")
        self.assertContains(page, f"…{code_of(self.donation)[-4:]}")

    def test_wrong_code_and_lockout(self):
        self.assertEqual(self.sign_in(code="WTHB-0000-0000").status_code, 401)
        self.assertEqual(self.sign_in(email="other@example.com").status_code, 401)  # someone else's email
        for _ in range(4):
            self.sign_in(code="WTHB-0000-0000", REMOTE_ADDR="10.1.1.1")
        r = self.sign_in(REMOTE_ADDR="10.1.1.2")  # 5 failures for this email: locked even with the right code
        self.assertEqual(r.status_code, 429)
        self.assertNotIn("donor_id", self.client.session)

    def test_a_code_from_the_outbox_works_and_a_new_one_voids_it(self):
        old = code_of(self.donation)
        services.issue_reference(self.donation, kind="reference_renewed")
        self.assertEqual(self.sign_in(code=old).status_code, 401)
        self.assertEqual(self.sign_in(code=code_of(self.donation)).status_code, 302)

    def test_emails_carry_the_portal_link(self):
        with override_settings(DONOR_PORTAL_URL="https://fund.example.org/donor/"):
            services.issue_reference(self.other, kind="reference_renewed")
        self.assertIn("https://fund.example.org/donor/", OutboxEmail.objects.filter(donation=self.other).latest("pk").body)


class ChooserTests(DonorTestBase):
    def test_choose_then_change_until_first_use(self):
        self.sign_in()
        page = self.client.get("/donor/choose/")
        self.assertContains(page, "Construction")
        self.assertContains(page, "Where it&#x27;s most needed")
        r = self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "CONSTRUCTION"})
        self.assertRedirects(r, "/donor/", fetch_redirect_response=False)
        self.unassigned.refresh_from_db()
        self.assertEqual((self.unassigned.category, self.unassigned.category_source), ("CONSTRUCTION", "DONOR"))
        # The first donation already paid wages (FIFO: it reached the fund first): locked.
        r = self.client.post("/donor/choose/", {"donation": self.donation.pk, "category": "CONSTRUCTION"})
        self.assertEqual(self.client.get(f"/donor/choose/?donation={self.donation.pk}").status_code, 302)

    def test_most_needed_resolves_at_once_and_an_unused_credit_moves(self):
        Programme.objects.create(
            institution=self.programme.institution, name="Cleaning", start_date=TODAY, end_date=TODAY + 30 * DAY,
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=20_000_000,
            category="CLEANING", funding_path=FundingPath.FUND, share_payment_method="x")
        self.sign_in()
        self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "MOST_NEEDED"})
        self.unassigned.refresh_from_db()
        self.assertEqual((self.unassigned.category, self.unassigned.category_source), ("CLEANING", "FALLBACK"))
        credited = self.unassigned.ils_received
        self.assertEqual(services.balance("CLEANING"), credited)
        # Not used yet: it can still move, and its credit moves with it (append-only entries).
        before = services.balance("CONSTRUCTION")
        self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "CONSTRUCTION"})
        self.unassigned.refresh_from_db()
        self.assertEqual(self.unassigned.category, "CONSTRUCTION")
        self.assertEqual((services.balance("CLEANING"), services.balance("CONSTRUCTION")), (0, before + credited))


class PortalTests(DonorTestBase):
    def test_timeline_and_attribution(self):
        self.sign_in()
        self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "CONSTRUCTION"})
        html = self.client.get("/donor/").content.decode()
        for label in ("Received on Chuffed", "In the Gaza fund", "Being paid as wages", "Work days funded"):
            self.assertIn(label, html)
        self.assertIn("₪20", html)  # the payment (one verified day × 20 ₪), all from the first donation
        self.assertNotIn("other@example.com", html)

    def test_privacy_on_every_page(self):
        self.sign_in()
        self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "CONSTRUCTION"})
        pages = [self.client.get(p).content.decode() for p in ("/donor/", "/donor/?lang=ar", "/fund/", "/fund/?lang=ar",
                                                               "/fund/thanks/")]
        for html in pages:
            for secret in SECRETS:
                self.assertNotIn(secret, html)
            self.assertNotIn("ورشة سرية للبناء", html)  # no consent: not named

    def test_business_name_only_with_consent(self):
        self.sign_in()
        self.assertIn("Construction business 1", self.client.get("/donor/?lang=en").content.decode())
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(self.admin).access_token}")
        r = api.patch(f"/api/v1/admin/businesses/{self.business.pk}/programme-profile/", {"public_name_consent": True},
                      format="json")
        self.assertEqual((r.status_code, r.data["public_name_consent"]), (200, True))
        html = self.client.get("/donor/").content.decode()
        self.assertIn("ورشة سرية للبناء", html)
        self.assertNotIn("Construction business 1", html)

    def test_english_and_arabic(self):
        self.sign_in()
        en = self.client.get("/donor/?lang=en").content.decode()
        self.assertIn('dir="ltr"', en)
        ar = self.client.get("/donor/?lang=ar").content.decode()
        self.assertIn('dir="rtl"', ar)
        self.assertIn("تبرعاتك", ar)
        public = self.client.get("/fund/?lang=ar").content.decode()
        self.assertIn("تُستقبل التبرعات على Chuffed وتُحوَّل إلى حساب صندوق وَثْب المخصص في غزة.", public)
        public = self.client.get("/fund/?lang=en").content.decode()
        self.assertIn("Donations are received on Chuffed and transferred to the Wathb Fund's dedicated account in Gaza.",
                      public.replace("&#x27;", "'"))
        for html in (en, ar, public):
            self.assertNotIn("Tech for Palestine", html)

    def test_public_page_pwa_and_thanks(self):
        page = self.client.get("/fund/")
        self.assertContains(page, "Donations open soon")  # no chuffed_url yet
        self.campaign.chuffed_url = "https://chuffed.org/project/example"
        self.campaign.save()
        self.assertContains(self.client.get("/fund/"), 'href="https://chuffed.org/project/example"')
        self.assertContains(self.client.get("/fund/thanks/"), "Your Wathb reference code is on its way to your email.")
        manifest = self.client.get("/donor/manifest.webmanifest")
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        self.assertEqual((manifest.json()["start_url"], manifest.json()["display"]), ("/donor/", "standalone"))
        self.assertEqual(self.client.get("/donor/assets/apple-touch-icon.png").status_code, 200)
        self.assertEqual(self.client.get("/donor/assets/../models.py").status_code, 404)
        self.assertRedirects(self.client.get("/donor/"), "/donor/login/", fetch_redirect_response=False)
