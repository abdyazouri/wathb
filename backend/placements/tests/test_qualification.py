"""Section 7: the worker's qualification and consents, the document, who may see it (a test per role that must
not), the three trust levels and the per-programme check."""
import datetime

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from placements import services
from placements.models import ConsentKind, QualificationCheck, QualificationConsent, Speciality, WorkerQualification
from placements.tests.helpers import (
    ON, ON_WITH_DOCUMENTS, api, list_worker, make_admin, make_business, make_day, make_funder, make_member,
    make_placement_programme, make_programme, make_worker, png_file, sign_in_member,
)
from programmes.models import Institution, MemberRole
from programmes.tests.helpers import HASH_KEY

URL = "/api/v1/workers/qualification/"


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class WorkerApiTests(TestCase):

    def setUp(self):
        self.worker = make_worker("+970599710001")

    def test_read_creates_an_empty_record_and_lists_the_choices(self):
        with ON:
            data = api(self.worker).get(URL).json()
        self.assertEqual(data["education_level"], "NONE")
        self.assertIsNone(data["speciality"])
        self.assertEqual(data["trust"], {"declared": True, "document_checked": [], "proven_by_work_days": 0,
                                         "labels": services.TRUST_LABELS})
        self.assertFalse(data["consents"]["CANDIDATE_VISIBILITY"]["given"])  # off by default
        self.assertFalse(data["consents"]["DOCUMENT_UPLOAD"]["given"])
        self.assertIn("المنشآت والجهات المستضيفة", data["consents"]["DOCUMENT_UPLOAD"]["text"])
        self.assertTrue(any(s["value"] == "ENGINEERING" for s in data["lists"]["speciality"]))
        self.assertFalse(data["documents_enabled"])

    def test_edit_validates_and_audits_without_values(self):
        with ON:
            r = api(self.worker).patch(URL, {"education_level": "BACHELOR", "speciality": "ENGINEERING",
                                             "graduation_year": 2019, "years_experience": 4,
                                             "syndicate_name": "نقابة المهندسين", "syndicate_number": "12345",
                                             "reference_name": "مكتب الهندسة", "reference_phone": "0599 710 999"},
                                       format="json")
            self.assertEqual(r.status_code, 200, r.content[:300])
            self.assertEqual(r.json()["reference_phone"], "+970599710999")
            self.assertEqual(r.json()["speciality_display"], "الهندسة")
            bad = api(self.worker).patch(URL, {"reference_phone": "12345", "graduation_year": 1900}, format="json")
            self.assertEqual(bad.status_code, 400)
            self.assertIn("reference_phone", bad.json()["fields"])
            self.assertIn("graduation_year", bad.json()["fields"])
            event = AuditEvent.objects.get(action="qualification_updated")
            self.assertNotIn("12345", str(event.details))
            self.assertIn("syndicate_number", event.details["fields"])

    def test_the_reference_is_linked_when_a_verified_business_has_that_phone(self):
        _, bp = make_business("+970599710500", name="مكتب الإعمار")
        with ON:
            data = api(self.worker).patch(URL, {"reference_name": "الإعمار", "reference_phone": "0599710500"},
                                          format="json").json()
        self.assertEqual(data["reference_business"], {"name": "مكتب الإعمار"})

    def test_consents_are_separate_records_and_withdrawing_removes_the_document(self):
        with ON_WITH_DOCUMENTS:
            client = api(self.worker)
            r = client.post(URL + "document/", {"file": png_file()}, format="multipart")
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["error"], "consent")
            client.post(URL + "consents/", {"kind": "DOCUMENT_UPLOAD", "given": True}, format="json")
            r = client.post(URL + "document/", {"file": png_file()}, format="multipart")
            self.assertEqual(r.status_code, 201, r.content[:300])
            self.assertEqual(r.json()["document"]["content_type"], "image/png")
            self.assertEqual(client.get(URL + "document/").status_code, 200)
            client.post(URL + "consents/", {"kind": "CANDIDATE_VISIBILITY", "given": True}, format="json")
            client.post(URL + "consents/", {"kind": "DOCUMENT_UPLOAD", "given": False}, format="json")
            rows = list(QualificationConsent.objects.filter(worker=self.worker).values_list("kind", "given"))
            self.assertEqual(rows, [("DOCUMENT_UPLOAD", True), ("CANDIDATE_VISIBILITY", True), ("DOCUMENT_UPLOAD", False)])
            self.assertFalse(WorkerQualification.objects.get(worker=self.worker).document)
            self.assertTrue(services.consent_given(self.worker, ConsentKind.CANDIDATE_VISIBILITY))
            self.assertFalse(services.consent_given(self.worker, ConsentKind.DOCUMENT_UPLOAD))
            self.assertEqual(AuditEvent.objects.filter(action="qualification_consent_given").count(), 2)
            self.assertEqual(AuditEvent.objects.filter(action="qualification_consent_withdrawn").count(), 1)
        # the app's own consent is untouched
        from accounts.consent import CONSENT_VERSION
        self.assertEqual(CONSENT_VERSION, 2)

    def test_upload_is_gone_while_documents_are_off_even_with_consent(self):
        with ON:
            client = api(self.worker)
            client.post(URL + "consents/", {"kind": "DOCUMENT_UPLOAD", "given": True}, format="json")
            r = client.post(URL + "document/", {"file": png_file()}, format="multipart")
            self.assertEqual(r.status_code, 410)

    def test_other_roles_cannot_use_the_worker_endpoints(self):
        business_user, _ = make_business("+970599710600")
        with ON:
            self.assertEqual(api(business_user).get(URL).status_code, 403)
            self.assertEqual(api(make_funder()).get(URL).status_code, 403)
            self.assertEqual(api(make_admin()).get(URL).status_code, 403)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class VisibilityTests(TestCase):
    """The document is visible only to members of an institution whose programme lists the worker, and to the admin.
    Never to hosts, donors, another institution, or another worker."""

    @classmethod
    def setUpTestData(cls):
        cls.worker = make_worker("+970599720001", name="مهندس")
        cls.other_worker = make_worker("+970599720002")
        cls.programme = make_placement_programme()
        cls.eligible = list_worker(cls.programme, cls.worker)
        cls.manager = make_member(cls.programme, MemberRole.MANAGER, email="m@one.org")
        cls.me = make_member(cls.programme, MemberRole.ME, email="me@one.org")
        cls.finance = make_member(cls.programme, MemberRole.FINANCE, email="f@one.org")
        other = make_placement_programme(institution=Institution.objects.create(name="مؤسسة أخرى"))
        cls.other_manager = make_member(other, MemberRole.MANAGER, email="m@two.org")
        cls.host_user, cls.host = make_business("+970599720100")
        cls.funder = make_funder()
        cls.admin = make_admin()

    def setUp(self):
        with ON_WITH_DOCUMENTS:
            client = api(self.worker)
            client.post(URL + "consents/", {"kind": "DOCUMENT_UPLOAD", "given": True}, format="json")
            self.assertEqual(client.post(URL + "document/", {"file": png_file()}, format="multipart").status_code, 201)
        self.doc_url = reverse("programmes:qualification-document", args=[self.eligible.pk])
        self.page_url = reverse("programmes:qualification", args=[self.eligible.pk])

    def test_listing_institution_manager_and_me_see_the_page_and_the_document(self):
        with ON_WITH_DOCUMENTS:
            for member in (self.manager, self.me):
                self.client.logout()
                sign_in_member(self.client, member)
                page = self.client.get(self.page_url)
                self.assertEqual(page.status_code, 200)
                self.assertIn("cert.png", page.content.decode())
                self.assertNotIn("+970", page.content.decode())  # no phones, ever
                self.assertNotIn("0599", page.content.decode())
                r = self.client.get(self.doc_url)
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r["Content-Type"], "image/png")
        self.assertTrue(AuditEvent.objects.filter(action="qualification_document_viewed", details__viewer="institution").exists())

    def test_finance_of_the_same_institution_cannot(self):
        with ON_WITH_DOCUMENTS:
            sign_in_member(self.client, self.finance)
            self.assertEqual(self.client.get(self.page_url).status_code, 403)
            self.assertEqual(self.client.get(self.doc_url).status_code, 403)

    def test_another_institution_cannot(self):
        with ON_WITH_DOCUMENTS:
            sign_in_member(self.client, self.other_manager)
            self.assertEqual(self.client.get(self.page_url).status_code, 404)  # not its programme's row
            self.assertEqual(self.client.get(self.doc_url).status_code, 404)
            self.assertFalse(services.may_see_document(self.other_manager.user, self.worker))

    def test_the_host_cannot(self):
        with ON_WITH_DOCUMENTS:
            self.assertFalse(services.may_see_document(self.host_user, self.worker))
            self.assertEqual(api(self.host_user).get(URL + "document/").status_code, 403)
            r = self.client.get(self.doc_url)  # the portal: not signed in as an institution
            self.assertEqual(r.status_code, 302)

    def test_the_donor_cannot(self):
        with ON_WITH_DOCUMENTS:
            self.assertFalse(services.may_see_document(self.funder, self.worker))
            self.assertEqual(api(self.funder).get(URL + "document/").status_code, 403)

    def test_another_worker_cannot(self):
        with ON_WITH_DOCUMENTS:
            self.assertFalse(services.may_see_document(self.other_worker, self.worker))
            self.assertEqual(api(self.other_worker).get(URL + "document/").status_code, 404)  # only their own, which is empty

    def test_the_admin_can(self):
        with ON_WITH_DOCUMENTS:
            self.assertTrue(services.may_see_document(self.admin, self.worker))

    def test_the_worker_who_is_not_listed_any_more_is_not_visible(self):
        with ON_WITH_DOCUMENTS:
            sign_in_member(self.client, self.manager)
            self.eligible.delete()
            self.assertEqual(self.client.get(self.doc_url).status_code, 404)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class TrustLevelTests(PanelBase):

    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599730001")
        self.programme = make_placement_programme(start=timezone.localdate() - datetime.timedelta(days=20))
        self.eligible = list_worker(self.programme, self.worker)
        self.manager = make_member(self.programme, MemberRole.MANAGER, email="m@three.org")
        self.me = make_member(self.programme, MemberRole.ME, email="me@three.org")
        self.finance = make_member(self.programme, MemberRole.FINANCE, email="f@three.org")
        with ON:
            api(self.worker).patch(URL, {"speciality": "ENGINEERING", "education_level": "BACHELOR"}, format="json")
        self.q = WorkerQualification.objects.get(worker=self.worker)

    def test_document_checked_is_per_programme_with_who_and_when_and_needs_no_file(self):
        with ON:
            sign_in_member(self.client, self.me)
            url = reverse("programmes:qualification", args=[self.eligible.pk])
            page = self.client.get(url).content.decode()
            self.assertIn("رفع المستندات في التطبيق متوقف حاليًا", page)
            self.assertIn("وَثْب لا يحتفظ بالشهادة", page)
            r = self.client.post(url, {"action": "check", "note": "شهادة الجامعة الإسلامية"})
            self.assertEqual(r.status_code, 302)
            check = QualificationCheck.objects.get(qualification=self.q, programme=self.programme)
            self.assertEqual(check.checked_by, self.me.user)
            self.assertEqual(check.note, "شهادة الجامعة الإسلامية")
            self.assertTrue(AuditEvent.objects.filter(action="qualification_checked", actor=self.me.user).exists())
            trust = api(self.worker).get(URL).json()["trust"]
            self.assertEqual(trust["document_checked"][0]["programme_id"], self.programme.pk)
            self.assertEqual(trust["document_checked"][0]["by_role"], "ME")
            # idempotent, then removable
            self.client.post(url, {"action": "check"})
            self.assertEqual(QualificationCheck.objects.count(), 1)
            self.client.post(url, {"action": "uncheck"})
            self.assertEqual(QualificationCheck.objects.count(), 0)
            self.assertTrue(AuditEvent.objects.filter(action="qualification_check_removed").exists())

    def test_finance_cannot_check(self):
        with ON:
            sign_in_member(self.client, self.finance)
            url = reverse("programmes:qualification", args=[self.eligible.pk])
            self.assertEqual(self.client.post(url, {"action": "check"}).status_code, 403)
            self.assertEqual(QualificationCheck.objects.count(), 0)

    def test_the_admin_checks_from_the_worker_page(self):
        with ON:
            self.sign_in()
            url = f"/ops/people/workers/{self.worker.worker_profile.pk}/"
            page = self.client.get(url).content.decode()
            self.assertIn('id="qualification"', page)
            self.assertIn(self.programme.name, page)
            r = self.client.post(url, {"action": "check", "programme": self.programme.pk})
            self.assertEqual(r.status_code, 302)
            check = QualificationCheck.objects.get()
            self.assertEqual(check.checked_by, self.admin)
            self.assertEqual(services.trust(self.q)["document_checked"][0]["by_role"], "WATHB")

    def test_proven_by_work_counts_verified_days_in_the_speciality_category(self):
        _, bp = make_business("+970599730100")
        today = timezone.localdate()
        from wages.models import ProofLevel, WageObligationStatus
        for i, (status, proof) in enumerate(((WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK),
                                             (WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK),
                                             (WageObligationStatus.VERIFIED_PAID, ProofLevel.ADMIN_PHONE),
                                             (WageObligationStatus.DUE, ""))):
            task = make_day(self.programme, bp, self.worker, today - datetime.timedelta(days=i + 1), status, proof)
            task.job.category = "CONSTRUCTION"  # ENGINEERING proves by CONSTRUCTION days (the seed)
            task.job.save(update_fields=["category"])
        other = make_day(self.programme, bp, self.worker, today - datetime.timedelta(days=9),
                         WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK)
        other.job.category = "CLEANING"
        other.job.save(update_fields=["category"])
        self.assertEqual(services.proven_days(self.q), 2)
        Speciality.objects.filter(code="ENGINEERING").update(category="")
        self.q.refresh_from_db()
        self.assertEqual(services.proven_days(self.q), 0)
