"""Creating and editing campaigns in the admin web panel (fund.campaigns, the API's rules): the target typed in
whole currency units and kept in minor units, exactly; the currency and the Chuffed id read-only once there is a
donation, each saying why; a Chuffed id another campaign has refused; the warning before leaving two LIVE campaigns
with no Chuffed id (on save and on a status change); a stale form changes nothing; audit with old and new values."""
from django.utils import timezone

from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from fund import campaigns as svc
from fund import chuffed
from fund.models import Campaign, CampaignStatus
from programmes.models import Institution

NEW = "/ops/fund/campaigns/new/"
LIST = "/ops/fund/campaigns/"


class Base(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.fund = Institution.objects.create(name="Wathb Fund", kind="WATHB_FUND")

    def campaign(self, **extra):
        fields = dict(fund=self.fund, title_ar="حملة", title_en="Campaign", currency="USD")
        return Campaign.objects.create(**{**fields, **extra})

    def donate(self, campaign, n=1):
        chuffed.record(chuffed.Parsed(donation_id=f"d-{campaign.pk}-{n}", campaign_id="", amount=1000,
                                      currency=campaign.currency, converted_amount=1000, donated_at=timezone.now(),
                                      email="donor@example.org", first_name="Dana", category=""), campaign, "CSV")

    def edit_url(self, campaign):
        return f"/ops/fund/campaigns/{campaign.pk}/edit/"

    def page_values(self, campaign):
        r = self.client.get(self.edit_url(campaign))
        return {f["name"]: f["value"] for f in r.context["fields"]} | {"stamp": r.context["stamp"], "action": "save"}

    def save(self, campaign, **changes):
        return self.client.post(self.edit_url(campaign), {**self.page_values(campaign), **changes})

    def form(self, **extra):
        return {"action": "save", "title_ar": "حملة الربيع", "title_en": "Spring", "kind": "PILOT", "currency": "usd",
                "display_target": "2500.5", **extra}

    def event(self, action):
        return AuditEvent.objects.filter(action=action).order_by("-timestamp").first()


class CreateAndEditTests(Base):
    def test_create_in_whole_units_as_a_draft_audited(self):
        r = self.client.post(NEW, self.form(chuffed_campaign_id="c-9", start_date="2027-01-01", end_date="2027-02-01"))
        self.assertEqual(r["Location"], LIST)
        c = Campaign.objects.get(title_en="Spring")
        self.assertEqual((c.currency, c.display_target, c.status, c.chuffed_campaign_id), ("USD", 250050, "DRAFT", "c-9"))
        changes = self.event("fund_campaign_created").details["changes"]
        self.assertEqual((changes["title_en"], changes["display_target"]), (["", "Spring"], ["", "250050"]))

    def test_edit_a_typo_audited_with_old_and_new(self):
        c = self.campaign(title_en="Sprnig")
        r = self.save(c, title_en="Spring")
        self.assertEqual(r["Location"], LIST)
        self.assertEqual(Campaign.objects.get(pk=c.pk).title_en, "Spring")
        self.assertEqual(self.event("fund_campaign_updated").details["changes"], {"title_en": ["Sprnig", "Spring"]})

    def test_the_target_round_trip(self):
        for currency, typed, stored in (("USD", "62.5", 6250), ("USD", "62.05", 6205), ("GBP", "2500", 250000),
                                        ("JPY", "2500", 2500)):
            self.client.post(NEW, self.form(currency=currency, display_target=typed, title_en=f"T {typed} {currency}"))
            c = Campaign.objects.get(title_en=f"T {typed} {currency}")
            self.assertEqual(c.display_target, stored, (currency, typed))
            self.assertEqual(self.page_values(c)["display_target"], typed, (currency, typed))
        for currency, typed in (("USD", "62.555"), ("USD", "1,250"), ("JPY", "2500.5"), ("USD", "-5")):
            r = self.client.post(NEW, self.form(currency=currency, display_target=typed, title_en="Bad"))
            self.assertEqual({f["name"] for f in r.context["fields"] if f["error"]}, {"display_target"}, typed)
            self.assertContains(r, typed, status_code=400)  # what was typed is kept
        self.assertFalse(Campaign.objects.filter(title_en="Bad").exists())

    def test_one_message_per_bad_field(self):
        r = self.client.post(NEW, self.form(title_ar="", currency="US", kind="X", end_date="soon"))
        self.assertEqual({f["name"] for f in r.context["fields"] if f["error"]}, {"title_ar", "currency", "kind", "end_date"})
        r = self.client.post(NEW, self.form(start_date="2027-03-01", end_date="2027-01-01"))
        self.assertEqual({f["name"] for f in r.context["fields"] if f["error"]}, {"end_date"})

    def test_a_stale_form_changes_nothing(self):
        c = self.campaign()
        values = self.page_values(c)
        Campaign.objects.filter(pk=c.pk).update(title_en="Changed elsewhere")
        r = self.client.post(self.edit_url(c), {**values, "title_en": "Mine"})
        self.assertContains(r, "تغيّر هذا السجل منذ فتحت الصفحة", status_code=400)
        self.assertEqual(Campaign.objects.get(pk=c.pk).title_en, "Changed elsewhere")


class LockTests(Base):
    def test_currency_and_id_open_before_a_donation(self):
        c = self.campaign(chuffed_campaign_id="c-1")
        self.assertFalse(any(f["locked"] for f in self.client.get(self.edit_url(c)).context["fields"]))
        self.save(c, currency="EUR", chuffed_campaign_id="c-2")
        c.refresh_from_db()
        self.assertEqual((c.currency, c.chuffed_campaign_id), ("EUR", "c-2"))

    def test_currency_and_id_locked_after_a_donation_each_saying_why(self):
        c = self.campaign(chuffed_campaign_id="c-1")
        self.donate(c)
        fields = {f["name"]: f for f in self.client.get(self.edit_url(c)).context["fields"]}
        self.assertTrue(fields["currency"]["locked"] and fields["chuffed_campaign_id"]["locked"])
        self.assertIn("حُوّلت إلى هذه العملة", fields["currency"]["why"])
        self.assertIn("يربط تبرعات الويب هوك", fields["chuffed_campaign_id"]["why"])
        self.save(c, currency="EUR", chuffed_campaign_id="c-2", title_en="Still editable")  # locked ones ignored
        c.refresh_from_db()
        self.assertEqual((c.currency, c.chuffed_campaign_id, c.title_en), ("USD", "c-1", "Still editable"))
        with self.assertRaises(svc.CampaignError) as caught:  # the shared rule refuses them too (the API's path)
            svc.update_campaign(c, {"currency": "EUR", "chuffed_campaign_id": "c-2"}, self.admin)
        self.assertEqual(caught.exception.codes, {"currency": "currency_locked", "chuffed_campaign_id": "id_locked"})

    def test_an_id_another_campaign_has_is_refused(self):
        self.campaign(chuffed_campaign_id="c-1")
        other = self.campaign(title_en="Other")
        r = self.save(other, chuffed_campaign_id="c-1")
        self.assertContains(r, "رقم حملة Chuffed هذا لحملة أخرى.", status_code=400)
        r = self.client.post(NEW, self.form(chuffed_campaign_id="c-1"))
        self.assertIn("chuffed_campaign_id", {f["name"] for f in r.context["fields"] if f["error"]})
        self.assertEqual(Campaign.objects.filter(chuffed_campaign_id="c-1").count(), 1)

    def test_a_campaign_already_sharing_an_id_can_still_be_edited(self):
        self.campaign(chuffed_campaign_id="c-1")
        twin = self.campaign(title_en="Twni", chuffed_campaign_id="c-1")  # shared before the rule existed
        self.assertEqual(self.save(twin, title_en="Twin")["Location"], LIST)
        self.assertEqual(Campaign.objects.get(pk=twin.pk).title_en, "Twin")


class TwoUnboundTests(Base):
    def setUp(self):
        super().setUp()
        self.live = self.campaign(title_en="Live", status=CampaignStatus.LIVE)  # LIVE, no Chuffed id

    def test_going_live_without_an_id_warns_then_saves_on_confirmation(self):
        draft = self.campaign(title_en="Draft")
        r = self.client.post(LIST, {"action": "status", "campaign": draft.pk, "status": "LIVE"})
        ask = r.context["ask"]
        self.assertIn("ستُرفض تبرعات", ask["question"])
        self.assertEqual(Campaign.objects.get(pk=draft.pk).status, "DRAFT")
        self.client.post(LIST, {"action": "status", "confirm": "1", "token": ask["token"], **ask["fields"]})
        self.assertEqual(Campaign.objects.get(pk=draft.pk).status, "LIVE")

    def test_going_live_with_an_id_or_alone_does_not_warn(self):
        bound = self.campaign(title_en="Bound", chuffed_campaign_id="c-5")
        r = self.client.post(LIST, {"action": "status", "campaign": bound.pk, "status": "LIVE"})
        self.assertEqual(r.status_code, 302)
        Campaign.objects.filter(pk=self.live.pk).update(status="CLOSED")
        lone = self.campaign(title_en="Lone")
        self.assertEqual(self.client.post(LIST, {"action": "status", "campaign": lone.pk, "status": "LIVE"}).status_code,
                         302)

    def test_clearing_the_id_of_a_live_campaign_warns_before_saving(self):
        bound = self.campaign(title_en="Bound", chuffed_campaign_id="c-5", status=CampaignStatus.LIVE)
        r = self.save(bound, chuffed_campaign_id="")
        self.assertIsNotNone(r.context["ask"])
        self.assertEqual(Campaign.objects.get(pk=bound.pk).chuffed_campaign_id, "c-5")
        ask = r.context["ask"]
        r = self.client.post(self.edit_url(bound), {"action": "save", "confirm": "1", "token": ask["token"],
                                                    **ask["fields"]})
        self.assertEqual(r["Location"], LIST)
        self.assertEqual(Campaign.objects.get(pk=bound.pk).chuffed_campaign_id, "")

    def test_the_webhook_rules_are_unchanged(self):
        self.campaign(title_en="Second", status=CampaignStatus.LIVE)
        parsed = chuffed.Parsed(donation_id="w-1", campaign_id="new-id", amount=1, currency="USD", converted_amount=1,
                                donated_at=timezone.now(), email="x@example.org", first_name="X", category="")
        self.assertIsNone(chuffed.webhook_campaign(parsed))  # two LIVE without an id: none is bound


class EnglishTests(Base):
    def test_both_pages_in_english(self):
        c = self.campaign(chuffed_campaign_id="c-1")
        self.donate(c)
        r = self.client.get(NEW + "?lang=en")
        self.assertContains(r, "New campaign")
        r = self.client.get(self.edit_url(c) + "?lang=en")
        self.assertContains(r, "The campaign has donations converted into this currency")
