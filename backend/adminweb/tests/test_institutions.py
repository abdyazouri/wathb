"""«المؤسسات والمراقبون» in the admin web panel: institutions, members and their one-time links (shown once, never
kept), observers (created through the API's own serializer, changed, deactivated after a question with the name,
reactivated, re-linked), each writing the same audit event as the API."""
import datetime

from django.utils import timezone
from rest_framework.test import APIClient

from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from observers.models import ObserverProfile
from programmes.models import Institution, InstitutionMember

FIELDS = ("actor_id", "action", "model_name", "details")
LATER = (timezone.localdate() + datetime.timedelta(days=90)).isoformat()


class Base(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def last_two(self, action):
        return [{k: e[k] for k in FIELDS} for e in
                AuditEvent.objects.filter(action=action).order_by("timestamp").values(*FIELDS)][-2:]


class InstitutionTests(Base):
    def test_add_an_institution_and_see_it(self):
        r = self.client.post("/ops/institutions/", {"name": "جمعية الأمل", "kind": "ASSOCIATION", "notes": "شريك"})
        inst = Institution.objects.get(name="جمعية الأمل")
        self.assertEqual(r["Location"], f"/ops/institutions/{inst.pk}/")
        self.assertContains(self.client.get("/ops/institutions/"), "جمعية الأمل")
        self.assertEqual(self.client.post("/ops/institutions/", {"name": "", "kind": "ASSOCIATION"}).status_code, 400)
        self.api.post("/api/v1/admin/institutions/", {"name": "جمعية الأمل", "kind": "ASSOCIATION"}, format="json")
        web, app = self.last_two("institution_created")
        self.assertEqual(web, app)

    def test_a_member_and_a_new_link_shown_once(self):
        inst = Institution.objects.create(name="جمعية", kind="ASSOCIATION")
        url = f"/ops/institutions/{inst.pk}/"
        r = self.client.post(url, {"action": "member", "display_name": "هدى", "email": "huda@example.org", "role": "MANAGER",
                                   "language": "ar"})
        link = r.context["link"]["url"]
        self.assertContains(r, link)
        self.assertNotIn(link, str(dict(self.client.session)))
        self.assertNotContains(self.client.get(url), link)
        member = InstitutionMember.objects.get()
        self.assertContains(self.client.post(url, {"action": "member", "display_name": "هدى", "email": "huda@example.org",
                                                   "role": "MANAGER"}), "يوجد حساب بهذا البريد", status_code=400)
        r = self.client.post(url, {"action": "link", "member": member.pk})
        self.assertNotEqual(r.context["link"]["url"], link)
        self.api.post(f"/api/v1/admin/institutions/{inst.pk}/members/{member.pk}/new-link/")
        web, app = self.last_two("institution_member_link_issued")
        self.assertEqual(web, app)
        self.assertNotIn("http", str(AuditEvent.objects.values_list("details", flat=True)))


class ObserverTests(Base):
    URL = "/ops/observers/"

    def create(self, **extra):
        return self.client.post(self.URL, {"action": "create", "name": "Sara", "organisation": "Tech for Palestine",
                                           "email": "sara@example.org", "level": "pseudonymised", "language": "en",
                                           "expires_at": LATER, **extra})

    def test_create_through_the_apis_rules_with_a_link_shown_once(self):
        r = self.create(email="not-an-email")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(ObserverProfile.objects.exists())
        r = self.create()
        link = r.context["link"]["url"]
        self.assertContains(r, link)
        self.assertNotIn(link, str(dict(self.client.session)))
        self.assertEqual(ObserverProfile.objects.get().level, "pseudonymised")
        self.api.post("/api/v1/admin/observers/", {"name": "Omar", "organisation": "T4P", "email": "omar@example.org",
                                                   "level": "pseudonymised", "language": "en", "expires_at": LATER},
                      format="json")
        web, app = self.last_two("observer_created")
        self.assertEqual(web, app)

    def test_change_deactivate_with_the_name_reactivate_relink(self):
        self.create()
        o = ObserverProfile.objects.get()
        later = (timezone.localdate() + datetime.timedelta(days=120)).isoformat()
        self.client.post(self.URL, {"action": "update", "observer": o.pk, "expires_at": later, "level": "aggregate"})
        o.refresh_from_db()
        self.assertEqual((o.expires_at.isoformat(), o.level), (later, "aggregate"))
        r = self.client.post(self.URL, {"action": "deactivate", "observer": o.pk})
        ask = r.context["ask"]
        self.assertIn("إيقاف حساب Sara (Tech for Palestine)؟", ask["question"])
        self.assertTrue(ObserverProfile.objects.get().user.is_active)
        self.client.post(self.URL, {"action": "deactivate", "confirm": "1", "token": ask["token"], "observer": o.pk})
        self.assertFalse(ObserverProfile.objects.get().user.is_active)
        self.client.post(self.URL, {"action": "activate", "observer": o.pk})
        self.assertTrue(ObserverProfile.objects.get().user.is_active)
        r = self.client.post(self.URL, {"action": "link", "observer": o.pk})
        self.assertIn("http", r.context["link"]["url"])
        self.api.patch(f"/api/v1/admin/observers/{o.pk}/", {"is_active": True}, format="json")
        web, app = self.last_two("observer_updated")  # reactivated: the panel, then the API (true to true)
        self.assertEqual((web["details"]["changes"]["is_active"], app["details"]["changes"]["is_active"]),
                         ([False, True], [True, True]))
        self.api.post(f"/api/v1/admin/observers/{o.pk}/link/")
        web, app = self.last_two("observer_link_issued")
        self.assertEqual(web, app)
        self.assertEqual(self.client.post(self.URL, {"action": "link", "observer": "x"}).status_code, 404)
