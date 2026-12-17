"""The thank-you email's impact line (estimated work days) and its amount format, the suggested category saved at
recording, the fallback in hours (from the later of donated_at and created_at; from the cron, before the weekly
selection; never on the demo service), the two new settings, and no personal data in the emails."""
import datetime
import json
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from audit.models import AuditEvent
from fund import chuffed, services, weekly
from fund.models import (
    Campaign, CampaignStatus, CategorySource, CheckTrigger, Donation, DonationSource, FundSettings, OutboxEmail,
    ProgrammeWeek,
)
from fund.tests.test_fund import CONFIRMED, KEYS, sign, with_data
from fund.tests.test_weekly import PAST, TODAY, WeeklyBase

HOUR = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)


@override_settings(**KEYS)
class ImpactBase(WeeklyBase):
    n = 0

    def setUp(self):
        super().setUp()
        self.usd = Campaign.objects.create(fund=self.fund, title_ar="حملة", title_en="Campaign",
                                           status=CampaignStatus.LIVE, currency="USD")

    def settings_row(self, **values):
        s = services.fund_settings()
        for k, v in values.items():
            setattr(s, k, v)
        s.save()

    def give(self, amount=1000, converted=1000, category="", currency="USD", campaign=None, age=None):
        ImpactBase.n += 1
        parsed = chuffed.Parsed(
            donation_id=f"i-{ImpactBase.n}", campaign_id="", amount=amount, currency=currency,
            converted_amount=converted, donated_at=timezone.now() - (age or datetime.timedelta(minutes=5)),
            email=f"d{ImpactBase.n}@example.com", first_name="Dana", category=category)
        donation = chuffed.record(parsed, campaign or self.usd, DonationSource.WEBHOOK)[0]
        if age:  # recorded then too
            Donation.objects.filter(pk=donation.pk).update(created_at=parsed.donated_at)
            donation.refresh_from_db()
        return donation

    def thanks(self, donation):
        return OutboxEmail.objects.get(donation=donation, kind="donation_thanks").body

    def age(self, donation, delta):
        Donation.objects.filter(pk=donation.pk).update(donated_at=timezone.now() - delta,
                                                       created_at=timezone.now() - delta)


class ImpactLineTests(ImpactBase):
    def test_realised_rate_from_the_latest_non_direct_batch_in_the_same_currency(self):
        self.programme([1], support=2000, category="CLEANING")
        gbp = Campaign.objects.create(fund=self.fund, title_ar="ح", title_en="GBP", status=CampaignStatus.LIVE,
                                      currency="GBP")
        services.record_transfer(TODAY - 9 * DAY, 30_000, "OLD", [self.give(converted=10_000)])  # 3.00 per cent
        services.record_transfer(TODAY - 5 * DAY, 35_000, "NEW", [self.give(converted=10_000)])  # 3.50: used
        services.record_transfer(TODAY - 3 * DAY, 90_000, "GBP", [self.give(converted=10_000, campaign=gbp)])
        services.record_transfer(TODAY - 2 * DAY, 99_000, "MIXED", [self.give(converted=10_000),
                                                                    self.give(converted=10_000, campaign=gbp)])
        services.record_direct(ils_received=900_000, received_on=TODAY - DAY, email="w@example.com",
                               wallet_reference="W-1", category="CLEANING")
        self.assertEqual(services.realised_rate("USD"), Decimal("3.5"))
        self.settings_row(fee_percent=10, estimated_rate_agorot=999)  # a batch exists: the setting is not used
        d = self.give(amount=1000, converted=1000, category="CLEANING")
        # 1000 × 3.5 × 0.9 = 3150 agorot ÷ 2000 = 1.575 → 1.6
        self.assertEqual(services.impact(d), (Decimal("1.6"), "CLEANING"))
        body = self.thanks(d)
        self.assertIn("With today's numbers, your $10.00 covers the fund's share of about 1.6 work days in Cleaning.",
                      body)
        self.assertIn("بأرقام اليوم، يغطي تبرعك بمبلغ ١٠٫٠٠ $ حصة الصندوق من نحو ١٫٦ يوم عمل في قطاع «تنظيف».", body)
        self.assertLess(body.index("Thank you for your donation"), body.index("With today's numbers"))
        self.assertLess(body.index("With today's numbers"), body.index("You can choose the type of work"))
        self.assertLess(body.index("You can choose the type of work"), body.index("Your reference code"))
        self.assertIn("Your donation goes to Cleaning. You can change this from the link until your donation is first "
                      "used.", body)
        self.assertIn("يذهب تبرعك إلى قطاع «تنظيف»، ويمكنك تغيير ذلك من الرابط إلى أن يُستعمل تبرعك أول مرة.", body)
        self.assertNotIn("If you don't choose", body)
        self.assertLess(body.index("To sign in"), body.index("Your donation goes to"))
        self.assertLess(body.index("Your donation goes to"), body.index("────────"))  # English first, then Arabic

    def test_the_default_rate_before_any_batch(self):
        self.programme([1], support=2500, category="CLEANING")
        self.settings_row(estimated_rate_agorot=320)
        self.assertEqual(services.realised_rate("USD"), Decimal("3.2"))
        d = self.give(amount=1000, converted=1000, category="CLEANING")
        self.assertEqual(services.impact(d)[0], Decimal("1.3"))  # 3200 ÷ 2500 = 1.28
        self.assertIn("about 1.3 work days in Cleaning", self.thanks(d))

    def test_a_direct_donation_uses_its_received_shekels(self):
        self.programme([1], support=2000, category="CLEANING")
        d = services.record_direct(ils_received=5_000, received_on=TODAY, email="w@example.com",
                                   wallet_reference="W-9", category="CLEANING", fee=500)
        # (5000 − 500) ÷ 2000 = 2.25 → 2.3 (half up); no rate is needed
        self.assertEqual(services.impact(d), (Decimal("2.3"), "CLEANING"))
        body = self.thanks(d)
        self.assertIn("your ₪50.00 covers the fund's share of about 2.3 work days in Cleaning.", body)
        self.assertIn("يغطي تبرعك بمبلغ ٥٠٫٠٠ ₪ حصة الصندوق من نحو ٢٫٣ يوم عمل في قطاع «تنظيف».", body)

    def test_weighted_by_weekly_capacity_days(self):
        self.programme([3], support=2000, category="CLEANING")  # 2000 × 3 × 6 = 36,000 for 18 capacity-days
        self.programme([1], support=4000, category="CLEANING")  # 4000 × 1 × 6 = 24,000 for 6
        self.programme([5], support=9000, category="CONSTRUCTION")  # another category: not counted
        self.assertEqual(services.daily_support("CLEANING"), Decimal(2500))  # 60,000 ÷ 24, not (2000 + 4000) ÷ 2
        self.settings_row(estimated_rate_agorot=300)
        d = self.give(amount=1000, converted=1000, category="CLEANING")
        self.assertEqual(services.impact(d)[0], Decimal("1.2"))  # 3000 ÷ 2500

    def test_rounding_to_one_decimal_and_the_threshold(self):
        self.programme([1], support=2000, category="CLEANING")
        self.settings_row(estimated_rate_agorot=100)
        cases = ((4_500, "2.3"), (4_490, "2.2"), (2_000, "1.0"), (200, "0.1"), (199, None), (10, None))
        for converted, shown in cases:
            with self.subTest(converted=converted):
                d = self.give(amount=converted, converted=converted, category="CLEANING")
                estimate = services.impact(d)
                self.assertEqual(estimate and str(estimate[0]), shown)
                self.assertEqual("With today's numbers" in self.thanks(d), shown is not None)

    def test_no_line_without_a_programme_a_rate_or_a_converted_amount(self):
        self.settings_row(estimated_rate_agorot=320)
        no_programme = self.give(category="FOOD")
        self.programme([1], support=2000, category="CLEANING")
        no_converted = self.give(amount=900, converted=None, currency="EUR", category="CLEANING")
        self.settings_row(estimated_rate_agorot=0)
        no_rate = self.give(category="CLEANING")
        for d in (no_programme, no_converted, no_rate):
            with self.subTest(donation=d.pk):
                self.assertIsNone(services.impact(d))
                body = self.thanks(d)  # the email is still sent, with the code and the link
                self.assertNotIn("With today's numbers", body)
                self.assertNotIn("بأرقام اليوم", body)
                self.assertIn("You can choose the type of work your donation supports: open the link below and sign "
                              "in.", body)
                self.assertIn("يمكنك اختيار نوع العمل الذي يدعمه تبرعك: افتح الرابط في الأسفل وادخل.", body)
                self.assertRegex(body, r"Your reference code: WTHB-\w{4}-\w{4}")
                self.assertIn("To sign in, open the link and enter this email and your reference code.", body)

    def test_a_renewed_code_email_is_unchanged(self):
        self.programme([1], support=2000, category="CLEANING")
        self.settings_row(estimated_rate_agorot=320)
        d = self.give(category="CLEANING")
        services.issue_reference(d, kind="reference_renewed")
        renewed = OutboxEmail.objects.get(donation=d, kind="reference_renewed").body
        self.assertNotIn("With today's numbers", renewed)
        self.assertNotIn("You can choose", renewed)


class SuggestedCategoryTests(ImpactBase):
    def test_saved_at_recording_and_kept_when_needs_change(self):
        self.programme([1], support=2000, category="CLEANING")
        self.settings_row(estimated_rate_agorot=320)
        d = self.give()
        self.assertEqual((d.category, d.suggested_category), ("", "CLEANING"))
        # the line uses the suggested category, and the email says where it will go
        body = self.thanks(d)
        self.assertIn("about 1.6 work days in Cleaning.", body)
        self.assertIn("If you don't choose within 12 hours, we'll place it in Cleaning, where fund programmes need it "
                      "most right now.", body)
        self.assertIn("إن لم تختر خلال ١٢ ساعة، نضعه في قطاع «تنظيف»، حيث تحتاجه برامج الصندوق أكثر الآن.", body)
        # needs change: construction now lacks far more; the saved suggestion does not move
        p = self.programme([1], support=2000, category="CONSTRUCTION")
        p.support_budget = 900_000_000
        p.save()
        self.assertEqual(services.neediest_category(), "CONSTRUCTION")
        d.refresh_from_db()
        self.assertEqual(d.suggested_category, "CLEANING")
        with_category = self.give(category="CONSTRUCTION")
        self.assertEqual(with_category.suggested_category, "")

    def test_every_path_saves_it(self):
        self.programme([1], support=2000, category="CLEANING")
        raw, signature = sign(with_data(id=5501, campaign=None, perk=None))
        self.assertEqual(self.client.post("/hooks/chuffed/", raw, content_type="application/json",
                                          HTTP_SIGNATURE=signature).status_code, 200)
        chuffed.import_csv("ID,Email,Donation,Currency\n5502,c@example.com,5.00,USD\n", self.usd)
        direct = services.record_direct(ils_received=5_000, received_on=TODAY, email="w@example.com",
                                        wallet_reference="W-2")
        for d in (Donation.objects.get(chuffed_donation_id="5501"), Donation.objects.get(chuffed_donation_id="5502"),
                  direct):
            self.assertEqual(d.suggested_category, "CLEANING", d.source)

    def test_none_without_a_programme(self):
        d = self.give()
        self.assertEqual(d.suggested_category, "")
        body = self.thanks(d)
        self.assertIn("If you don't choose within 12 hours, we'll place it where fund programmes need it most.", body)
        self.assertIn("إن لم تختر خلال ١٢ ساعة، نضعه حيث تحتاجه برامج الصندوق أكثر.", body)

    def test_the_hours_come_from_the_setting(self):
        self.settings_row(fallback_hours=2)
        self.assertIn("within 2 hours", self.thanks(self.give()))
        self.assertIn("خلال ساعتين", self.thanks(self.give()))
        self.settings_row(fallback_hours=1)
        self.assertIn("within 1 hour,", self.thanks(self.give()))
        self.settings_row(fallback_hours=48)
        self.assertIn("خلال ٤٨ ساعة", self.thanks(self.give()))
        self.settings_row(fallback_hours=5)
        self.assertIn("خلال ٥ ساعات", self.thanks(self.give()))


class FallbackHoursTests(ImpactBase):
    def test_not_before_the_set_hours_then_the_suggested_category(self):
        self.programme([1], category="CLEANING")
        d = self.give()
        services.record_transfer(TODAY, 3_000, "T", [d])
        self.age(d, 11 * HOUR)
        self.assertEqual(services.apply_fallbacks(), 0)
        d.refresh_from_db()
        self.assertEqual(d.category, "")
        self.assertEqual(services.apply_fallbacks(timezone.now() + 2 * HOUR), 1)  # 13 hours after donated_at
        d.refresh_from_db()
        self.assertEqual((d.category, d.category_source), ("CLEANING", CategorySource.FALLBACK))
        self.assertEqual(services.balance("CLEANING"), 3_000)
        self.assertTrue(AuditEvent.objects.filter(action="fund_category_set", object_id=str(d.pk),
                                                  details__source="FALLBACK").exists())
        body = OutboxEmail.objects.get(donation=d, kind="category_fallback").body
        self.assertIn("after 12 hours we placed it in Cleaning", body)
        self.assertIn("You can still change it from the link until your donation is first used: /donor/", body)
        self.assertIn("فوضعناه بعد ١٢ ساعة في قطاع «تنظيف»", body)
        self.assertIn("يمكنك تغيير الفئة من الرابط إلى أن يُستعمل تبرعك أول مرة", body)

    def test_the_neediest_category_when_the_suggested_one_has_no_programme_left(self):
        cleaning = self.programme([1], category="CLEANING")
        d = self.give(age=13 * HOUR)
        self.assertEqual(d.suggested_category, "CLEANING")
        cleaning.end_date = TODAY - DAY
        cleaning.save()
        self.programme([1], category="CONSTRUCTION")
        self.assertEqual(services.apply_fallbacks(), 1)
        d.refresh_from_db()
        self.assertEqual((d.category, d.category_source), ("CONSTRUCTION", CategorySource.FALLBACK))

    def test_no_programme_at_all_keeps_it_without_a_category(self):
        d = self.give(age=30 * HOUR)
        self.assertEqual(services.apply_fallbacks(), 0)
        d.refresh_from_db()
        self.assertEqual(d.category, "")

    def test_in_transit_included_reversed_excluded(self):
        self.programme([1], category="CLEANING")
        in_transit = self.give(age=13 * HOUR)
        reversed_ = services.record_direct(ils_received=5_000, received_on=TODAY, email="w@example.com",
                                           wallet_reference="W-3")
        services.reverse_direct(reversed_, "خطأ", self.admin)
        self.age(reversed_, 13 * HOUR)
        self.assertEqual(services.apply_fallbacks(), 1)
        in_transit.refresh_from_db(); reversed_.refresh_from_db()
        self.assertEqual((in_transit.state, in_transit.category), ("IN_TRANSIT", "CLEANING"))
        self.assertEqual(reversed_.category, "")
        services.record_transfer(TODAY, 3_000, "T", [in_transit])  # its credit goes in when the money arrives
        self.assertEqual(services.balance("CLEANING"), 3_000)

    def test_runs_from_run_fund_check(self):
        self.programme([1], category="CLEANING")
        d = self.give(age=13 * HOUR)
        out = StringIO()
        call_command("run_fund_check", stdout=out)
        d.refresh_from_db()
        self.assertEqual(d.category, "CLEANING")
        self.assertIn("given a category after the deadline: 1", out.getvalue())

    def test_runs_from_the_lazy_run(self):
        self.programme([1], category="CLEANING")
        d = self.give(age=13 * HOUR)
        weekly.lazy()
        d.refresh_from_db()
        self.assertEqual(d.category, "CLEANING")

    def test_runs_before_the_weekly_selection(self):
        p = self.programme([1], support=2000, category="CLEANING")  # quorum 2000 × 1 × 6 = 12,000
        d = self.give(converted=10_000)
        services.record_transfer(PAST - 7 * DAY, 12_000, "T", [d])
        self.age(d, 13 * HOUR)
        self.assertEqual(services.balance("CLEANING"), 0)
        weekly.run_check(PAST, CheckTrigger.ADMIN)
        d.refresh_from_db()
        self.assertEqual(d.category, "CLEANING")
        self.assertTrue(ProgrammeWeek.objects.filter(programme=p, week_start=PAST).exists())
        self.assertEqual(services.balance("CLEANING"), 0)

    def test_never_on_the_demo_service(self):
        p = self.programme([1], support=2000, category="CLEANING")
        d = self.give(converted=10_000, age=30 * DAY)
        services.record_transfer(PAST - 7 * DAY, 12_000, "T", [d])
        with override_settings(DEMO_MODE=True):
            self.assertEqual(services.apply_fallbacks(timezone.now() + 30 * DAY), 0)
            call_command("run_fund_check", stdout=StringIO())
            weekly.lazy()
            for path in ("donations/", "pools/"):
                self.assertEqual(self.client.get(f"/api/v1/admin/fund/{path}", **self.auth()).status_code, 200)
            weekly.run_check(PAST, CheckTrigger.DEMO)
            d.refresh_from_db()
            self.assertEqual(d.category, "")
            self.assertFalse(OutboxEmail.objects.filter(kind="category_fallback").exists())
            self.assertFalse(ProgrammeWeek.objects.filter(programme=p).exists())  # the pool stayed empty
        self.assertEqual(services.apply_fallbacks(), 1)  # outside it, as before
        d.refresh_from_db()
        self.assertEqual((d.category, d.category_source), ("CLEANING", CategorySource.FALLBACK))

    def test_a_late_import_gets_the_full_hours_from_when_it_was_recorded(self):
        self.programme([1], category="CLEANING")
        made = (timezone.now() - 3 * DAY).strftime("%Y-%m-%d %H:%M:%S")
        chuffed.import_csv(f"ID,Email,Donation,Currency,Date (UTC)\n8801,late@example.com,5.00,USD,{made}\n",
                           self.usd)
        d = Donation.objects.get(chuffed_donation_id="8801")
        self.assertLess(d.donated_at, timezone.now() - 2 * DAY)  # made three days ago
        self.assertIn("If you don't choose within 12 hours", self.thanks(d))
        self.assertEqual(services.apply_fallbacks(), 0)
        self.assertEqual(services.apply_fallbacks(timezone.now() + 11 * HOUR), 0)
        self.assertEqual(services.apply_fallbacks(timezone.now() + 12 * HOUR + datetime.timedelta(minutes=1)), 1)
        d.refresh_from_db()
        self.assertEqual(d.category, "CLEANING")

    def test_a_webhook_donation_behaves_as_before(self):
        self.programme([1], category="CLEANING")
        made = timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        raw, signature = sign(with_data(id=8802, created_at=made, campaign=None, perk=None))
        self.client.post("/hooks/chuffed/", raw, content_type="application/json", HTTP_SIGNATURE=signature)
        d = Donation.objects.get(chuffed_donation_id="8802")
        self.assertEqual(services.apply_fallbacks(timezone.now() + 11 * HOUR + 58 * datetime.timedelta(minutes=1)), 0)
        self.assertEqual(services.apply_fallbacks(timezone.now() + 12 * HOUR + datetime.timedelta(minutes=1)), 1)
        d.refresh_from_db()
        self.assertEqual(d.category, "CLEANING")


class AmountFormatTests(ImpactBase):
    def test_one_amount_format_in_every_fund_email(self):
        self.programme([1], support=2000, category="CLEANING")
        self.settings_row(estimated_rate_agorot=320)
        d = self.give(amount=1000, converted=1000)
        body = self.thanks(d)
        # the intro and the impact line show the same amount, in both languages
        self.assertIn("Thank you for your donation of $10.00 to the Wathb Fund.", body)
        self.assertIn("With today's numbers, your $10.00 covers", body)
        self.assertIn("شكرًا لتبرعك بمبلغ ١٠٫٠٠ $ لصندوق وَثْب.", body)
        self.assertIn("بأرقام اليوم، يغطي تبرعك بمبلغ ١٠٫٠٠ $ حصة", body)
        self.assertNotIn("USD", body)
        services.issue_reference(d, kind="reference_renewed")
        renewed = OutboxEmail.objects.get(donation=d, kind="reference_renewed").body
        self.assertIn("for your donation of $10.00.", renewed)
        self.assertIn("لتبرعك بمبلغ ١٠٫٠٠ $.", renewed)
        self.age(d, 13 * HOUR)
        services.apply_fallbacks()
        notice = OutboxEmail.objects.get(donation=d, kind="category_fallback").body
        self.assertIn("for your donation of $10.00, so after 12 hours", notice)
        self.assertIn("لم تختر فئة لتبرعك بمبلغ ١٠٫٠٠ $، فوضعناه بعد ١٢ ساعة", notice)
        for email in (body, renewed, notice):
            self.assertNotIn("10.00 USD", email)
        gbp = Campaign.objects.create(fund=self.fund, title_ar="ح", title_en="GBP", status=CampaignStatus.LIVE,
                                      currency="GBP")
        self.assertIn("donation of £1,025.50", self.thanks(self.give(amount=102_550, currency="GBP", campaign=gbp)))


class SettingsApiTests(ImpactBase):
    URL = "/api/v1/admin/fund/settings/"

    def test_defaults_and_validation(self):
        data = self.client.get(self.URL, **self.auth()).data
        self.assertEqual((data["fallback_hours"], data["estimated_rate_agorot"]), (12, 0))
        self.assertNotIn("fallback_days", data)
        self.assertFalse(any(f.name == "fallback_days" for f in FundSettings._meta.get_fields()))
        for field, bad in (("fallback_hours", 0), ("fallback_hours", 169), ("fallback_hours", "12"),
                           ("fallback_hours", True), ("estimated_rate_agorot", -1),
                           ("estimated_rate_agorot", 100_001), ("estimated_rate_agorot", 3.2)):
            with self.subTest(field=field, bad=bad):
                r = self.client.patch(self.URL, {field: bad}, format="json", **self.auth())
                self.assertEqual(r.status_code, 400)
        r = self.client.patch(self.URL, {"fallback_hours": 168, "estimated_rate_agorot": 320, "fallback_days": 3},
                              format="json", **self.auth())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["fallback_hours"], r.data["estimated_rate_agorot"]), (168, 320))
        self.assertNotIn("fallback_days", r.data)
        r = self.client.patch(self.URL, {"fallback_hours": 1, "estimated_rate_agorot": 100_000}, format="json",
                              **self.auth())
        self.assertEqual((r.data["fallback_hours"], r.data["estimated_rate_agorot"]), (1, 100_000))
        self.assertTrue(AuditEvent.objects.filter(action="fund_settings_changed", details__before__fallback_hours=168,
                                                  details__after__fallback_hours=1).exists())


class PrivacyTests(ImpactBase):
    def test_the_emails_carry_no_address_phone_or_last_name(self):
        self.programme([1], category="CLEANING")
        self.settings_row(estimated_rate_agorot=320)
        raw, signature = sign(with_data(id=7701, campaign=None, perk=None))
        self.client.post("/hooks/chuffed/", raw, content_type="application/json", HTTP_SIGNATURE=signature)
        d = Donation.objects.get(chuffed_donation_id="7701")
        self.age(d, 13 * HOUR)
        services.apply_fallbacks()
        emails = list(OutboxEmail.objects.filter(donation=d).values("subject", "body", "kind"))
        self.assertEqual(sorted(e["kind"] for e in emails), ["category_fallback", "donation_thanks"])
        stored = json.dumps(emails, ensure_ascii=False)
        self.assertIn("With today's numbers", stored)
        identity = CONFIRMED["data"]["identity"]
        for personal in (identity["last_name"], "Secret Street", "Springfield", "12345", "5551234567", "+1555"):
            self.assertNotIn(personal, stored)


class WorkDaysWordingTests(ImpactBase):
    """Funded days: whole numbers without a decimal, fractions with one, and Arabic number agreement in sentences."""

    def test_numbers(self):
        from fractions import Fraction
        for value, en, ar in [(1.0, "1", "١"), (Decimal("1.0"), "1", "١"), (1.5, "1.5", "١٫٥"), (0, "0", "٠"),
                              (Fraction(3, 2), "1.5", "١٫٥"), (Fraction(2, 3), "0.7", "٠٫٧"), (1.04, "1", "١"),
                              (1.05, "1.1", "١٫١"), (1250, "1,250", "١٢٥٠")]:
            with self.subTest(value=value):
                self.assertEqual((services.days_number_en(value), services.days_number_ar(value)), (en, ar))

    def test_sentences(self):
        cases = [(1, "1 work day", "يوم عمل واحد", "يوم عمل واحد"),
                 (Decimal("2.0"), "2 work days", "يوما عمل", "يومي عمل"),
                 (3, "3 work days", "٣ أيام عمل", "٣ أيام عمل"),
                 (10, "10 work days", "١٠ أيام عمل", "١٠ أيام عمل"),
                 (11, "11 work days", "١١ يوم عمل", "١١ يوم عمل"),
                 (100, "100 work days", "١٠٠ يوم عمل", "١٠٠ يوم عمل"),
                 (103, "103 work days", "١٠٣ أيام عمل", "١٠٣ أيام عمل"),
                 (1.5, "1.5 work days", "١٫٥ يوم عمل", "١٫٥ يوم عمل"),
                 (0.5, "0.5 work days", "٠٫٥ يوم عمل", "٠٫٥ يوم عمل")]
        for value, en, ar, oblique in cases:
            with self.subTest(value=value):
                self.assertEqual(services.work_days_en(value), en)
                self.assertEqual(services.work_days_ar(value), ar)
                self.assertEqual(services.work_days_ar(value, oblique=True), oblique)

    def test_the_email_impact_line_with_whole_days(self):
        self.programme([1], support=2000, category="CLEANING")
        self.settings_row(estimated_rate_agorot=400)
        one = self.give(amount=500, converted=500, category="CLEANING")  # 2000 ÷ 2000 = 1
        body = self.thanks(one)
        self.assertIn("covers the fund's share of about 1 work day in Cleaning.", body)
        self.assertIn("حصة الصندوق من نحو يوم عمل واحد في قطاع «تنظيف».", body)
        two = self.give(amount=1000, converted=1000, category="CLEANING")  # 4000 ÷ 2000 = 2
        body = self.thanks(two)
        self.assertIn("about 2 work days in Cleaning.", body)
        self.assertIn("من نحو يومي عمل في قطاع «تنظيف».", body)
        self.assertNotIn("2.0", body)
