"""The donor portal (web only): sign-in (code variants) and lockout, the category chooser and its lock after first use,
the running programmes, privacy, the business-name consent, both languages, the PWA files, the portal link in the
emails, and no public fund pages."""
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
        self.unassigned = self.give("ada@example.com", 5_000, "", n=3, age=datetime.timedelta(hours=1))  # in time
        services.record_transfer(PAST - 3 * DAY, 100_000, "BOP-1", [self.donation, self.other, self.unassigned])
        weekly.run_check(PAST, CheckTrigger.DEMO)  # reserves 12,000 (1 worker × 6 days × 2,000)
        self.worker = make_worker("+970599123456", name="عامل سري")
        make_day(self.programme, self.business, self.worker, PAST + DAY, "VERIFIED_PAID", "WORKER_ACK")
        from fund import daily
        payment = daily.record_payment(self.programme, self.business, PAST + DAY, "FUND-REF-SECRET", self.admin)
        self.paid = payment.amount

    def give(self, email, amount, category, n, age=None):
        parsed = chuffed.Parsed(donation_id=f"t-{n}", campaign_id="", amount=amount, currency="USD",
                                converted_amount=amount, email=email, first_name="Ada", category=category,
                                donated_at=timezone.now() - (age or datetime.timedelta(days=30 - n)))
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
        self.assertContains(page, "Your impact")
        self.assertContains(page, f"…{code_of(self.donation)[-4:]}")

    def test_code_variants_sign_in(self):
        self.assertEqual(services.normalise_code("wthb 4hx2 9vtc"), "WTHB-4HX2-9VTC")
        self.assertEqual(services.normalise_code("4HX29VTC"), "WTHB-4HX2-9VTC")
        self.assertEqual(services.normalise_code(" 4hx2-9vtc "), "WTHB-4HX2-9VTC")
        self.assertEqual(services.normalise_code("WTHB-4HX2-9VTO"), "WTHB-4HX2-9VT0")  # O read as zero
        self.assertIsNone(services.normalise_code("WTHB-4HX2-9VT"))
        self.assertIsNone(services.normalise_code("WTHB-4HX2-9VTU"))
        code = code_of(self.donation)
        body = code[5:].replace("-", "")
        for variant in (code.lower(), code.replace("-", " "), body, body.lower(), f"{body[:4]} {body[4:]}",
                        f"wthb{body}".lower()):
            with self.subTest(variant=variant):
                self.client.post("/donor/logout/")
                self.assertEqual(self.sign_in(code=variant).status_code, 302)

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

    def test_the_link_back_to_the_donations_has_its_text(self):
        self.sign_in()
        self.assertContains(self.client.get("/donor/choose/"), '>Your donations</a>')
        self.assertContains(self.client.get("/donor/choose/?lang=ar"), '>تبرعاتك</a>')

    def test_no_programme_yet_no_form_but_a_sentence(self):
        Programme.objects.filter(funding_path=FundingPath.FUND).update(end_date=TODAY - DAY)
        self.sign_in()
        for lang, sentence, link in (
                ("en", "No programme is open yet. Your donation is safe, and you can choose a kind of work once the "
                       "first programme opens.", "Your donations"),
                ("ar", "لا برامج مفتوحة بعد. تبرعك محفوظ، وتستطيع اختيار نوع العمل حين يُفتح أول برنامج.", "تبرعاتك")):
            page = self.client.get(f"/donor/choose/?lang={lang}").content.decode()
            self.assertIn(sentence, page)
            self.assertIn(f'href="/donor/">{link}</a>', page)
            self.assertNotIn('<form method="post"', page)
            self.assertNotIn('name="category"', page)

    def test_chooser_errors_are_sentences(self):
        self.sign_in()
        page = self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "SPACE"}).content.decode()
        self.assertIn("Please choose one of the kinds of work listed.", page)
        self.assertNotIn("unknown_category", page)
        from unittest import mock
        with mock.patch("fund.services.neediest_category", return_value=None):
            page = self.client.post("/donor/choose/?lang=ar",
                                    {"donation": self.unassigned.pk, "category": "MOST_NEEDED"}).content.decode()
        self.assertIn("لا برنامج في الصندوق ينتظر مالًا الآن.", page)
        self.assertNotIn("no_programme", page)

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

    def test_funded_days_whole_without_a_decimal_and_in_words(self):
        from fund.web import Fmt
        self.sign_in()
        en = self.client.get("/donor/?lang=en").content.decode()
        ar = self.client.get("/donor/?lang=ar").content.decode()
        self.assertIn(f"{Fmt('en').money(self.paid)} · 1 work day</span>", en)  # one verified day, the first donation
        self.assertIn("<span>Work days funded</span><span>1</span>", en)
        self.assertIn(f"{Fmt('ar').money(self.paid)}، يوم عمل واحد</span>", ar)
        self.assertIn("<span>أيام عمل مُوّلت</span><span>١</span>", ar)
        self.assertRegex(en, r"<td>₪20</td><td>1</td>")  # the week's row
        for html in (en, ar):
            main = html[html.index("<main>"):]  # the viewport meta has «initial-scale=1.0»
            self.assertNotIn("1.0", main)
            self.assertNotIn("١٫٠", main)

    def test_privacy_on_every_page(self):
        self.sign_in()
        self.client.post("/donor/choose/", {"donation": self.unassigned.pk, "category": "CONSTRUCTION"})
        pages = [self.client.get(p).content.decode() for p in ("/donor/", "/donor/?lang=ar", "/donor/login/",
                                                               f"/donor/choose/?donation={self.unassigned.pk}")]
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
        self.assertIn("Your impact", en)
        self.assertIn("Donations are received on Chuffed and transferred to the Wathb Fund's dedicated account in Gaza.",
                      en.replace("&#x27;", "'"))
        ar = self.client.get("/donor/?lang=ar").content.decode()
        self.assertIn('dir="rtl"', ar)
        self.assertIn("أثر تبرعاتك", ar)
        self.assertIn("تُستقبل التبرعات على Chuffed وتُحوَّل إلى حساب صندوق وَثْب المخصص في غزة.", ar)
        for html in (en, ar):
            self.assertNotIn("Tech for Palestine", html)
            self.assertNotIn("Received in Gaza", html)  # the fund-wide panel is gone

    def test_no_public_fund_pages_and_the_pwa_files(self):
        for path in ("/fund/", "/fund/thanks/", "/fund/?lang=ar"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
        manifest = self.client.get("/donor/manifest.webmanifest")
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        self.assertEqual((manifest.json()["start_url"], manifest.json()["display"]), ("/donor/", "standalone"))
        self.assertEqual(self.client.get("/donor/assets/apple-touch-icon.png").status_code, 200)
        self.assertEqual(self.client.get("/donor/assets/../models.py").status_code, 404)
        self.assertRedirects(self.client.get("/donor/"), "/donor/login/", fetch_redirect_response=False)
        login = self.client.get("/donor/login/")
        self.assertEqual(login["X-Robots-Tag"], "noindex, nofollow")
        self.assertNotIn("/fund/", OutboxEmail.objects.latest("pk").body)

    def test_running_programmes_today_with_their_last_week(self):
        fund = self.programme.institution

        def fund_programme(name, category, start, end, path=FundingPath.FUND, institution=fund):
            return Programme.objects.create(
                institution=institution, name=name, start_date=start, end_date=end, reference_daily_wage=4000,
                support_per_day=2000, support_cap_per_day=2000, support_budget=1_000_000, category=category,
                funding_path=path, share_payment_method="x")

        fund_programme("Cleaning waiting", "CLEANING", TODAY - 3 * DAY, TODAY + 30 * DAY)
        fund_programme("Ended", "CONSTRUCTION", TODAY - 60 * DAY, TODAY - DAY)
        fund_programme("Not yet", "CONSTRUCTION", TODAY + 2 * DAY, TODAY + 30 * DAY)
        association = Institution.objects.create(name="جمعية")
        fund_programme("Institution's", "CONSTRUCTION", TODAY - 3 * DAY, TODAY + 30 * DAY,
                       path=FundingPath.INSTITUTION_INDIRECT, institution=association)
        from fund import donor as D
        rows = D.running_programmes(self.donation.donor, "en")
        self.assertEqual([(r["name"], r["last_week"]) for r in rows],
                         [("Fund construction", PAST), ("Cleaning waiting", None)])  # the donor's category first
        self.sign_in()
        html = self.client.get("/donor/?lang=en").content.decode()
        self.assertIn("Running programmes", html)
        self.assertIn("Waiting for funding", html)
        self.assertNotIn("Ended", html)
        self.assertNotIn("Institution&#x27;s", html)
