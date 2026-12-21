"""«صندوق وَثْب» in the admin web panel: each page, each action through the API's own functions (the same audit
event), the question with the amount and the name before money moves, the one-time token, the weekly check tied to
its preview (a changed preview, a forged one and a run that would differ are all refused, and nothing is kept), no
lazy fund run on opening a page, and no demo simulation."""
import datetime
from unittest import mock

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from fund import chuffed, services, weekly
from fund.models import (
    Campaign, CampaignStatus, CheckTrigger, Donation, EntryKind, OutboxEmail, OutboxStatus, ProgrammeWeek,
    TransferBatch, WeeklyCheck,
)
from notifications.models import Notification
from programmes import services as programme_services
from programmes.models import FundingPath, Institution, InstitutionKind, Programme
from programmes.tests.helpers import make_business, saturday_on_or_before

FIELDS = ("actor_id", "action", "model_name", "object_id", "details")
TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
PAST = saturday_on_or_before(TODAY) - 21 * DAY
EMAIL_ON = override_settings(EMAIL_SENDING_ENABLED=True, EMAIL_HOST="smtp.example.org",
                             DEFAULT_FROM_EMAIL="fund@example.org", EMAIL_USE_SSL=False, EMAIL_USE_TLS=True,
                             EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")


class FundBase(PanelBase):
    n = 0

    def setUp(self):
        super().setUp()
        self.sign_in()
        self.fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        self.campaign = Campaign.objects.create(fund=self.fund, title_ar="حملة الشتاء", title_en="Winter",
                                                status=CampaignStatus.LIVE, currency="USD")
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def donation(self, amount=5000, converted=5000, email="mary@example.com", first_name="Mary", campaign=None):
        FundBase.n += 1
        parsed = chuffed.Parsed(donation_id=f"w-{FundBase.n}", campaign_id="", amount=amount, currency="USD",
                                converted_amount=converted, donated_at=timezone.now(), email=email,
                                first_name=first_name, category="")
        return chuffed.record(parsed, campaign or self.campaign, "CSV")[0]

    def fund_programme(self, capacity=3, name="برنامج البناء"):
        p = Programme.objects.create(
            institution=self.fund, name=name, start_date=PAST - 14 * DAY, end_date=PAST + 120 * DAY,
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=10_000_000,
            category="CONSTRUCTION", funding_path=FundingPath.FUND, operating_days_per_week=6, share_payment_method="x")
        FundBase.n += 1
        _, b = make_business(f"+97059988{FundBase.n:04d}", name=f"ورشة {FundBase.n}", is_test=True)
        b.capacity, b.category = capacity, "CONSTRUCTION"
        b.save(update_fields=["capacity", "category"])
        programme_services.add_business(p, b, PAST - 14 * DAY)
        return p

    def events(self, action):
        return list(AuditEvent.objects.filter(action=action).order_by("timestamp").values(*FIELDS))

    def assertSame(self, action, ignore=()):
        """The panel's event (first) and the app's (second) for one action: the same fields."""
        web, app = self.events(action)[-2:]
        for event in (web, app):
            event.pop("object_id") if "object_id" in ignore else None
            for key in ignore:
                event["details"].pop(key, None)
        self.assertEqual(web, app)

    def ask(self, url, **body):
        r = self.client.post(url, body)
        self.assertEqual(r.status_code, 200, getattr(r, "context", None) and r.context.get("error"))
        self.assertIsNotNone(r.context["ask"], r.context.get("error"))
        return r, r.context["ask"]

    def confirm(self, url, ask, **extra):
        body = {"action": ask["action"], "confirm": "1", "token": ask["token"], **ask.get("fields", {}),
                **ask.get("multi", {}), **extra}
        return self.client.post(url, body)


class PagesReadOnlyTests(FundBase):
    PAGES = ["/ops/fund/campaigns/", "/ops/fund/donations/", "/ops/fund/donations/direct/", "/ops/fund/transfers/",
             "/ops/fund/pools/", "/ops/fund/check/", "/ops/fund/outbox/", "/ops/fund/settings/",
             "/ops/fund/donations/import/"]

    def test_every_page_opens_audited_and_runs_nothing_lazily(self):
        self.donation()
        with mock.patch("fund.weekly.lazy") as lazy, mock.patch("fund.services.apply_fallbacks") as fallbacks:
            for path in self.PAGES:
                r = self.client.get(path)
                self.assertEqual(r.status_code, 200, path)
                self.assertContains(r, 'aria-current="page"')  # «صندوق وَثْب» in the nav
        lazy.assert_not_called()
        fallbacks.assert_not_called()
        self.assertFalse(WeeklyCheck.objects.exists())
        pages = set(AuditEvent.objects.filter(action="admin_web_view").values_list("object_id", flat=True))
        self.assertTrue({"fund_campaigns", "fund_donations", "fund_check", "fund_outbox", "import"} <= pages)
        self.assertEqual(self.client.get("/ops/fund/")["Location"], "/ops/fund/campaigns/")

    def test_no_demo_simulation_anywhere(self):
        for path in ("/ops/fund/demo/simulate-donation/", "/ops/fund/simulate/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        for path in self.PAGES:
            body = self.client.get(path).content.decode()
            for word in ("simulate", "محاكاة", "تجريبي للتبرع", "week_start"):
                self.assertNotIn(word, body, path)


class CampaignTests(FundBase):
    def test_list_and_status_as_the_app(self):
        self.donation(converted=4000)
        r = self.client.get("/ops/fund/campaigns/")
        self.assertContains(r, "حملة الشتاء")
        self.assertContains(r, "40.00 USD")
        r = self.client.post("/ops/fund/campaigns/", {"campaign": self.campaign.pk, "status": "CLOSED"})
        self.assertEqual(Campaign.objects.get(pk=self.campaign.pk).status, "CLOSED")
        self.assertContains(self.client.get(r["Location"]), "صارت حالة «حملة الشتاء»: مغلقة.")
        Campaign.objects.filter(pk=self.campaign.pk).update(status="LIVE")
        self.api.post(f"/api/v1/admin/fund/campaigns/{self.campaign.pk}/status/", {"status": "CLOSED"}, format="json")
        self.assertSame("fund_campaign_status")
        self.client.post("/ops/fund/campaigns/", {"campaign": self.campaign.pk, "status": "GONE"})
        self.assertEqual(Campaign.objects.get(pk=self.campaign.pk).status, "CLOSED")


class DonationTests(FundBase):
    def test_list_search_filters_and_pages(self):
        for n in range(27):
            self.donation(email=f"d{n}@example.com", first_name="")
        self.donation(email="omar@example.com", first_name="Omar")
        r = self.client.get("/ops/fund/donations/")
        self.assertEqual(len(r.context["rows"]), 25)
        self.assertIsNotNone(r.context["next_url"])
        self.assertEqual([x["donor"] for x in self.client.get("/ops/fund/donations/?q=omar").context["rows"]], ["Omar"])
        self.assertEqual(len(self.client.get("/ops/fund/donations/?state=in_transit").context["rows"]), 25)
        self.assertEqual(self.client.get("/ops/fund/donations/?state=received").context["rows"], [])
        self.assertEqual(self.client.get("/ops/fund/donations/?q=d3@example.com").context["rows"][0]["donor"],
                         "d3@example.com")  # no first name: the email, as the app

    def test_a_donation_shows_what_the_app_shows(self):
        d = self.donation()
        d.donor.language = "ar"
        d.donor.save()
        r = self.client.get(f"/ops/fund/donations/{d.pk}/")
        for shown in ("Mary", "mary@example.com", "50.00 USD", "في الطريق", "حملة الشتاء"):
            self.assertContains(r, shown)
        labels = [label for label, _ in r.context["fields"]]
        self.assertNotIn("اللغة", labels)

    def test_the_category_asks_with_the_name_and_amount_then_once(self):
        d = self.donation()
        url = f"/ops/fund/donations/{d.pk}/"
        r, ask = self.ask(url, action="category", category="CONSTRUCTION")
        self.assertIn("وضع تبرع Mary (50.00 USD) في فئة", ask["question"])
        self.assertEqual(Donation.objects.get(pk=d.pk).category, "")
        r = self.confirm(url, ask)
        self.assertEqual(Donation.objects.get(pk=d.pk).category, "CONSTRUCTION")
        self.assertEqual(self.confirm(url, ask)["Location"], url)  # the same token again: nothing
        self.assertEqual(AuditEvent.objects.filter(action="fund_category_set").count(), 1)
        other = self.donation()
        self.api.post(f"/api/v1/admin/fund/donations/{other.pk}/category/", {"category": "CONSTRUCTION"}, format="json")
        self.assertSame("fund_category_set", ignore=("object_id",))

    def test_a_new_reference_code(self):
        d = self.donation()
        url = f"/ops/fund/donations/{d.pk}/"
        before = OutboxEmail.objects.count()
        r, ask = self.ask(url, action="reference")
        self.assertIn("إصدار رقم مرجعي جديد لتبرع Mary (50.00 USD)؟", ask["question"])
        self.confirm(url, ask)
        self.assertEqual(OutboxEmail.objects.count(), before + 1)
        self.api.post(f"/api/v1/admin/fund/donations/{d.pk}/new-reference/")
        web, app = self.events("fund_reference_issued")[-2:]
        self.assertEqual(web, app)


class DirectDonationTests(FundBase):
    URL = "/ops/fund/donations/direct/"

    def setUp(self):
        super().setUp()
        self.fund_programme()

    def form(self, **extra):
        return {"ils_received": "1,250.50", "received_on": TODAY.isoformat(), "email": "ada@example.com",
                "first_name": "Ada", "category": "CONSTRUCTION", "wallet_reference": "JP-1", "fee": "10", **extra}

    def test_asks_with_the_amount_and_name_then_records_once(self):
        r, ask = self.ask(self.URL, **self.form())
        self.assertIn("١٬٢٥٠٫٥٠ ₪ من Ada", ask["question"])
        self.assertFalse(Donation.objects.exists())
        r = self.confirm(self.URL, ask)
        d = Donation.objects.get()
        self.assertEqual(r["Location"], f"/ops/fund/donations/{d.pk}/")
        self.assertEqual((d.ils_received, d.direct_fee, d.category, d.source), (125050, 1000, "CONSTRUCTION", "DIRECT"))
        self.confirm(self.URL, ask)  # a refresh
        self.assertEqual(Donation.objects.count(), 1)
        self.api.post("/api/v1/admin/fund/donations/direct/", {
            "ils_received": 125050, "received_on": TODAY.isoformat(), "email": "ada@example.com", "first_name": "Ada",
            "category": "CONSTRUCTION", "wallet_reference": "JP-2", "fee": 1000}, format="json")
        self.assertSame("fund_direct_donation_recorded", ignore=("object_id",))

    def test_a_confirmation_for_other_values_records_nothing(self):
        r, ask = self.ask(self.URL, **self.form())
        self.confirm(self.URL, ask, ils_received="9999")
        self.assertFalse(Donation.objects.exists())

    def test_what_the_server_refuses_says_why(self):
        self.assertContains(self.client.post(self.URL, self.form(ils_received="abc")), "اكتب المبلغ الواصل بالشيكل",
                            status_code=400)
        r, ask = self.ask(self.URL, **self.form(received_on=(TODAY + DAY).isoformat()))
        self.assertContains(self.confirm(self.URL, ask), "تاريخ الوصول لا يكون في المستقبل", status_code=400)

    def test_reverse_asks_with_the_amount_and_name(self):
        r, ask = self.ask(self.URL, **self.form())
        self.confirm(self.URL, ask)
        d = Donation.objects.get()
        url = f"/ops/fund/donations/{d.pk}/"
        self.assertContains(self.client.post(url, {"action": "reverse", "reason": ""}), "اكتب سبب الإلغاء",
                            status_code=400)
        r, ask = self.ask(url, action="reverse", reason="سُجّل مرتين")
        self.assertIn("إلغاء تبرع Ada المباشر (١٬٢٥٠٫٥٠ ₪) بقيد عكسي؟ السبب: سُجّل مرتين", ask["question"])
        self.assertIsNone(Donation.objects.get(pk=d.pk).reversed_at)
        self.confirm(url, ask)
        self.assertIsNotNone(Donation.objects.get(pk=d.pk).reversed_at)
        self.assertEqual(services.balance("CONSTRUCTION"), 0)
        self.assertEqual(AuditEvent.objects.get(action="fund_direct_donation_reversed").details["reason"], "سُجّل مرتين")


class TransferTests(FundBase):
    URL = "/ops/fund/transfers/"

    def test_asks_with_the_amount_then_records_as_the_api(self):
        a, b = self.donation(converted=3000), self.donation(converted=1000)
        r, ask = self.ask(self.URL, ils_received="400", received_on=TODAY.isoformat(), bank_reference="BANK-9",
                          donation=[a.pk, b.pk])
        self.assertIn("تسجيل تحويل ٤٠٠ ₪ (الحوالة BANK-9) لـ ٢ تبرعًا من: حملة الشتاء؟", ask["question"])
        self.assertFalse(TransferBatch.objects.exists())
        self.confirm(self.URL, ask)
        batch = TransferBatch.objects.get()
        self.assertEqual((batch.ils_received, batch.bank_reference), (40000, "BANK-9"))
        self.assertEqual(sorted(Donation.objects.values_list("ils_received", flat=True)), [10000, 30000])
        self.confirm(self.URL, ask)
        self.assertEqual(TransferBatch.objects.count(), 1)
        c = self.donation(converted=1000)
        self.api.post("/api/v1/admin/fund/transfers/", {"received_on": TODAY.isoformat(), "ils_received": 40000,
                                                        "bank_reference": "BANK-9", "donation_ids": [c.pk]},
                      format="json")
        self.assertSame("fund_transfer_recorded", ignore=("object_id", "donations"))

    def test_other_donations_than_asked_record_nothing(self):
        a, b = self.donation(), self.donation()
        r, ask = self.ask(self.URL, ils_received="400", received_on=TODAY.isoformat(), bank_reference="B",
                          donation=[a.pk])
        self.confirm(self.URL, ask, donation=[a.pk, b.pk])
        self.assertFalse(TransferBatch.objects.exists())

    def test_every_donation_in_transit(self):
        self.donation(), self.donation()
        r, ask = self.ask(self.URL, ils_received="10", received_on=TODAY.isoformat(), bank_reference="B",
                          all_in_transit="1")
        self.assertEqual(len(ask["multi"]["donation"]), 2)
        self.confirm(self.URL, ask)
        self.assertEqual(TransferBatch.objects.get().donations.count(), 2)


class PoolsTests(FundBase):
    def test_the_balances(self):
        services.append_entry("CONSTRUCTION", EntryKind.CREDIT, 25000, note="test")
        self.donation()
        r = self.client.get("/ops/fund/pools/")
        self.assertContains(r, "٢٥٠ ₪")
        self.assertContains(r, "50.00 USD")  # in transit


class CheckTests(FundBase):
    URL = "/ops/fund/check/"

    def setUp(self):
        super().setUp()
        self.programme = self.fund_programme(capacity=3, name="برنامج البناء")
        self.quorum = weekly.quorum(self.programme, weekly.due_check())[0]
        services.append_entry("CONSTRUCTION", EntryKind.CREDIT, self.quorum + 500, note="test")

    def seen(self):
        r = self.client.get(self.URL)
        self.assertTrue(r.context["preview"]["can_run"])
        return r.context["preview"]["fingerprint"]

    def test_preview_then_run_as_seen(self):
        r = self.client.get(self.URL)
        self.assertContains(r, "برنامج البناء")
        self.assertContains(r, "يُفعَّل")
        r, ask = self.ask(self.URL, action="run", fingerprint=self.seen())
        self.assertIn("برنامج البناء", ask["question"])
        self.assertIn(r.context["fmt"].money(self.quorum), ask["question"])
        self.assertFalse(WeeklyCheck.objects.exists())
        r = self.confirm(self.URL, ask)
        self.assertEqual(r["Location"], self.URL)
        check = WeeklyCheck.objects.get()
        self.assertEqual((check.trigger, ProgrammeWeek.objects.get().programme), (CheckTrigger.ADMIN, self.programme))
        event = AuditEvent.objects.get(action="fund_check_run")
        self.assertEqual((event.actor, event.details["trigger"]), (self.admin, "ADMIN"))
        self.assertEqual(self.confirm(self.URL, ask).status_code, 409)  # ran: not due any more
        self.assertEqual(WeeklyCheck.objects.count(), 1)

    def test_a_preview_that_changed_cannot_run(self):
        seen = self.seen()
        services.append_entry("CONSTRUCTION", EntryKind.CREDIT, 100, note="arrived meanwhile")
        r = self.client.post(self.URL, {"action": "run", "fingerprint": seen})
        self.assertContains(r, "تغيّرت المعاينة", status_code=409)
        self.assertIsNone(r.context["ask"])
        self.assertFalse(WeeklyCheck.objects.exists())

    def test_a_change_after_the_question_cannot_run_either(self):
        r, ask = self.ask(self.URL, action="run", fingerprint=self.seen())
        services.append_entry("CONSTRUCTION", EntryKind.CREDIT, 100, note="arrived meanwhile")
        self.assertEqual(self.confirm(self.URL, ask).status_code, 409)
        self.assertFalse(WeeklyCheck.objects.exists())

    def test_a_forged_preview_or_token_cannot_run(self):
        self.assertEqual(self.client.post(self.URL, {"action": "run", "fingerprint": "0" * 64}).status_code, 409)
        r, ask = self.ask(self.URL, action="run", fingerprint=self.seen())
        self.client.post(self.URL, {"action": "run", "confirm": "1", "token": "made-up", "fingerprint": ask["fields"]
                                    ["fingerprint"]})
        self.assertFalse(WeeklyCheck.objects.exists())

    def test_a_run_that_differs_from_its_preview_is_undone(self):
        r, ask = self.ask(self.URL, action="run", fingerprint=self.seen())

        def money_arrives_during_the_run(*args, **kwargs):  # settle_due runs inside run_check, before the selection
            services.append_entry("CONSTRUCTION", EntryKind.CREDIT, 7, note="during the run")

        with mock.patch("fund.weekly.settle_due", side_effect=money_arrives_during_the_run), \
                self.captureOnCommitCallbacks(execute=True) as callbacks:
            r = self.confirm(self.URL, ask)
        self.assertContains(r, "لم يطابق ما كان سيجري المعاينة", status_code=409)
        self.assertFalse(WeeklyCheck.objects.exists())
        self.assertFalse(ProgrammeWeek.objects.exists())
        self.assertFalse(AuditEvent.objects.filter(action__in=["fund_check_run", "fund_week_activated"]).exists())
        self.assertEqual(services.balance("CONSTRUCTION"), self.quorum + 500)  # the entry inside was undone too
        self.assertFalse(Notification.objects.filter(notification_type="FUND_WEEK_ACTIVATED").exists())
        self.assertEqual(callbacks, [])  # no push left to send

    def test_not_due(self):
        WeeklyCheck.objects.create(target_week=weekly.check_moment()[1], trigger=CheckTrigger.SCHEDULE)
        r = self.client.get(self.URL)
        self.assertFalse(r.context["preview"]["can_run"])
        r = self.client.post(self.URL, {"action": "run", "fingerprint": r.context["preview"]["fingerprint"]})
        self.assertContains(r, "لم يحن موعد الفحص", status_code=409)


class OutboxTests(FundBase):
    def test_queued_failed_resend_and_test(self):
        d = self.donation()
        queued = OutboxEmail.objects.filter(donation=d).first()
        failed = OutboxEmail.objects.create(to_email="x@example.com", subject="s", body="b", kind="donation_thanks",
                                            status=OutboxStatus.FAILED, last_error="boom")
        r = self.client.get("/ops/fund/outbox/")
        self.assertContains(r, "EMAIL_SENDING_ENABLED")  # not sending, and why
        self.assertContains(r, queued.subject)
        self.assertEqual([e["pk"] for e in self.client.get("/ops/fund/outbox/?status=FAILED").context["emails"]],
                         [failed.pk])
        r = self.client.post("/ops/fund/outbox/", {"action": "resend", "email": failed.pk})
        self.assertContains(self.client.get(r["Location"]), "EMAIL_SENDING_ENABLED")
        with EMAIL_ON:
            self.client.post("/ops/fund/outbox/", {"action": "resend", "email": failed.pk})
            self.assertEqual(OutboxEmail.objects.get(pk=failed.pk).status, OutboxStatus.SENT)
            r = self.client.post("/ops/fund/outbox/", {"action": "test", "to": "admin@example.org"})
            self.assertTrue(r.context["test_result"]["ok"])
        self.assertContains(self.client.post("/ops/fund/outbox/", {"action": "test", "to": "nope"}),
                            "اكتب عنوان بريد صحيحًا", status_code=400)
        event = AuditEvent.objects.get(action="fund_test_email")
        self.assertEqual(event.details, {"ok": True})
        self.assertNotIn("admin@example.org", str(list(AuditEvent.objects.values_list("details", flat=True))))
        self.assertTrue(AuditEvent.objects.filter(action="fund_email_resent", object_id=str(failed.pk)).exists())
        sent = self.client.post("/ops/fund/outbox/", {"action": "resend", "email": failed.pk})  # sent: not again
        self.assertContains(self.client.get(sent["Location"]), "تُعاد فقط رسالة تعذّر إرسالها")


class SettingsTests(FundBase):
    URL = "/ops/fund/settings/"

    def test_asks_with_before_and_after_then_saves_as_the_api(self):
        r, ask = self.ask(self.URL, fee_percent="7", fallback_hours="48", estimated_rate_agorot="370")
        self.assertIn("٧", ask["question"])
        self.assertEqual(services.fund_settings().fee_percent, 0)
        self.confirm(self.URL, ask)
        self.assertEqual(services.fund_settings().fee_percent, 7)
        s = services.fund_settings()
        s.fee_percent, s.fallback_hours, s.estimated_rate_agorot = 0, 12, 0  # as before the panel's change
        s.save()
        self.api.patch("/api/v1/admin/fund/settings/", {"fee_percent": 7, "fallback_hours": 48,
                                                       "estimated_rate_agorot": 370}, format="json")
        self.assertSame("fund_settings_changed")

    def test_out_of_range_saves_nothing(self):
        r = self.client.post(self.URL, {"fee_percent": "80", "fallback_hours": "48", "estimated_rate_agorot": "370"})
        self.assertContains(r, "من ٠ إلى ٥٠", status_code=400)
        self.assertFalse(AuditEvent.objects.filter(action="fund_settings_changed").exists())
