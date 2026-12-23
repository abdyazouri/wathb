"""The admin programme API and the institution API (/api/v1/org/): permissions for every role, validation,
suggested businesses, the summary, payments, sign-in lockout, privacy and the one-time link."""
import datetime
import json
import logging
import re

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role, User
from audit.models import AuditEvent
from programmes import ledger as L
from programmes.management.commands import seed_org_demo as demo
from programmes.models import (
    Eligibility, FundingPath, Institution, InstitutionKind, InstitutionMember, MemberRole, ProgrammeBusiness,
)
from programmes.tests.helpers import HASH_KEY, make_business, make_day, make_programme, make_worker

MANAGER_LOGIN, MANAGER_PASSWORD = "manager@wathb.invalid", "manager-password-tests"
FINANCE_LOGIN, FINANCE_PASSWORD = "finance@wathb.invalid", "finance-password-tests"
TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
W4 = datetime.date(2026, 11, 28)


def bearer(user):
    return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}


class RecordAll(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class ApiTestBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.programme = demo.build("جمعية للاختبار", MANAGER_LOGIN, MANAGER_PASSWORD, demo.DEFAULT_PROGRAMME_NAME,
                                   FINANCE_LOGIN, FINANCE_PASSWORD)
        members = {m.role: m for m in InstitutionMember.objects.filter(institution=cls.programme.institution)
                   .select_related("user")}  # the demo institution's (the sample has its own)
        cls.manager, cls.me, cls.finance = (members[r].user for r in (MemberRole.MANAGER, MemberRole.ME, MemberRole.FINANCE))
        cls.admin = User.objects.create_user("+970599700001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        cls.worker = make_worker("+970599700002")
        cls.business_user, cls.business = make_business("+970599700003", name="منشأة خارج البرنامج")
        cls.observer = User.objects.create(phone="obs-tests-0001", email="observer@wathb.invalid", role=Role.OBSERVER)
        cls.users = {"admin": cls.admin, "MANAGER": cls.manager, "ME": cls.me, "FINANCE": cls.finance,
                     "worker": cls.worker, "business": cls.business_user, "observer": cls.observer}

    def call(self, user, method, url, body=None):
        headers = bearer(user) if user is not None else {}
        return getattr(self.client, method)(url, body if body is not None else {}, format="json", **headers)


class PermissionTests(ApiTestBase):
    def admin_endpoints(self):
        p, i = self.programme.pk, self.programme.institution_id
        member = InstitutionMember.objects.filter(institution_id=i).first().pk
        pb = ProgrammeBusiness.objects.filter(programme=self.programme).first().pk
        return [("get", "/api/v1/admin/institutions/", None), ("post", "/api/v1/admin/institutions/", {"name": "جمعية"}),
                ("get", f"/api/v1/admin/institutions/{i}/", None),
                ("post", f"/api/v1/admin/institutions/{i}/members/", {}),
                ("post", f"/api/v1/admin/institutions/{i}/members/{member}/new-link/", None),
                ("patch", f"/api/v1/admin/businesses/{self.business.pk}/programme-profile/", {"capacity": 2}),
                ("get", "/api/v1/admin/programmes/", None), ("post", "/api/v1/admin/programmes/", {}),
                ("get", f"/api/v1/admin/programmes/{p}/", None), ("patch", f"/api/v1/admin/programmes/{p}/", {}),
                ("get", f"/api/v1/admin/programmes/{p}/suggested-businesses/", None),
                ("post", f"/api/v1/admin/programmes/{p}/businesses/", {}),
                ("post", f"/api/v1/admin/programmes/{p}/businesses/{pb}/leave/", {"left_on": "2026-01-01"}),
                ("get", f"/api/v1/admin/programmes/{p}/summary/", None)]

    def org_endpoints(self):
        p = self.programme.pk
        line = f"{p}-{W4:%Y%m%d}-{self.programme.memberships.first().business_id}"
        return [("get", "/api/v1/org/me/", None, {"MANAGER", "ME", "FINANCE"}),
                ("get", f"/api/v1/org/programmes/{p}/summary/", None, {"MANAGER", "ME", "FINANCE"}),
                ("get", f"/api/v1/org/programmes/{p}/businesses/", None, {"MANAGER", "ME"}),
                ("get", f"/api/v1/org/programmes/{p}/days/", None, {"MANAGER", "ME"}),
                ("get", f"/api/v1/org/programmes/{p}/statements/", None, {"MANAGER", "FINANCE"}),
                ("post", f"/api/v1/org/statement-lines/{line}/payment/", {"reference": ""}, {"FINANCE"}),
                ("post", "/api/v1/org/auth/logout/", {"refresh": "x"}, {"MANAGER", "ME", "FINANCE"})]

    def test_admin_endpoints_only_for_the_admin(self):
        for method, url, body in self.admin_endpoints():
            for name, user in self.users.items():
                with self.subTest(url=url, method=method, user=name):
                    code = self.call(user, method, url, body).status_code
                    if name == "admin":
                        self.assertNotIn(code, (401, 403))
                    else:
                        self.assertEqual(code, 403)
            with self.subTest(url=url, user="anonymous"):
                self.assertEqual(self.call(None, method, url, body).status_code, 401)

    def test_org_endpoints_by_role(self):
        for method, url, body, allowed in self.org_endpoints():
            for name, user in self.users.items():
                with self.subTest(url=url, method=method, user=name):
                    code = self.call(user, method, url, body).status_code
                    if name in allowed:
                        self.assertNotIn(code, (401, 403))
                    else:
                        self.assertEqual(code, 403)
            with self.subTest(url=url, user="anonymous"):
                self.assertEqual(self.call(None, method, url, body).status_code, 401)

    def test_institution_tokens_refused_everywhere_else(self):
        for user in (self.manager, self.me, self.finance):
            for url in ("/api/v1/auth/me/", "/api/v1/jobs/", "/api/v1/assignments/", "/api/v1/wages/",
                        "/api/v1/admin/programmes/", "/api/v1/admin/businesses/", "/api/v1/programmes/support-payments/",
                        "/api/v1/notifications/"):
                with self.subTest(user=user.email, url=url):
                    self.assertEqual(self.call(user, "get", url).status_code, 403)

    def test_another_institutions_programme_is_not_found(self):
        other = make_programme(start=TODAY - 3 * DAY)
        for url in (f"/api/v1/org/programmes/{other.pk}/summary/", f"/api/v1/org/programmes/{other.pk}/days/"):
            self.assertEqual(self.call(self.manager, "get", url).status_code, 404)


class OrgApiTests(ApiTestBase):
    def test_summary_is_the_dashboards(self):
        data = self.call(self.manager, "get", f"/api/v1/org/programmes/{self.programme.pk}/summary/").data
        self.assertEqual(data["days"], {"total": 113, "verified": 104, "other_proof": 5, "pending": 4,
                                        "other_by_proof": {"ADMIN_PHONE": 3, "DISPUTE_RESOLVED": 2},
                                        "awaiting_ack": 2, "open_dispute": 2})
        self.assertEqual(data["wages_paid"]["amount"], 436000)
        self.assertEqual((data["support_due"]["amount"], data["support_paid"]["amount"]), (208000, 156000))
        self.assertEqual(data["budget"]["percent"], 11)
        self.assertEqual(data["workers"], {"listed": 24, "worked": 24, "min_days": 4, "max_days": 5})
        self.assertEqual(data["businesses"], {"active": 6, "participating": 6})
        self.assertEqual([w["verified_days"] for w in data["weeks"]], [27, 23, 28, 26])
        self.assertEqual(data["attention"], {"open_disputes": 2, "unpaid_lines": 6, "unconfirmed_payments": 2,
                                             "not_received": 0, "awaiting_ack": 2, "budget_percent": 11})
        admin = self.call(self.admin, "get", f"/api/v1/admin/programmes/{self.programme.pk}/summary/").data
        self.assertEqual({k: v for k, v in data.items() if k != "programme"}, admin)

    def test_days_filters_and_pseudonyms(self):
        url = f"/api/v1/org/programmes/{self.programme.pk}/days/"
        everything = self.call(self.me, "get", url).data
        self.assertEqual((everything["count"], everything["pages"], len(everything["results"])), (113, 3, 50))
        self.assertTrue(all(re.fullmatch(r"عامل [٠-٩]+", d["worker"]) for d in everything["results"]))
        open_ = self.call(self.me, "get", url + "?status=OPEN_DISPUTE").data
        self.assertEqual(sorted(d["date"] for d in open_["results"]), ["2026-11-24", "2026-11-28"])
        week = self.call(self.me, "get", url + f"?week={W4}").data
        self.assertEqual(week["count"], 30)
        self.assertEqual(self.call(self.me, "get", url + "?status=NOPE").status_code, 400)

    def test_statements_and_finance_payment(self):
        data = self.call(self.finance, "get", f"/api/v1/org/programmes/{self.programme.pk}/statements/?week={W4}").data
        lines = data["weeks"][0]["lines"]
        self.assertEqual((len(lines), data["weeks"][0]["due"]["amount"]), (6, 52000))
        self.assertTrue(all(l["can_pay"] for l in lines))
        target = lines[0]
        url = f"/api/v1/org/statement-lines/{target['id']}/payment/"
        self.assertEqual(self.call(self.manager, "post", url, {"reference": "TRF-1"}).status_code, 403)
        self.assertEqual(self.call(self.finance, "post", url, {"reference": " "}).status_code, 400)
        paid = self.call(self.finance, "post", url, {"reference": "TRF-1"})
        self.assertEqual(paid.status_code, 201)
        self.assertEqual((paid.data["payment"]["amount"], paid.data["payment"]["reference"]),
                         (target["amount_due"], "TRF-1"))
        self.assertIsNotNone(paid.data["statement_line_id"])
        self.assertEqual(self.call(self.finance, "post", url, {"reference": "TRF-2"}).status_code, 409)
        self.assertEqual(self.call(self.finance, "post", "/api/v1/org/statement-lines/1-20200101-1/payment/",
                                   {"reference": "x"}).status_code, 404)
        self.assertTrue(AuditEvent.objects.filter(action="org_payment_recorded").exists())

    def test_login_logout_and_lockout(self):
        url = "/api/v1/org/auth/login/"
        ok = self.client.post(url, {"email": MANAGER_LOGIN, "password": MANAGER_PASSWORD}, format="json")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual((ok.data["member"]["role"], len(ok.data["programmes"])), ("MANAGER", 1))
        headers = {"HTTP_AUTHORIZATION": f"Bearer {ok.data['access']}"}
        self.assertEqual(self.client.get("/api/v1/org/me/", **headers).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/org/auth/logout/", {"refresh": ok.data["refresh"]}, format="json",
                                          **headers).status_code, 200)
        self.assertEqual(self.client.post("/api/v1/org/auth/refresh/", {"refresh": ok.data["refresh"]},
                                          format="json").status_code, 401)
        self.assertEqual(self.client.post(url, {"email": "worker@x.org", "password": "x"}, format="json").status_code, 401)
        for _ in range(5):
            self.assertEqual(self.client.post(url, {"email": FINANCE_LOGIN, "password": "wrong"}, format="json",
                                              REMOTE_ADDR="10.9.9.9").status_code, 401)
        # 5 failures for this email in 15 minutes: locked, even with the right password from another address.
        locked = self.client.post(url, {"email": FINANCE_LOGIN, "password": FINANCE_PASSWORD}, format="json",
                                  REMOTE_ADDR="10.9.9.8")
        self.assertEqual(locked.status_code, 429)
        self.assertTrue(AuditEvent.objects.filter(action="org_login_blocked", details__channel="api").exists())

    def test_web_failures_count_for_the_api_lockout(self):
        for _ in range(5):
            self.client.post("/org/login/", {"email": MANAGER_LOGIN, "password": "wrong"}, REMOTE_ADDR="10.8.8.8")
        r = self.client.post("/api/v1/org/auth/login/", {"email": MANAGER_LOGIN, "password": MANAGER_PASSWORD},
                             format="json", REMOTE_ADDR="10.8.8.9")
        self.assertEqual(r.status_code, 429)

    def test_no_phone_wallet_location_dispute_text_or_provider_reference(self):
        p = self.programme.pk
        texts = []
        for user, url in ((self.manager, "/api/v1/org/me/"), (self.manager, f"/api/v1/org/programmes/{p}/summary/"),
                          (self.manager, f"/api/v1/org/programmes/{p}/businesses/"),
                          (self.manager, f"/api/v1/org/programmes/{p}/statements/"),
                          (self.finance, f"/api/v1/org/programmes/{p}/statements/")):
            texts.append(json.dumps(self.call(user, "get", url).data, ensure_ascii=False))
        for page in range(1, 4):
            texts.append(json.dumps(self.call(self.manager, "get", f"/api/v1/org/programmes/{p}/days/?page={page}").data,
                                    ensure_ascii=False))
        blob = "\n".join(texts)
        for forbidden in ("+970", "059004", "059005", "5900400", "5900500", "JP-DEMO", "wallet", "jawwal",
                          "location", "\"phone\":", "contact_phone", "نص اعتراض", "عامل تجريبي", "transaction_reference"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden.lower(), blob.lower())


class AdminApiTests(ApiTestBase):
    def programme_body(self, **overrides):
        institution = Institution.objects.create(name="جمعية الوفاء")
        body = {"name": "برنامج الخبز", "institution": institution.pk, "category": "FOOD",
                "start_date": (TODAY + 10 * DAY).isoformat(), "end_date": (TODAY + 37 * DAY).isoformat(),
                "reference_daily_wage": 4000, "support_per_day": 2000, "support_budget": 1000000}
        body.update(overrides)
        return body

    def test_institutions_and_members_with_a_one_time_link(self):
        created = self.call(self.admin, "post", "/api/v1/admin/institutions/", {"name": "جمعية النور", "kind": "NGO"})
        self.assertEqual(created.status_code, 201)
        pk = created.data["id"]
        recorder = RecordAll()
        root = logging.getLogger()
        old_level = root.level
        root.addHandler(recorder)
        root.setLevel(logging.DEBUG)
        try:
            member = self.call(self.admin, "post", f"/api/v1/admin/institutions/{pk}/members/",
                               {"name": "مديرة البرنامج", "email": "Lead@Nour.invalid", "role": "MANAGER"})
            fresh = self.call(self.admin, "post",
                              f"/api/v1/admin/institutions/{pk}/members/{member.data['member']['id']}/new-link/")
        finally:
            root.removeHandler(recorder)
            root.setLevel(old_level)
        self.assertEqual((member.status_code, fresh.status_code), (201, 200))
        self.assertEqual(member.data["link_valid_hours"], 48)
        self.assertEqual(member.data["member"]["email"], "lead@nour.invalid")
        links = [member.data["set_password_link"], fresh.data["set_password_link"]]
        self.assertTrue(all("/org/set-password/" in link for link in links))
        tokens = [link.rstrip("/").rsplit("/", 1)[-1] for link in links]
        audit = json.dumps(list(AuditEvent.objects.values_list("details", flat=True)), ensure_ascii=False)
        for secret in links + tokens:
            self.assertFalse(any(secret in m for m in recorder.messages), "link in a log")
            self.assertNotIn(secret, audit)
        self.assertTrue(AuditEvent.objects.filter(action="institution_member_link_issued").exists())
        again = self.call(self.admin, "post", f"/api/v1/admin/institutions/{pk}/members/",
                          {"name": "x", "email": "lead@nour.invalid", "role": "ME"})
        self.assertEqual(again.status_code, 409)
        detail = self.call(self.admin, "get", f"/api/v1/admin/institutions/{pk}/").data
        self.assertEqual([m["role"] for m in detail["members"]], ["MANAGER"])

    def test_create_programme_defaults_and_validation(self):
        r = self.call(self.admin, "post", "/api/v1/admin/programmes/", self.programme_body())
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["funding_path"], r.data["eligibility"], r.data["operating_days_per_week"],
                          r.data["stage"]), (FundingPath.INSTITUTION_INDIRECT, Eligibility.OPEN, 6, "BEFORE_START"))
        self.assertEqual(r.data["support_cap_per_day"]["amount"], 2000)
        self.assertEqual(r.data["worker_visibility"], "pseudonymised")
        for overrides, field in (({"end_date": (TODAY + 5 * DAY).isoformat()}, "end_date"),
                                 ({"support_per_day": 4001}, "support_per_day"),
                                 ({"support_budget": 0}, "support_budget"),
                                 ({"operating_days_per_week": 9}, "operating_days_per_week"),
                                 ({"funding_path": "FUND"}, "funding_path")):
            with self.subTest(field=field):
                bad = self.call(self.admin, "post", "/api/v1/admin/programmes/", self.programme_body(**overrides))
                self.assertEqual(bad.status_code, 400)
                self.assertIn(field, bad.data["errors"])
        missing = self.call(self.admin, "post", "/api/v1/admin/programmes/", {"name": "x"})
        self.assertEqual(missing.status_code, 400)
        self.assertIn("category", missing.data["missing"])
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        r = self.call(self.admin, "post", "/api/v1/admin/programmes/", self.programme_body(institution=fund.pk))
        self.assertEqual((r.status_code, r.data["funding_path"]), (201, FundingPath.FUND))
        self.assertTrue(AuditEvent.objects.filter(action="programme_created").exists())

    def test_patch_before_and_after_the_start(self):
        before = self.call(self.admin, "post", "/api/v1/admin/programmes/", self.programme_body()).data
        url = f"/api/v1/admin/programmes/{before['id']}/"
        r = self.call(self.admin, "patch", url, {"name": "اسم جديد", "support_per_day": 1500, "eligibility": "LIST"})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["name"], r.data["support_cap_per_day"]["amount"], r.data["eligibility"]),
                         ("اسم جديد", 1500, "LIST"))
        self.assertTrue(AuditEvent.objects.filter(action="programme_updated", object_id=str(before["id"])).exists())
        running = make_programme(start=TODAY - 3 * DAY)
        url = f"/api/v1/admin/programmes/{running.pk}/"
        self.assertEqual(self.call(self.admin, "patch", url, {"name": "x"}).data["locked_fields"], ["name"])
        self.assertEqual(self.call(self.admin, "patch", url, {"end_date": running.end_date.isoformat()}).status_code, 400)
        self.assertEqual(self.call(self.admin, "patch", url, {"support_budget": running.support_budget - 1}).status_code, 400)
        ok = self.call(self.admin, "patch", url, {"end_date": (running.end_date + 7 * DAY).isoformat(),
                                                  "support_budget": running.support_budget + 100})
        self.assertEqual(ok.status_code, 200, ok.data)

    def test_suggested_businesses_and_joining(self):
        programme = make_programme(start=TODAY + 10 * DAY, category="FOOD", operating_days_per_week=5, eligibility="OPEN")

        def business(phone, name, category="FOOD", capacity=2, approved=True):
            _, b = make_business(phone, name=name, approved=approved)
            b.category, b.capacity = category, capacity
            b.save(update_fields=["category", "capacity"])
            return b

        busy = business("+970599710001", "مخبز مشغول")
        quiet = business("+970599710002", "مخبز هادئ", capacity=1)
        business("+970599710003", "بلا سعة", capacity=None)
        business("+970599710004", "بقالة", category="RETAIL")
        business("+970599710005", "غير موثقة", approved=False)
        taken = business("+970599710006", "في برنامج آخر")
        old = make_programme(start=TODAY - 20 * DAY, weeks=2)
        from programmes import services
        services.add_business(old, busy, old.start_date)
        for i in range(3):
            make_day(old, busy, make_worker(f"+97059971010{i}"), TODAY - (15 - i) * DAY, "VERIFIED_PAID", "WORKER_ACK")
        services.add_business(make_programme(start=TODAY + 5 * DAY), taken, TODAY + 5 * DAY)
        ours = {"مخبز مشغول", "مخبز هادئ", "بلا سعة", "بقالة", "غير موثقة", "في برنامج آخر"}
        rows = self.call(self.admin, "get", f"/api/v1/admin/programmes/{programme.pk}/suggested-businesses/").data
        self.assertEqual([(r["name"], r["supported_days_30"], r["capacity"]) for r in rows if r["name"] in ours],
                         [("مخبز هادئ", 0, 1), ("مخبز مشغول", 3, 2)])  # (the demo seed's FOOD bakery may follow)

        before = self.call(self.admin, "get", "/api/v1/admin/programmes/suggested-businesses/?category=FOOD"
                           f"&start_date={programme.start_date}&end_date={programme.end_date}").data
        self.assertEqual([(r["name"], r["supported_days_30"]) for r in before if r["name"] in ours],
                         [("مخبز هادئ", 0), ("مخبز مشغول", 3)])  # the same list before the programme exists
        self.assertEqual(self.call(self.admin, "get", "/api/v1/admin/programmes/suggested-businesses/?category=X"
                                   "&start_date=2027-01-01&end_date=2027-01-31").status_code, 400)
        url = f"/api/v1/admin/programmes/{programme.pk}/businesses/"
        refused = self.call(self.admin, "post", url, {"business_ids": [quiet.pk, taken.pk]})
        self.assertEqual(refused.status_code, 400)
        self.assertFalse(ProgrammeBusiness.objects.filter(programme=programme).exists())  # all or none
        added = self.call(self.admin, "post", url, {"business_ids": [quiet.pk, busy.pk]})
        self.assertEqual(added.status_code, 201, added.data)
        caps = {r["name"]: (r["weekly_cap"], r["joined_on"]) for r in added.data}
        self.assertEqual(caps["مخبز هادئ"], (5, programme.start_date.isoformat()))
        self.assertEqual(caps["مخبز مشغول"], (10, programme.start_date.isoformat()))
        after = self.call(self.admin, "get", f"/api/v1/admin/programmes/{programme.pk}/suggested-businesses/").data
        self.assertFalse({r["name"] for r in after} & ours)
        pb = added.data[0]["id"]
        left = self.call(self.admin, "post", f"{url}{pb}/leave/", {"left_on": (TODAY + 20 * DAY).isoformat()})
        self.assertEqual((left.status_code, left.data["left_on"]), (200, (TODAY + 20 * DAY).isoformat()))
        self.assertEqual(self.call(self.admin, "post", f"{url}{pb}/leave/", {}).status_code, 409)

    def test_programme_profile(self):
        url = f"/api/v1/admin/businesses/{self.business.pk}/programme-profile/"
        r = self.call(self.admin, "patch", url, {"category": "CLEANING", "capacity": 3})
        self.assertEqual((r.status_code, r.data["category"], r.data["capacity"]), (200, "CLEANING", 3))
        listed = self.call(self.admin, "get", "/api/v1/admin/businesses/").data
        rows = listed["results"] if isinstance(listed, dict) else listed
        row = next(b for b in rows if b["id"] == self.business.pk)
        self.assertEqual((row["category"], row["capacity"]), ("CLEANING", 3))
        self.assertEqual(self.call(self.admin, "patch", url, {"capacity": 0}).status_code, 400)
        self.assertEqual(self.call(self.admin, "patch", url, {"category": "SPACE"}).status_code, 400)
        self.assertTrue(AuditEvent.objects.filter(action="business_programme_profile_set").exists())
