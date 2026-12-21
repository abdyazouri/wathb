"""The panel's pages: the overview, the donations import (format on the page, a preview that writes nothing, one import
per preview, the report of what went in and what was skipped and why), the pilot summary and its CSV, the audit log's
filters and pages."""
import datetime

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from accounts.models import BusinessProfile, Role, User, VerificationStatus
from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from fund import chuffed
from fund import services as fund_services
from fund.models import Campaign, CampaignStatus, Donation
from programmes.models import Institution, InstitutionKind

CSV = ("ID,First Name,Last Name,Donation,Email,Address,Currency,Converted amount,Date (UTC),Perk answer\n"
       "501,Mary,Smith,$40.00,mary@example.com,7 Lane,AUD,26.40,2026-12-01 23:00:00,Cleaning\n"
       "502,Omar,K,25.00,omar@example.com,,USD,,2026-12-02 00:00:00,\n"
       "503,Bad,Row,,bad@example.com,,USD,,,\n"
       "504,No,Mail,10.00,nobody,,USD,,,\n"
       ",No,Id,10.00,x@example.com,,USD,,,\n"
       "501,Mary,Again,$40.00,mary@example.com,,AUD,,,\n"
       "900,Old,Gift,5.00,old@example.com,,USD,,,\n")


class PageBase(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        self.campaign = Campaign.objects.create(fund=fund, title_ar="حملة الشتاء", title_en="Winter campaign",
                                                status=CampaignStatus.LIVE, currency="USD")
        self.other = Campaign.objects.create(fund=fund, title_ar="حملة سابقة", title_en="Earlier campaign",
                                             status=CampaignStatus.CLOSED, currency="USD")


class OverviewTests(PageBase):
    def test_the_sections_and_the_cheap_counts(self):
        user = User.objects.create_user("+970599900050", "x-Pass-2026-long", role=Role.BUSINESS)
        BusinessProfile.objects.create(user=user, legal_name="منشأة", verification_status=VerificationStatus.PENDING)
        r = self.client.get("/admin/")
        self.assertEqual(r.status_code, 200)
        for text in ("منشآت تنتظر التوثيق", "حملات جارية", "/admin/fund/donations/import/",
                     "/admin/reports/pilot-summary/", "/admin/audit-log/", "aria-current=\"page\""):
            self.assertContains(r, text)
        counts = {c["label"]: c["value"] for c in r.context["counts"]}
        self.assertEqual((counts["منشآت تنتظر التوثيق"], counts["حملات جارية"], counts["تبرعات مسجّلة"]),
                         ("١", "١", "٠"))
        self.assertContains(self.client.get("/admin/?lang=en"), "Businesses awaiting verification")


class ImportTests(PageBase):
    URL = "/admin/fund/donations/import/"

    def upload(self, body=CSV, campaign=None, name="donations.csv", encoding="utf-8"):
        data = body.encode(encoding) if isinstance(body, str) else body
        return self.client.post(self.URL, {"step": "preview", "campaign": (campaign or self.campaign).pk,
                                           "file": SimpleUploadedFile(name, data, content_type="text/csv")})

    def test_the_format_is_on_the_page(self):
        r = self.client.get(self.URL)
        for text in ("Donation Data", "ID", "Email", "Donation", "Converted amount", "Perk answer", "UTF-8",
                     "لا يُقرأ أبدًا", "501,Mary,mary@example.com"):
            self.assertContains(r, text)
        self.assertEqual(r.context["chosen"], str(self.campaign.pk))  # the one live campaign, chosen already

    def test_the_preview_writes_nothing_and_says_what_each_row_would_do(self):
        old = Donation.objects.create(campaign=self.other, chuffed_donation_id="900", source="CSV", amount=500,
                                      currency="USD", converted_amount=500, donated_at=timezone.now(),
                                      donor=fund_services.donor_for("old@example.com", "O"))
        before = (Donation.objects.count(), AuditEvent.objects.filter(action="fund_donation_received").count())
        r = self.upload()
        self.assertEqual(r.status_code, 200)
        self.assertEqual((Donation.objects.count(),
                          AuditEvent.objects.filter(action="fund_donation_received").count()), before)
        self.assertEqual(mail.outbox, [])
        self.assertEqual([row["outcome"] for row in r.context["rows"]],
                         ["new", "new", "invalid", "invalid", "invalid", "repeat", "existing"])
        self.assertContains(r, "معاينة: لم يُحفظ شيء بعد")
        self.assertContains(r, "المبلغ فارغ أو غير مقروء")
        self.assertContains(r, "لا بريد إلكتروني صالح")
        self.assertContains(r, "لا رقم تبرع (ID)")
        self.assertContains(r, "الرقم نفسه في السطر ٢")
        self.assertContains(r, "مسجّل على حملة أخرى: حملة سابقة")
        self.assertContains(r, "40.00 AUD")
        self.assertContains(r, "m…@example.com")
        self.assertNotContains(r, "mary@example.com")
        self.assertNotContains(r, "7 Lane")
        self.assertEqual(AuditEvent.objects.get(action="admin_web_import_previewed").details,
                         {"file": "donations.csv", "new": 2, "fill": 0, "existing": 1, "repeat": 1, "invalid": 3})
        self.assertIsNotNone(old)

    def test_import_then_the_report_and_one_import_per_preview(self):
        digest = self.upload().context["digest"]
        r = self.client.post(self.URL, {"step": "commit", "digest": digest})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(sorted(Donation.objects.values_list("chuffed_donation_id", flat=True)), ["501", "502", "900"])
        self.assertEqual(set(Donation.objects.values_list("campaign", flat=True)), {self.campaign.pk})
        self.assertContains(r, "تم الاستيراد")
        tally = {s["key"]: s["value"] for s in r.context["tally"]}
        self.assertEqual(tally, {"created": "٣", "updated": "٠", "existing": "٠", "repeat": "١", "invalid": "٣"})
        self.assertEqual([row["outcome"] for row in r.context["rows"]],
                         ["created", "created", "invalid", "invalid", "invalid", "repeat", "created"])
        self.assertContains(r, "الرقم نفسه في السطر ٢")
        imported = AuditEvent.objects.get(action="fund_csv_imported")
        self.assertEqual((imported.actor, imported.details["created"]), (self.admin, 3))
        again = self.client.post(self.URL, {"step": "commit", "digest": digest})  # a second press, a reload
        self.assertContains(again, "انتهت المعاينة", status_code=400)
        self.assertEqual(Donation.objects.count(), 3)
        r = self.client.post(self.URL, {"step": "commit", "digest": self.upload().context["digest"]})
        self.assertEqual({s["key"]: s["value"] for s in r.context["tally"]}["created"], "٠")  # safe to repeat
        self.assertEqual(Donation.objects.count(), 3)

    def test_a_commit_must_match_its_preview(self):
        self.upload()
        r = self.client.post(self.URL, {"step": "commit", "digest": "0" * 64})
        self.assertContains(r, "انتهت المعاينة", status_code=400)
        self.assertEqual(Donation.objects.count(), 0)
        digest = self.upload().context["digest"]
        self.client.post(self.URL, {"step": "cancel"})
        self.assertEqual(self.client.post(self.URL, {"step": "commit", "digest": digest}).status_code, 400)
        self.assertEqual(Donation.objects.count(), 0)

    def test_a_file_that_cannot_be_imported_says_why(self):
        r = self.upload("Name,Amount\nx,1\n")
        self.assertContains(r, "أعمدة لا بد منها ناقصة: ID، Email، Donation", status_code=400)
        self.assertContains(self.upload("ID,Email,Donation\n"), "لا صفوف في الملف", status_code=400)
        self.assertContains(self.upload("ID,Email,Donation\n1,é@x.com,5\n".encode("latin-1")), "UTF-8", status_code=400)
        r = self.client.post(self.URL, {"step": "preview", "campaign": "", "file": SimpleUploadedFile("a.csv", b"x")})
        self.assertContains(r, "اختر الحملة", status_code=400)
        self.assertEqual(Donation.objects.count(), 0)

    def test_the_api_answer_keeps_its_fields(self):
        summary = chuffed.import_csv(CSV, self.campaign)
        self.assertEqual((summary["created"], summary["existing"], summary["updated"], summary["invalid_rows"]),
                         (3, 1, 0, [4, 5, 6]))


class PilotSummaryTests(PageBase):
    def test_opening_or_refreshing_it_confirms_nothing(self):
        from unittest import mock
        with mock.patch("assignments.views._auto_confirm_pending") as confirm, \
                mock.patch("assignments.supported_days.auto_confirm_all") as confirm_all:
            for _ in range(2):  # a refresh
                self.assertEqual(self.client.get("/admin/reports/pilot-summary/").status_code, 200)
            self.client.get("/admin/reports/pilot-summary/export/")
        confirm.assert_not_called()
        confirm_all.assert_not_called()
        written = set(AuditEvent.objects.exclude(action__startswith="admin_web_")
                      .exclude(action__startswith="phone_code_").values_list("action", flat=True))
        self.assertEqual(written, set())
        self.assertContains(self.client.get("/admin/reports/pilot-summary/"), "هذه الصفحة تقرأ فقط ولا تغيّر شيئًا")

    def test_the_numbers_and_the_csv(self):
        r = self.client.get("/admin/reports/pilot-summary/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "المنشآت الموثّقة")
        self.assertContains(r, "مجموع الأجور المؤكَّد استلامها")
        self.assertContains(r, "٠ ₪")
        self.assertContains(self.client.get("/admin/reports/pilot-summary/?lang=en"), "Verified businesses")
        r = self.client.get("/admin/reports/pilot-summary/export/")
        self.assertEqual(r["Content-Type"], "text/csv")
        lines = r.content.decode().splitlines()
        self.assertEqual(lines[0], "Metric,Value")
        self.assertIn("verified_businesses,0", lines)
        self.assertEqual(r["Cache-Control"], "no-store")


class AuditLogTests(PageBase):
    URL = "/admin/audit-log/"

    def event(self, action, model="Donation", object_id="1", actor=None, when=None):
        e = AuditEvent.objects.create(action=action, model_name=model, object_id=object_id, actor=actor,
                                      details={"amount": 500})
        if when is not None:
            AuditEvent.objects.filter(pk=e.pk).update(timestamp=when)
        return e

    def test_filters(self):
        worker = User.objects.create_user("+970599900060", "x-Pass-2026-long", role=Role.WORKER)
        self.event("fund_donation_received")
        self.event("fund_csv_imported", model="Campaign", object_id="c-7001")
        self.event("wage_declared", model="WageObligation", actor=worker)
        self.event("old_thing", when=timezone.make_aware(datetime.datetime(2026, 1, 5, 12)))
        actions = lambda query: [e["action"] for e in self.client.get(self.URL + query).context["events"]]
        self.assertEqual(sorted(actions("?action=fund_")), ["fund_csv_imported", "fund_donation_received"])
        self.assertEqual(actions("?model=campaign"), ["fund_csv_imported"])
        self.assertEqual(actions("?object=c-7001"), ["fund_csv_imported"])
        self.assertEqual(actions("?actor=0599900060"), ["wage_declared"])
        self.assertEqual(actions("?from=2026-01-05&to=2026-01-05"), ["old_thing"])
        self.assertNotIn("admin_web_view", actions("?hide_views=1"))
        self.assertIn("admin_web_view", actions(""))
        r = self.client.get(self.URL + "?from=yesterday")
        self.assertContains(r, "التاريخ بصيغة YYYY-MM-DD")
        self.assertEqual(r.context["events"], [])
        self.assertContains(self.client.get(self.URL + "?actor=0599900060"), "+970599900060 · عامل")

    def test_pages_of_fifty_keep_the_filters(self):
        for n in range(60):
            self.event("bulk_event", object_id=str(n))
        r = self.client.get(self.URL + "?action=bulk_")
        self.assertEqual(len(r.context["events"]), 50)
        self.assertEqual(r.context["next_url"], "?action=bulk_&page=2")
        self.assertIsNone(r.context["prev_url"])
        self.assertContains(r, "صفحة ١ من ٢ · ٦٠ حدثًا")
        r = self.client.get(self.URL + r.context["next_url"])
        self.assertEqual(len(r.context["events"]), 10)
        self.assertEqual(r.context["prev_url"], "?action=bulk_&page=1")
