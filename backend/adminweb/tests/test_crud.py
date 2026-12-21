"""Making and changing institutions, members, programmes, programme businesses and eligible workers in the admin web
panel: money typed in shekels converts to agorot exactly and reads back as typed; the shared edit rule (after the
start, read-only fields with one line why; a later end date and a higher budget only; a cap from the next week); one
message per bad field with what was typed kept; a stale form changes nothing; refusals said plainly (an institution
with programmes, a membership with records, a matched eligible worker); and audit events with each changed field's
old and new value."""
import datetime

from django.test import override_settings
from django.utils import timezone

from adminweb.forms import agorot_to_shekels, shekels_to_agorot
from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from fund.models import Campaign
from programmes import services
from programmes.models import (
    EligibleWorker, Institution, InstitutionMember, Programme, ProgrammeBusiness, ProgrammeCapChange,
)
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before

TODAY = timezone.localdate()
KEY = override_settings(ELIGIBILITY_HASH_KEY="test-eligibility-key")


class Base(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.institution = Institution.objects.create(name="جمعية الأمل", kind="ASSOCIATION")

    def event(self, action):
        return AuditEvent.objects.filter(action=action).order_by("-timestamp").first()

    def ask(self, url, **body):
        r = self.client.post(url, body)
        self.assertEqual(r.status_code, 200, r.context.get("error") if r.context else r)
        self.assertIsNotNone(r.context["ask"], r.context.get("error"))
        return r.context["ask"]

    def confirm(self, url, ask):
        return self.client.post(url, {"action": ask["action"], "confirm": "1", "token": ask["token"],
                                      **ask.get("fields", {})})


class ShekelTests(Base):
    def test_shekels_convert_to_agorot_exactly_and_read_back_as_typed(self):
        for typed, agorot in (("62.5", 6250), ("62.05", 6205), ("0.01", 1), ("100", 10000), ("٦٢٫٥", 6250)):
            self.assertEqual(shekels_to_agorot(typed), agorot, typed)
        for typed in ("62.5", "62.05", "0.01", "100", "1234.56"):
            self.assertEqual(agorot_to_shekels(shekels_to_agorot(typed)), typed)
        for bad in ("62.555", "1,250", "-5", "1e3", "abc"):
            with self.assertRaises(ValueError, msg=bad):
                shekels_to_agorot(bad)


class InstitutionTests(Base):
    def url(self):
        return f"/ops/institutions/{self.institution.pk}/"

    def stamp(self):
        return self.client.get(self.url()).context["institution"]["stamp"]

    def test_edit_audits_each_changed_field(self):
        r = self.client.post(self.url(), {"action": "edit", "stamp": self.stamp(), "name": "جمعية النور",
                                          "kind": "NGO", "notes": "شريك"})
        self.assertEqual(r["Location"], self.url())
        self.institution.refresh_from_db()
        self.assertEqual((self.institution.name, self.institution.kind), ("جمعية النور", "NGO"))
        self.assertEqual(self.event("institution_updated").details["changes"],
                         {"name": ["جمعية الأمل", "جمعية النور"], "kind": ["ASSOCIATION", "NGO"], "notes": ["", "شريك"]})

    def test_one_message_per_field_and_what_was_typed_is_kept(self):
        r = self.client.post(self.url(), {"action": "edit", "stamp": self.stamp(), "name": "", "kind": "NOPE",
                                          "notes": "ملاحظتي"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(set(r.context["edit_errors"]), {"name", "kind"})
        self.assertContains(r, "ملاحظتي", status_code=400)
        self.assertEqual(Institution.objects.get(pk=self.institution.pk).name, "جمعية الأمل")

    def test_a_stale_form_changes_nothing(self):
        stamp = self.stamp()
        Institution.objects.filter(pk=self.institution.pk).update(name="غيّرها غيري")
        r = self.client.post(self.url(), {"action": "edit", "stamp": stamp, "name": "اسمي", "kind": "NGO"})
        self.assertContains(r, "تغيّر هذا السجل منذ فتحت الصفحة", status_code=400)
        self.assertEqual(Institution.objects.get(pk=self.institution.pk).name, "غيّرها غيري")

    def test_an_institution_with_programmes_is_not_deleted_and_says_why(self):
        make_programme(institution=self.institution)
        page = self.client.get(self.url())
        self.assertContains(page, "لا تُحذف مؤسسة لها برامج")
        r = self.client.post(self.url(), {"action": "delete"})
        self.assertContains(r, "لا تُحذف مؤسسة لها برامج", status_code=400)
        self.assertTrue(Institution.objects.filter(pk=self.institution.pk).exists())
        r = self.client.post(self.url(), {"action": "edit", "stamp": self.stamp(), "name": "جمعية الأمل", "kind": "NGO"})
        self.assertContains(r, "لا يتغيّر نوع مؤسسة لها برامج", status_code=400)

    def test_an_empty_institution_is_deleted_after_a_question(self):
        ask = self.ask(self.url(), action="delete")
        self.assertIn("جمعية الأمل", ask["question"])
        self.assertEqual(self.confirm(self.url(), ask)["Location"], "/ops/institutions/")
        self.assertFalse(Institution.objects.filter(pk=self.institution.pk).exists())
        self.assertEqual(self.event("institution_deleted").details, {"name": "جمعية الأمل"})

    def test_a_campaign_keeps_the_fund(self):
        fund = Institution.objects.create(name="صندوق", kind="WATHB_FUND")
        Campaign.objects.create(fund=fund, title_ar="ح", title_en="C")
        r = self.client.post(f"/ops/institutions/{fund.pk}/", {"action": "delete"})
        self.assertContains(r, "لها حملات تبرع", status_code=400)


class MemberTests(Base):
    def setUp(self):
        super().setUp()
        self.member, _ = services.create_member(institution=self.institution, name="هدى", email="huda@example.org",
                                                role="MANAGER")
        self.url = f"/ops/institutions/{self.institution.pk}/"

    def member_stamp(self):
        return next(m for m in self.client.get(self.url).context["members"] if m["pk"] == self.member.pk)["stamp"]

    def test_add_with_one_message_per_bad_field(self):
        r = self.client.post(self.url, {"action": "member", "display_name": "", "email": "nope", "role": ""})
        self.assertEqual(set(r.context["errors"]), {"display_name", "email", "role"})
        r = self.client.post(self.url, {"action": "member", "display_name": "سامر", "email": "samer@example.org",
                                        "role": "FINANCE", "language": "en"})
        self.assertIn("http", r.context["link"]["url"])
        self.assertTrue(InstitutionMember.objects.filter(display_name="سامر", role="FINANCE").exists())

    def test_change_role_name_and_language(self):
        r = self.client.post(self.url, {"action": "member_edit", "member": self.member.pk, "stamp": self.member_stamp(),
                                        "display_name": "هدى خالد", "role": "ME", "language": "en"})
        self.assertEqual(r["Location"], self.url)
        self.member.refresh_from_db()
        self.assertEqual((self.member.display_name, self.member.role, self.member.language), ("هدى خالد", "ME", "en"))
        self.assertEqual(self.event("institution_member_updated").details["changes"],
                         {"role": ["MANAGER", "ME"], "display_name": ["هدى", "هدى خالد"], "language": ["ar", "en"]})

    def test_remove_asks_with_the_name_and_deactivates(self):
        ask = self.ask(self.url, action="member_remove", member=self.member.pk)
        self.assertIn("هدى", ask["question"])
        self.confirm(self.url, ask)
        self.member.refresh_from_db()
        self.assertFalse(self.member.user.is_active)
        self.assertTrue(self.event("institution_member_removed"))
        r = self.client.post(self.url, {"action": "link", "member": self.member.pk})
        self.assertContains(r, "الحساب موقوف", status_code=400)
        r = self.client.post(self.url, {"action": "delete"})  # a member, even inactive, keeps the institution
        self.assertContains(r, "لا تُحذف مؤسسة لها أعضاء", status_code=400)


class ProgrammeFormTests(Base):
    def form(self, **extra):
        start = TODAY + datetime.timedelta(days=10)
        return {"name": "دعم البناء", "institution": self.institution.pk, "category": "CONSTRUCTION",
                "start_date": start.isoformat(), "end_date": (start + datetime.timedelta(days=60)).isoformat(),
                "reference_daily_wage": "80", "support_per_day": "62.5", "support_budget": "25000",
                "operating_days_per_week": "6", "funding_path": "INSTITUTION_INDIRECT", "payer": "INSTITUTION",
                "eligibility": "OPEN", "worker_visibility": "pseudonymised", **extra}

    def test_create_in_shekels_and_the_form_reads_back_what_was_typed(self):
        r = self.client.post("/ops/programmes/new/", self.form(mou_signed="1"))
        p = Programme.objects.get(name="دعم البناء")
        self.assertEqual(r["Location"], f"/ops/programmes/{p.pk}/")
        self.assertEqual((p.support_per_day, p.support_cap_per_day, p.reference_daily_wage, p.support_budget),
                         (6250, 6250, 8000, 2500000))
        self.assertTrue(p.mou_signed)
        fields = {f["name"]: f["value"] for f in self.client.get(f"/ops/programmes/{p.pk}/edit/").context["fields"]}
        self.assertEqual((fields["support_per_day"], fields["reference_daily_wage"], fields["support_budget"]),
                         ("62.5", "80", "25000"))
        self.assertTrue(self.event("programme_created"))

    def test_bad_fields_one_message_each_and_typed_values_kept(self):
        r = self.client.post("/ops/programmes/new/", self.form(support_per_day="62.555", end_date="", name=""))
        self.assertEqual(r.status_code, 400)
        errors = {f["name"]: f["error"] for f in r.context["fields"] if f["error"]}
        self.assertEqual(set(errors), {"support_per_day", "end_date", "name"})
        self.assertIn("بخانتين عشريتين", errors["support_per_day"])
        self.assertEqual({f["name"]: f["value"] for f in r.context["fields"]}["support_per_day"], "62.555")
        self.assertFalse(Programme.objects.exists())

    def test_the_models_own_rule_lands_on_its_field(self):
        r = self.client.post("/ops/programmes/new/", self.form(support_per_day="90"))  # above the reference wage
        self.assertIn("support_per_day", {f["name"] for f in r.context["fields"] if f["error"]})

    def test_edit_before_the_start_audits_old_and_new(self):
        self.client.post("/ops/programmes/new/", self.form())
        p = Programme.objects.get()
        stamp = self.client.get(f"/ops/programmes/{p.pk}/edit/").context["stamp"]
        r = self.client.post(f"/ops/programmes/{p.pk}/edit/", {**self.form(support_per_day="60", region="خان يونس"),
                                                               "stamp": stamp})
        self.assertEqual(r["Location"], f"/ops/programmes/{p.pk}/")
        p.refresh_from_db()
        self.assertEqual((p.support_per_day, p.support_cap_per_day, p.region), (6000, 6000, "خان يونس"))
        changes = self.event("programme_updated").details["changes"]
        self.assertEqual(changes["support_per_day"], ["6250", "6000"])
        self.assertEqual(changes["region"], ["", "خان يونس"])

    def test_a_stale_programme_form_changes_nothing(self):
        self.client.post("/ops/programmes/new/", self.form())
        p = Programme.objects.get()
        stamp = self.client.get(f"/ops/programmes/{p.pk}/edit/").context["stamp"]
        Programme.objects.filter(pk=p.pk).update(name="غيّره غيري")
        r = self.client.post(f"/ops/programmes/{p.pk}/edit/", {**self.form(name="اسمي"), "stamp": stamp})
        self.assertEqual(r.status_code, 409)
        self.assertTrue(r.context["stale"])
        self.assertEqual(Programme.objects.get(pk=p.pk).name, "غيّره غيري")


class StartedProgrammeTests(Base):
    def setUp(self):
        super().setUp()
        self.p = make_programme(institution=self.institution, start=TODAY - datetime.timedelta(days=20), weeks=8,
                                weekly_days_cap_per_business=3)
        self.url = f"/ops/programmes/{self.p.pk}/edit/"

    def page(self):
        return self.client.get(self.url)

    def post(self, **changes):
        r = self.page()
        values = {f["name"]: f["value"] for f in r.context["fields"] if not f["locked"]}
        values = {k: ("1" if v is True else v) for k, v in values.items() if v is not False}
        return self.client.post(self.url, {**values, **changes, "stamp": r.context["stamp"]})

    def test_locked_fields_are_read_only_with_one_line_why(self):
        r = self.page()
        locked = {f["name"] for f in r.context["fields"] if f["locked"]}
        self.assertTrue({"start_date", "reference_daily_wage", "support_per_day", "payer", "funding_path",
                         "name", "category"} <= locked)
        self.assertFalse({"end_date", "support_budget", "weekly_days_cap_per_business", "donor", "region",
                          "mou_signed"} & locked)
        self.assertContains(r, "بدأ البرنامج: الحقول المعروضة نصًّا تحدد ما استُحق من قبل")
        # A locked field posted anyway is not read.
        self.post(support_per_day="10", name="آخر")
        self.p.refresh_from_db()
        self.assertEqual((self.p.support_per_day, self.p.name), (2500, "برنامج دعم الأجور"))

    def test_end_date_only_later_and_budget_only_higher(self):
        earlier = (self.p.end_date - datetime.timedelta(days=1)).isoformat()
        r = self.post(end_date=earlier)
        self.assertEqual(r.status_code, 400)
        self.assertIn("end_date", {f["name"] for f in r.context["fields"] if f["error"]})
        self.assertEqual(Programme.objects.get(pk=self.p.pk).end_date, self.p.end_date)
        r = self.post(support_budget="1")
        self.assertIn("support_budget", {f["name"] for f in r.context["fields"] if f["error"]})
        later = (self.p.end_date + datetime.timedelta(days=7)).isoformat()
        self.assertEqual(self.post(end_date=later, support_budget="9000")["Location"], f"/ops/programmes/{self.p.pk}/")
        self.p.refresh_from_db()
        self.assertEqual((self.p.end_date.isoformat(), self.p.support_budget), (later, 900000))

    def test_a_cap_change_counts_from_the_next_week(self):
        self.assertContains(self.page(), "يسري تغيير الحد من الأسبوع الذي يبدأ")
        self.post(weekly_days_cap_per_business="1")
        self.assertEqual(ProgrammeCapChange.objects.filter(programme=self.p, business=None).last().cap, 1)
        self.assertEqual(Programme.objects.get(pk=self.p.pk).weekly_days_cap_per_business, 1)


class BusinessTests(Base):
    def setUp(self):
        super().setUp()
        self.p = make_programme(institution=self.institution, start=TODAY - datetime.timedelta(days=20), weeks=8)
        _, self.b = make_business("+970599800010", name="ورشة النور")
        self.url = f"/ops/programmes/{self.p.pk}/businesses/"

    def add(self, **extra):
        return self.client.post(self.url, {"action": "add", "business": self.b.pk,
                                           "joined_on": self.p.start_date.isoformat(), **extra})

    def test_add_with_its_own_cap(self):
        self.assertEqual(self.add(weekly_cap="4")["Location"], self.url)
        m = ProgrammeBusiness.objects.get()
        self.assertEqual((m.business, m.weekly_cap), (self.b, 4))
        self.assertTrue(self.event("programme_business_added"))
        r = self.add()
        self.assertContains(r, "المنشأة في البرنامج من قبل", status_code=400)

    def test_leave_asks_with_the_name(self):
        self.add()
        m = ProgrammeBusiness.objects.get()
        ask = self.ask(self.url, action="leave", membership=m.pk, left_on=TODAY.isoformat())
        self.assertIn("ورشة النور", ask["question"])
        self.confirm(self.url, ask)
        self.assertEqual(ProgrammeBusiness.objects.get().left_on, TODAY)

    def test_a_cap_change_counts_from_the_next_week(self):
        self.add(weekly_cap="4")
        m = ProgrammeBusiness.objects.get()
        r = self.client.post(self.url, {"action": "cap", "membership": m.pk, "weekly_cap": "2"})
        self.assertIn("يسري من الأسبوع", self.client.get(r["Location"]).content.decode())
        self.assertEqual(ProgrammeCapChange.objects.filter(business=self.b).last().cap, 2)

    def test_removed_only_with_nothing_recorded(self):
        self.add()
        m = ProgrammeBusiness.objects.get()
        ask = self.ask(self.url, action="remove", membership=m.pk)
        self.confirm(self.url, ask)
        self.assertFalse(ProgrammeBusiness.objects.exists())
        self.add()
        m = ProgrammeBusiness.objects.get()
        make_day(self.p, self.b, make_worker("+970599800020"), saturday_on_or_before(TODAY) - datetime.timedelta(days=7))
        r = self.client.post(self.url, {"action": "remove", "membership": m.pk})
        self.assertContains(r, "سجّل تاريخ المغادرة بدل الإزالة", status_code=400)
        self.assertTrue(ProgrammeBusiness.objects.exists())


@KEY
class EligibleTests(Base):
    def setUp(self):
        super().setUp()
        self.p = make_programme(institution=self.institution)
        self.url = f"/ops/programmes/{self.p.pk}/eligible/"

    def test_add_one_hashed_exactly_as_the_import(self):
        r = self.client.post(self.url, {"action": "add", "phone": "0599 800 030", "ref": "R-7"})
        self.assertEqual(r["Location"], self.url)
        e = EligibleWorker.objects.get()
        self.assertEqual((e.phone_hash, e.reference, e.worker), (services.phone_hash("0599800030"), "R-7", None))
        page = self.client.get(self.url).content.decode()
        self.assertNotIn("0599800030", page)
        self.assertNotIn("599800030", str(list(AuditEvent.objects.values_list("details", flat=True))))
        r = self.client.post(self.url, {"action": "add", "phone": "123", "ref": ""})
        self.assertIn("phone", r.context["errors"])

    def test_a_registered_worker_is_matched(self):
        worker = make_worker("+970599800031")
        self.client.post(self.url, {"action": "add", "phone": "0599800031"})
        self.assertEqual(EligibleWorker.objects.get().worker, worker)

    def test_csv_preview_counts_then_import_once(self):
        make_worker("+970599800041")
        csv = "phone,ref\n0599800041,A\n0599800042,B\nnot-a-phone,C\n0599800042,D\n"
        r = self.client.post(self.url, {"action": "preview", "file": self.csv_file(csv)})
        preview = r.context["preview"]
        self.assertEqual((preview["added"], preview["matched"], preview["skipped"]), ("٢", "١", "٢"))
        self.assertFalse(EligibleWorker.objects.exists())  # nothing saved by the preview
        r = self.client.post(self.url, {"action": "import", "digest": preview["digest"]})
        self.assertEqual(r.context["report"]["added"], "٢")
        self.assertEqual(EligibleWorker.objects.count(), 2)
        again = self.client.post(self.url, {"action": "import", "digest": preview["digest"]})
        self.assertContains(again, "انتهت المعاينة", status_code=400)
        self.assertEqual(EligibleWorker.objects.count(), 2)

    def test_a_messy_csv_is_cleaned_up_counted_and_hashed_as_a_plain_number(self):
        csv = ("phone,ref\n"
               "0599800060,plain\n"            # row 2: nothing to clean
               "0599 800 061,spaces\n"         # row 3
               "٠٥٩٩-٨٠٠-٠٦٢,arabic\n"         # row 4: Arabic digits and dashes
               "\u200e0599800063\u200f,marks\n"  # row 5: invisible direction marks from a spreadsheet
               "0599 800,short\n"              # row 6: still not a mobile after cleaning
               "٠٥٩٩ ٨٠٠ ٠٦١,again\n")         # row 7: row 3's number again
        preview = self.client.post(self.url, {"action": "preview", "file": self.csv_file(csv)}).context["preview"]
        self.assertEqual((preview["added"], preview["cleaned"], preview["skipped"], preview["invalid_rows"]),
                         ("٤", "٤", "٢", ["٦"]))
        self.assertFalse(EligibleWorker.objects.exists())
        report = self.client.post(self.url, {"action": "import", "digest": preview["digest"]}).context["report"]
        self.assertEqual((report["added"], report["cleaned"]), ("٤", "٤"))
        hashes = set(EligibleWorker.objects.values_list("phone_hash", flat=True))
        self.assertEqual(hashes, {services.phone_hash(f"059980006{n}") for n in range(4)})
        self.assertEqual(self.event("eligible_workers_imported").details["cleaned"], 4)
        # The single-add form reads a number exactly as the CSV does.
        r = self.client.post(self.url, {"action": "add", "phone": "٠٥٩٩-٨٠٠-٠٦٢"})
        self.assertIn("phone", r.context["errors"])  # already listed: the same fingerprint as row 4

    def test_tidy_phone_only_drops_spaces_dashes_and_marks(self):
        self.assertEqual(services.tidy_phone(" ٠٥٩٩ ۸۰۰–٠٦٢ "), "0599800062")
        self.assertEqual(services.tidy_phone("+970 599-800-062"), "+970599800062")
        self.assertEqual(services.tidy_phone("(0599)800062"), "(0599)800062")  # anything else is left for the check

    def test_remove_only_one_not_matched(self):
        self.client.post(self.url, {"action": "add", "phone": "0599800050", "ref": "X"})
        e = EligibleWorker.objects.get()
        ask = self.ask(self.url, action="remove", eligible=e.pk)
        self.confirm(self.url, ask)
        self.assertFalse(EligibleWorker.objects.exists())
        make_worker("+970599800051")
        self.client.post(self.url, {"action": "add", "phone": "0599800051"})
        matched = EligibleWorker.objects.get()
        r = self.client.post(self.url, {"action": "remove", "eligible": matched.pk})
        self.assertContains(r, "فيبقى في القائمة", status_code=400)
        self.assertTrue(EligibleWorker.objects.filter(pk=matched.pk).exists())

    @staticmethod
    def csv_file(text):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return SimpleUploadedFile("list.csv", text.encode(), content_type="text/csv")


@KEY
class EnglishTests(Base):
    def test_every_new_page_reads_in_english(self):
        p = make_programme(institution=self.institution, start=TODAY - datetime.timedelta(days=20), weeks=8)
        for url, text in ((f"/ops/institutions/{self.institution.pk}/", "Institution details"),
                          ("/ops/programmes/new/", "Never type agorot"),
                          (f"/ops/programmes/{p.pk}/edit/", "The programme has started"),
                          (f"/ops/programmes/{p.pk}/businesses/", "Add a business"),
                          (f"/ops/programmes/{p.pk}/eligible/", "Import a CSV file")):
            self.assertContains(self.client.get(url + "?lang=en"), text, msg_prefix=url)
