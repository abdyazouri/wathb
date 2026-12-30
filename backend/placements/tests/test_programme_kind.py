"""Section 5: the programme kind and the placement settings. Validation in the model and the forms, the kind fixed
once started, the defaults, and the admin panel's New programme form."""
import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from adminweb.tests.helpers import PanelBase
from placements.tests.helpers import ON, api, make_admin, make_placement_programme, make_programme
from programmes import editing
from programmes.models import Eligibility, FundingPath, Institution, InstitutionKind, PayPeriod, Programme, ProgrammeKind


class ProgrammeKindModelTests(TestCase):

    def test_defaults_match_the_specification(self):
        p = make_programme()
        self.assertEqual((p.kind, p.pay_period, p.pay_grace_days, p.absence_threshold_days, p.daily_hours_cap,
                          p.weekly_hours_cap, p.retention_months),
                         (ProgrammeKind.DAILY, PayPeriod.MONTH, 3, 3, 8, 45, 3))
        self.assertFalse(p.is_placement)

    def test_a_placement_programme_needs_the_list_and_never_the_fund_path(self):
        p = make_programme(kind=ProgrammeKind.PLACEMENT, eligibility=Eligibility.OPEN)
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("eligibility", ctx.exception.message_dict)
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        p = make_programme(institution=fund, funding_path=FundingPath.FUND, kind=ProgrammeKind.PLACEMENT,
                           eligibility=Eligibility.LIST)
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("kind", ctx.exception.message_dict)
        make_placement_programme().full_clean()  # LIST, institution path: fine

    def test_ranges(self):
        p = make_placement_programme(pay_grace_days=61)
        with self.assertRaises(ValidationError):
            p.full_clean()
        p = make_placement_programme(absence_threshold_days=0)
        with self.assertRaises(ValidationError):
            p.full_clean()
        p = make_placement_programme(daily_hours_cap=None, weekly_hours_cap=None)
        p.full_clean()


class EditRuleTests(TestCase):

    def institution(self):
        return Institution.objects.create(name="جمعية")

    def values(self, **overrides):
        start = timezone.localdate() + datetime.timedelta(days=10)
        v = dict(name="تشغيل", institution=self.institution(), category="OTHER", start_date=start,
                 end_date=start + datetime.timedelta(days=60), reference_daily_wage=5000, support_per_day=2500,
                 support_budget=500000, eligibility=Eligibility.LIST)
        v.update(overrides)
        return v

    def test_placement_refused_while_the_setting_is_off(self):
        with self.assertRaises(editing.EditError) as ctx:
            editing.create_programme(self.values(kind=ProgrammeKind.PLACEMENT))
        self.assertEqual(ctx.exception.code, "placements_disabled")
        p = editing.create_programme(self.values())  # DAILY is always fine
        self.assertEqual(p.kind, ProgrammeKind.DAILY)

    def test_kind_and_pay_period_are_fixed_once_started_the_others_are_not(self):
        with ON:
            p = make_placement_programme(start=timezone.localdate() - datetime.timedelta(days=3))
            self.assertIn("kind", editing.locked_fields(p))
            self.assertIn("pay_period", editing.locked_fields(p))
            for f in editing.PLACEMENT_TUNABLE:
                self.assertNotIn(f, editing.locked_fields(p))
            p = Programme.objects.select_for_update().get(pk=p.pk)
            with self.assertRaises(editing.EditError) as ctx:
                editing.update_programme(p, {"kind": ProgrammeKind.DAILY})
            self.assertEqual(ctx.exception.code, "started")
            changes = editing.update_programme(p, {"pay_grace_days": 5, "weekly_hours_cap": None})
            self.assertEqual(set(changes), {"pay_grace_days", "weekly_hours_cap"})
            p.refresh_from_db()
            self.assertEqual((p.pay_grace_days, p.weekly_hours_cap), (5, None))

    def test_before_the_start_the_kind_may_change_when_on(self):
        with ON:
            p = make_programme(start=timezone.localdate() + datetime.timedelta(days=5), eligibility=Eligibility.LIST)
            p = Programme.objects.select_for_update().get(pk=p.pk)
            editing.update_programme(p, {"kind": ProgrammeKind.PLACEMENT, "pay_period": PayPeriod.WEEK})
            p.refresh_from_db()
            self.assertEqual((p.kind, p.pay_period), (ProgrammeKind.PLACEMENT, PayPeriod.WEEK))
            with self.assertRaises(editing.EditError) as ctx:  # the model rule through the edit rule
                editing.update_programme(p, {"eligibility": Eligibility.OPEN})
            self.assertEqual(ctx.exception.code, "invalid")
            self.assertIn("eligibility", ctx.exception.errors)


class AdminPanelFormTests(PanelBase):

    def setUp(self):
        super().setUp()
        self.sign_in()
        self.institution = Institution.objects.create(name="جمعية الأمل")

    def body(self, **extra):
        start = timezone.localdate() + datetime.timedelta(days=10)
        b = {"name": "تشغيل المهندسين", "institution": self.institution.pk, "category": "OTHER",
             "start_date": start.isoformat(), "end_date": (start + datetime.timedelta(days=89)).isoformat(),
             "reference_daily_wage": "50", "support_per_day": "25", "support_budget": "5000",
             "operating_days_per_week": "5", "funding_path": "INSTITUTION_INDIRECT", "payer": "INSTITUTION",
             "eligibility": "LIST", "worker_visibility": "pseudonymised", "share_payment_method": ""}
        b.update(extra)
        return b

    def test_kind_select_and_placement_fields_show_only_when_on_and_placement(self):
        with ON:
            form = self.client.get("/ops/programmes/new/").content.decode()
            self.assertIn('name="kind"', form)
            self.assertNotIn('name="pay_grace_days"', form)  # DAILY by default: the settings stay hidden
            r = self.client.post("/ops/programmes/new/", self.body(kind="PLACEMENT", refresh_kind="1",
                                                                   pay_period="MONTH", pay_grace_days="3",
                                                                   absence_threshold_days="3", daily_hours_cap="8",
                                                                   weekly_hours_cap="45", retention_months="3"))
            self.assertEqual(r.status_code, 302, r.content[:400] if r.status_code != 302 else "")
            p = Programme.objects.get(name="تشغيل المهندسين")
            self.assertEqual((p.kind, p.pay_period, p.pay_grace_days), ("PLACEMENT", "MONTH", 3))
            page = self.client.get(f"/ops/programmes/{p.pk}/").content.decode()
            self.assertIn("فترة الدفع", page)
            edit = self.client.get(f"/ops/programmes/{p.pk}/edit/").content.decode()
            self.assertIn('name="pay_grace_days"', edit)

    def test_placement_needs_the_list_in_the_form(self):
        with ON:
            r = self.client.post("/ops/programmes/new/", self.body(kind="PLACEMENT", eligibility="OPEN",
                                                                   pay_period="MONTH", pay_grace_days="3",
                                                                   absence_threshold_days="3", daily_hours_cap="8",
                                                                   weekly_hours_cap="45", retention_months="3"))
            self.assertEqual(r.status_code, 400)
            self.assertIn("قائمة المؤسسة", r.content.decode())
            self.assertFalse(Programme.objects.filter(name="تشغيل المهندسين").exists())

    def test_placement_kind_refused_in_the_form_while_off(self):
        r = self.client.post("/ops/programmes/new/", self.body(kind="PLACEMENT"))
        self.assertEqual(r.status_code, 302)  # the kind field is not read while off: an ordinary programme
        self.assertEqual(Programme.objects.get(name="تشغيل المهندسين").kind, "DAILY")


class AdminApiTests(TestCase):

    def test_placement_values_through_the_api_when_on(self):
        admin = make_admin()
        institution = Institution.objects.create(name="جمعية")
        start = timezone.localdate() + datetime.timedelta(days=10)
        body = {"name": "تشغيل", "institution": institution.pk, "category": "OTHER", "start_date": start.isoformat(),
                "end_date": (start + datetime.timedelta(days=60)).isoformat(), "reference_daily_wage": 5000,
                "support_per_day": 2500, "support_budget": 500000, "eligibility": "LIST", "kind": "PLACEMENT",
                "pay_period": "WEEK", "pay_grace_days": 2}
        with ON:
            r = api(admin).post("/api/v1/admin/programmes/", body, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            self.assertEqual(r.json()["placements"]["pay_period"], "WEEK")
            self.assertEqual(r.json()["placements"]["pay_grace_days"], 2)
        rules = self.client.get("/api/v1/app/rules/").json()
        self.assertNotIn("placements", rules)
        with ON:
            rules = self.client.get("/api/v1/app/rules/").json()["placements"]
            self.assertEqual(rules["defaults"]["pay_grace_days"], 3)
            self.assertEqual([o["value"] for o in rules["lists"]["pay_period"]], ["WEEK", "MONTH"])
            self.assertTrue(any(o["value"] == "ENGINEERING" for o in rules["lists"]["speciality"]))
