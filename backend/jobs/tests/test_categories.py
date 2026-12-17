"""Sectors managed by the admin (jobs.Category, admin/categories/):
- the migration keeps every existing record's category (the eight current codes, their names);
- a stopped category is left out of every new choice (opportunities, programmes, a business's sector, donors,
  Chuffed's matching, the apps' lists) while old records keep showing it;
- a category in use is never deleted (stop it instead); OTHER is never stopped or deleted;
- the donor portal shows the English name; Chuffed matches each category's names and keywords;
- every add, edit, stop, reactivation and deletion is in the audit log."""
import datetime

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from audit.models import AuditEvent
from fund import chuffed
from fund import donor as D
from fund.tests.test_donor import DonorTestBase
from jobs import categories
from jobs.models import Category, JobListing
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_c5_cancel import make_business, make_job

DAY = datetime.timedelta(days=1)
URL = "/api/v1/admin/categories/"


class MigrationKeepsCategoriesTests(TransactionTestCase):
    """Records written before the table existed keep their codes, and each code has its category after it."""

    def test_existing_records_keep_their_category(self):
        executor = MigrationExecutor(connection)
        before = ("jobs", "0011_joblisting_programme")
        targets = [n for n in executor.loader.graph.leaf_nodes() if n[0] != "jobs"] + [before]
        executor.migrate([before])
        old = MigrationExecutor(connection).loader.project_state(targets).apps
        User_ = old.get_model("accounts", "User")
        Business = old.get_model("accounts", "BusinessProfile")
        Job = old.get_model("jobs", "JobListing")
        user = User_.objects.create(phone="+970599760001", role="BUSINESS")
        business = Business.objects.create(user=user, legal_name="م", contact_name="م", contact_phone="0599",
                                           category="FOOD")
        job = Job.objects.create(business=business, category="RETAIL", title="ف", description="د",
                                 location_address="ع", location_city="غزة", work_date=timezone.localdate(),
                                 start_time="08:00", end_time="14:00", num_workers_needed=1, wage_amount=5000,
                                 wage_currency="ILS", wage_basis="PER_DAY")
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
        self.assertEqual(JobListing.objects.get(pk=job.pk).category, "RETAIL")
        self.assertEqual(categories.label("RETAIL"), "محلات وبيع")
        self.assertEqual(categories.label("FOOD", "en"), "Food and kitchens")
        self.assertEqual(set(categories.codes()), {"LOADING", "CLEANING", "CONSTRUCTION", "AGRICULTURE", "DELIVERY",
                                                   "FOOD", "RETAIL", "OTHER"})


class AdminCategoriesTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599760011", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.biz_user, self.bp = make_business("+970599760012")

    def add(self, **extra):
        return self.api.post(URL, {"name_ar": "صيانة", "name_en": "Repairs", "keywords": "repair, تصليح", **extra},
                             format="json")

    def test_add_edit_stop_reactivate_delete_all_audited(self):
        r = self.add()
        self.assertEqual((r.status_code, r.data["code"], r.data["active"]), (201, "REPAIRS", True), r.data)
        self.assertEqual(self.add().status_code, 400)  # the same name twice
        cid = r.data["id"]
        r = self.api.patch(f"{URL}{cid}/", {"name_ar": "صيانة وتصليح", "sort_order": 5, "code": "HACK"}, format="json")
        self.assertEqual((r.data["name_ar"], r.data["sort_order"], r.data["code"]), ("صيانة وتصليح", 5, "REPAIRS"))
        self.api.patch(f"{URL}{cid}/", {"active": False}, format="json")
        self.api.patch(f"{URL}{cid}/", {"active": True}, format="json")
        self.assertEqual(self.api.delete(f"{URL}{cid}/").status_code, 204)
        actions = sorted(AuditEvent.objects.filter(model_name="Category").values_list("action", flat=True))
        self.assertEqual(actions, sorted(["category_added", "category_edited", "category_stopped",
                                          "category_reactivated", "category_deleted"]))
        self.assertEqual(AuditEvent.objects.filter(action="category_edited").get().actor, self.admin)

    def test_a_used_category_is_never_deleted_and_other_stays(self):
        food = Category.objects.get(code="FOOD")
        make_job(self.bp).__class__.objects.filter(business=self.bp).update(category="FOOD")
        r = self.api.delete(f"{URL}{food.pk}/")
        self.assertEqual((r.status_code, r.data["error"]), (409, "in_use"))
        self.assertIn("أوقفه", r.data["detail"])
        self.assertTrue(Category.objects.filter(code="FOOD").exists())
        other = Category.objects.get(code="OTHER")
        self.assertEqual(self.api.delete(f"{URL}{other.pk}/").status_code, 400)
        self.assertEqual(self.api.patch(f"{URL}{other.pk}/", {"active": False}, format="json").status_code, 400)
        row = next(c for c in self.api.get(URL).data if c["code"] == "FOOD")
        self.assertEqual((row["can_delete"], row["usage"]), (False, {"jobs": 1}))

    def test_admins_only(self):
        for user in (self.biz_user,):
            api = APIClient()
            api.force_authenticate(user)
            self.assertEqual(api.get(URL).status_code, 403)
            self.assertEqual(api.post(URL, {"name_ar": "س", "name_en": "S"}, format="json").status_code, 403)


class StoppedCategoryTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599760021", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.biz_user, self.bp = make_business("+970599760022")
        self.old_job = make_job(self.bp)
        JobListing.objects.filter(pk=self.old_job.pk).update(category="RETAIL")
        Category.objects.filter(code="RETAIL").update(active=False)

    def test_never_chosen_for_anything_new_but_old_records_show_it(self):
        api = APIClient()
        api.force_authenticate(self.biz_user)
        self.assertNotIn("RETAIL", [r["value"] for r in api.get("/api/v1/jobs/categories/").data])
        r = api.post("/api/v1/jobs/", job_body(category="RETAIL"), format="json")
        self.assertEqual(r.status_code, 400)
        # The old opportunity keeps it, can be edited otherwise, and still shows its name.
        self.assertEqual(api.patch(f"/api/v1/jobs/{self.old_job.pk}/", {"title": "جديد"}, format="json").status_code, 200)
        self.assertEqual(categories.label(JobListing.objects.get(pk=self.old_job.pk).category), "محلات وبيع")
        rules = self.client.get("/api/v1/app/rules/").json()
        self.assertNotIn("RETAIL", [o["value"] for o in rules["lists"]["category"]])
        self.assertEqual(rules["labels"]["category"]["RETAIL"], "محلات وبيع")
        admin = APIClient()
        admin.force_authenticate(self.admin)
        r = admin.patch(f"/api/v1/admin/businesses/{self.bp.pk}/programme-profile/", {"category": "RETAIL"},
                        format="json")
        self.assertEqual(r.status_code, 400)
        r = admin.get("/api/v1/admin/programmes/suggested-businesses/",
                      {"category": "RETAIL", "start_date": "2026-12-20", "end_date": "2027-01-20"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(chuffed.to_category("shop"), "")  # Chuffed never files a donation under it
        self.assertEqual(chuffed.to_category("محلات وبيع"), "")

    def test_a_new_programme_cannot_take_it(self):
        from django.core.exceptions import ValidationError
        from programmes.tests.helpers import make_programme
        with self.assertRaises(ValidationError):
            p = make_programme(start=timezone.localdate() + DAY, weeks=2, category="FOOD")
            p.category = "RETAIL"
            p.full_clean()


class ChuffedMatchTests(TestCase):
    def test_names_and_editable_keywords(self):
        self.assertEqual(chuffed.to_category("Construction"), "CONSTRUCTION")
        self.assertEqual(chuffed.to_category("بناء وترميم"), "CONSTRUCTION")
        self.assertEqual(chuffed.to_category("FOOD"), "FOOD")
        self.assertEqual(chuffed.to_category("phone repair"), "")
        Category.objects.filter(code="RETAIL").update(keywords="retail, shop, محلات, repair")
        self.assertEqual(chuffed.to_category("phone repair"), "RETAIL")


class DonorEnglishNameTests(DonorTestBase):
    def test_the_donor_page_shows_the_english_name(self):
        Category.objects.filter(code="CONSTRUCTION").update(name_en="Building and repair")
        self.sign_in()
        page = self.client.get("/donor/choose/").content.decode()
        self.assertIn("Building and repair", page)
        self.assertEqual(D.category_label("CONSTRUCTION", "en"), "Building and repair")
        self.assertIn("بناء وترميم", self.client.get("/donor/choose/?lang=ar").content.decode())
