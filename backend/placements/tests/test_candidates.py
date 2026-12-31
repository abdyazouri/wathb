"""Section 7, candidates: the pool is workers who consented to be visible (off by default), ticking goes through the
existing eligible-worker service, nothing orders workers by any qualification field, and the specialities are
admin-managed."""
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from audit.models import AuditEvent
from placements import services
from placements.models import ConsentKind, Speciality
from placements.tests.helpers import (
    ON, api, list_worker, make_admin, make_member, make_placement_programme, make_programme, make_worker, sign_in_member,
)
from programmes import services as programme_services
from programmes.models import EligibleWorker, MemberRole
from programmes.tests.helpers import HASH_KEY

URL = "/api/v1/workers/qualification/"


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class CandidateTests(TestCase):

    def setUp(self):
        self.programme = make_placement_programme()
        self.manager = make_member(self.programme, MemberRole.MANAGER, email="m@c.org")
        self.me = make_member(self.programme, MemberRole.ME, email="me@c.org")
        self.silent = make_worker("+970599740001", name="صامت")
        self.visible = make_worker("+970599740002", name="ظاهر")
        self.visible_later = make_worker("+970599740003", name="ظاهر ثانٍ")
        self.listed = make_worker("+970599740004", name="مدرج")
        with ON:
            for w in (self.silent, self.visible, self.visible_later, self.listed):
                api(w).patch(URL, {"speciality": "ENGINEERING"}, format="json")
            for w in (self.visible, self.visible_later, self.listed):
                api(w).post(URL + "consents/", {"kind": "CANDIDATE_VISIBILITY", "given": True}, format="json")
            list_worker(self.programme, self.listed)

    def test_the_pool_is_consenting_unlisted_workers_in_registration_order(self):
        pool = services.candidate_pool(self.programme)
        self.assertEqual([q.worker for q in pool], [self.visible, self.visible_later])
        with ON:
            api(self.visible).post(URL + "consents/", {"kind": "CANDIDATE_VISIBILITY", "given": False}, format="json")
        self.assertEqual([q.worker for q in services.candidate_pool(self.programme)], [self.visible_later])

    def test_the_page_lists_candidates_without_phones_and_ignores_ordering_parameters(self):
        with ON:
            sign_in_member(self.client, self.manager)
            r = self.client.get(reverse("programmes:candidates"))
            self.assertEqual(r.status_code, 200)
            html = r.content.decode()
            self.assertLess(html.index("ظاهر</td>"), html.index("ظاهر ثانٍ"))
            self.assertIn("<td>الهندسة</td>", html)  # the speciality saved from the phone («مؤهلي») reaches the page
            self.assertNotIn("0599", html)
            self.assertNotIn("+970", html)
            for query in ("?ordering=-years_experience", "?sort=education_level", "?order=proven"):
                same = self.client.get(reverse("programmes:candidates") + query).content.decode()
                self.assertLess(same.index("ظاهر</td>"), same.index("ظاهر ثانٍ"), query)
            self.assertIn("المرشَّحون", self.client.get(reverse("programmes:dashboard")).content.decode())

    def test_ticking_goes_through_the_eligible_worker_service(self):
        with ON:
            sign_in_member(self.client, self.manager)
            with mock.patch.object(programme_services, "import_workers", wraps=programme_services.import_workers) as spy:
                r = self.client.post(reverse("programmes:candidates"),
                                     {"worker": [str(self.visible.pk), str(self.silent.pk), "not-a-uuid"]})
            self.assertEqual(r.status_code, 302)
            self.assertEqual(spy.call_count, 1)  # the silent worker is not in the pool: never sent to the service
            row = EligibleWorker.objects.get(programme=self.programme, worker=self.visible)
            self.assertEqual(row.reference, "candidate")
            self.assertIsNotNone(row.matched_at)
            self.assertFalse(EligibleWorker.objects.filter(programme=self.programme, worker=self.silent).exists())
            self.assertTrue(AuditEvent.objects.filter(action="eligible_workers_imported", actor=self.manager.user).exists())
            self.assertTrue(AuditEvent.objects.filter(action="candidate_ticked").exists())
            self.assertEqual([q.worker for q in services.candidate_pool(self.programme)], [self.visible_later])

    def test_only_the_manager_and_only_a_placement_programme(self):
        with ON:
            sign_in_member(self.client, self.me)
            self.assertEqual(self.client.get(reverse("programmes:candidates")).status_code, 403)
            self.client.logout()
            daily = make_programme(institution=self.programme.institution)
            manager = make_member(daily, MemberRole.MANAGER, email="m2@c.org")
            sign_in_member(self.client, manager)
            self.assertEqual(self.client.get(reverse("programmes:candidates") + f"?programme={daily.pk}").status_code, 404)

    def test_specialities_are_admin_managed(self):
        admin = make_admin()
        with ON:
            rows = api(admin).get("/api/v1/admin/specialities/").json()
            self.assertEqual([r["code"] for r in rows][:7], ["ENGINEERING", "HEALTH", "EDUCATION", "IT", "ACCOUNTING",
                                                             "ADMINISTRATION", "SKILLED_TRADES"])
            r = api(admin).post("/api/v1/admin/specialities/", {"name_ar": "الصيدلة", "name_en": "Pharmacy"}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:200])
            pk = r.json()["id"]
            self.assertEqual(r.json()["code"], "PHARMACY")
            r = api(admin).patch(f"/api/v1/admin/specialities/{pk}/", {"active": False}, format="json")
            self.assertFalse(r.json()["active"])
            self.assertNotIn("PHARMACY", [s["code"] for s in api(self.visible).get("/api/v1/placements/specialities/").json()])
            self.assertTrue(AuditEvent.objects.filter(action="speciality_stopped").exists())
            self.assertEqual(api(self.visible).post("/api/v1/admin/specialities/", {}, format="json").status_code, 403)
            self.assertEqual(api(self.visible).patch(URL, {"speciality": "PHARMACY"}, format="json").status_code, 400)
