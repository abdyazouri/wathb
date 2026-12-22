"""The admin API's campaign creation, pinned before its rules moved into fund.campaigns: the same answers, the same
Arabic messages, the same audit event. One rule is new on both surfaces: a Chuffed campaign id another campaign
already has is refused."""
from audit.models import AuditEvent
from fund.models import Campaign
from fund.tests.test_fund import FundTestBase
from programmes.models import Institution

URL = "/api/v1/admin/fund/campaigns/"
REQUIRED = "العنوانان بالعربية والإنجليزية، والنوع، والعملة (٣ أحرف) مطلوبة."


class CampaignApiTests(FundTestBase):
    def create(self, **data):
        return self.client.post(URL, {"title_ar": "حملة الربيع", "title_en": "Spring", **data}, format="json",
                                **self.auth())

    def test_created_with_defaults_and_audited(self):
        r = self.create(currency="gbp", display_target=500000, kind="MAIN", chuffed_url="https://chuffed.org/x",
                        start_date="2027-01-01", end_date="2027-03-01")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["currency"], r.data["kind"], r.data["status"], r.data["display_target"]["amount"]),
                         ("GBP", "MAIN", "DRAFT", 500000))
        event = AuditEvent.objects.get(action="fund_campaign_created")
        self.assertEqual((event.details["currency"], event.details["kind"]), ("GBP", "MAIN"))
        r = self.create()
        self.assertEqual((r.status_code, r.data["currency"], r.data["kind"]), (201, "USD", "PILOT"))

    def test_the_same_refusals_as_before(self):
        for data, detail in (({"title_ar": ""}, REQUIRED), ({"currency": "DOLLAR"}, REQUIRED),
                             ({"kind": "OTHER"}, REQUIRED), ({"display_target": -1}, REQUIRED),
                             ({"display_target": "10"}, REQUIRED), ({"start_date": "1/1/2027"}, "التواريخ بصيغة YYYY-MM-DD.")):
            r = self.create(**data)
            self.assertEqual((r.status_code, r.data["detail"]), (400, detail), data)
        r = self.create(start_date="2027-03-01", end_date="2027-01-01")
        self.assertEqual((r.status_code, r.data["detail"]), (400, "تحقق من البيانات."))
        self.assertIn("end_date", r.data["errors"])
        r = self.create(chuffed_url="not a url")
        self.assertIn("chuffed_url", r.data["errors"])
        self.assertEqual(Campaign.objects.count(), 1)  # only the fixture's

    def test_no_fund(self):
        Campaign.objects.all().delete()
        Institution.objects.all().delete()
        r = self.create()
        self.assertEqual((r.status_code, r.data["detail"]), (400, "أنشئ مؤسسة من نوع «صندوق وَثْب» أولًا."))

    def test_an_id_another_campaign_has_is_refused(self):
        r = self.create(chuffed_campaign_id="c-123")  # the fixture campaign's
        self.assertEqual(r.status_code, 400)
        self.assertIn("chuffed_campaign_id", r.data["errors"])
