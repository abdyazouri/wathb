"""With PLACEMENTS_ENABLED off (the default, and production): no new field in any existing response, no new endpoint,
no new page, no new form field. Section 3 of docs/PLACEMENTS.md."""
from django.test import TestCase, override_settings
from django.urls import reverse

from adminweb.tests.helpers import PanelBase
from placements.tests.helpers import ON, api, list_worker, make_admin, make_member, make_programme, make_worker
from programmes.tests.helpers import HASH_KEY

NEW_CONFIG_KEYS = {"placements_enabled"}
NEW_RULES_KEYS = {"placements"}


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SettingOffApiTests(TestCase):

    def setUp(self):
        self.worker = make_worker("+970599700001")
        self.admin = make_admin()
        self.programme = make_programme()

    def test_app_config_and_rules_carry_no_new_key(self):
        config = self.client.get("/api/v1/app/config/").json()
        rules = self.client.get("/api/v1/app/rules/").json()
        self.assertFalse(NEW_CONFIG_KEYS & set(config))
        self.assertFalse(NEW_RULES_KEYS & set(rules))
        self.assertNotIn("speciality", rules["lists"])

    def test_turning_it_on_adds_only_the_new_keys(self):
        before = self.client.get("/api/v1/app/config/").json()
        rules_before = self.client.get("/api/v1/app/rules/").json()
        with ON:
            after = self.client.get("/api/v1/app/config/").json()
            rules_after = self.client.get("/api/v1/app/rules/").json()
        self.assertEqual(set(after) - set(before), NEW_CONFIG_KEYS)
        self.assertEqual({k: v for k, v in after.items() if k not in NEW_CONFIG_KEYS}, before)
        self.assertEqual(set(rules_after) - set(rules_before), NEW_RULES_KEYS)
        self.assertEqual({k: v for k, v in rules_after.items() if k not in NEW_RULES_KEYS}, rules_before)

    def test_admin_programme_json_is_unchanged(self):
        data = api(self.admin).get(f"/api/v1/admin/programmes/{self.programme.pk}/").json()
        self.assertNotIn("placements", data)
        self.assertNotIn("kind", data)
        with ON:
            self.assertEqual(api(self.admin).get(f"/api/v1/admin/programmes/{self.programme.pk}/").json()["placements"]["kind"],
                             "DAILY")

    def test_worker_profile_is_unchanged_and_the_new_endpoints_do_not_exist(self):
        profile = api(self.worker).get("/api/v1/workers/profile/").json()
        self.assertEqual(set(profile), {"id", "phone", "email", "is_verified", "full_name", "location_city",
                                        "location_region", "skills", "experience_summary", "is_available"})
        for url in ("/api/v1/workers/qualification/", "/api/v1/workers/qualification/consents/",
                    "/api/v1/workers/qualification/document/", "/api/v1/placements/specialities/"):
            self.assertEqual(api(self.worker).get(url).status_code, 404, url)
            self.assertEqual(api(self.worker).post(url, {}).status_code, 404, url)
        self.assertEqual(api(self.admin).get("/api/v1/admin/specialities/").status_code, 404)

    def test_the_admin_api_refuses_a_placement_kind_and_ignores_the_fields(self):
        body = {"name": "تشغيل", "institution": self.programme.institution_id, "category": "OTHER",
                "start_date": "2027-03-01", "end_date": "2027-05-31", "reference_daily_wage": 5000,
                "support_per_day": 2500, "support_budget": 500000, "eligibility": "LIST", "kind": "PLACEMENT"}
        r = api(self.admin).post("/api/v1/admin/programmes/", body, format="json")
        self.assertEqual(r.status_code, 400, r.content[:300])


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SettingOffPortalAndPanelTests(PanelBase):

    def setUp(self):
        super().setUp()
        self.programme = make_programme()
        self.member = make_member(self.programme)
        self.worker = make_worker("+970599700002")
        self.eligible = list_worker(self.programme, self.worker)

    def test_portal_pages_do_not_exist(self):
        from placements.tests.helpers import sign_in_member
        sign_in_member(self.client, self.member)
        self.assertEqual(self.client.get(reverse("programmes:candidates")).status_code, 404)
        self.assertEqual(self.client.get(reverse("programmes:qualification", args=[self.eligible.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("programmes:qualification-document", args=[self.eligible.pk])).status_code, 404)
        workers = self.client.get(reverse("programmes:workers")).content.decode()
        self.assertNotIn("qualification", workers)
        settings_page = self.client.get(reverse("programmes:settings")).content.decode()
        self.assertNotIn("نوع البرنامج", settings_page)
        businesses = self.client.get(reverse("programmes:businesses")).content.decode()
        self.assertNotIn("نوع الجهة المستضيفة", businesses)

    def test_admin_forms_show_no_new_field(self):
        self.sign_in()
        form = self.client.get("/ops/programmes/new/").content.decode()
        self.assertNotIn('name="kind"', form)
        self.assertNotIn("pay_grace_days", form)
        from programmes.tests.helpers import make_business
        _, bp = make_business("+970599700003")
        page = self.client.get(f"/ops/people/businesses/{bp.pk}/").content.decode()
        self.assertNotIn('name="host_kind"', page)
        r = self.client.post(f"/ops/people/businesses/{bp.pk}/", {"action": "host_kind", "host_kind": "COMPANY"})
        self.assertEqual(r.status_code, 404)
        bp.refresh_from_db()
        self.assertEqual(bp.host_kind, "PRIVATE_BUSINESS")
        worker_page = self.client.get(f"/ops/people/workers/{self.worker.worker_profile.pk}/").content.decode()
        self.assertNotIn('id="qualification"', worker_page)
