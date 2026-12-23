"""Task 2: the demo service as a test environment for the iPhone app — app logins in the seed, simulate-week
(DEMO_MODE only), demo_mode in the app config, and the default share payment texts by funding path."""
import datetime
from pathlib import Path

from django.conf import settings
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import BusinessProfile, Role, User
from audit.models import AuditEvent
from programmes import ledger as L
from programmes import services
from programmes.admin_api import DEFAULT_SHARE_METHOD
from programmes.management.commands import seed_org_demo as demo
from programmes.models import Eligibility, FundingPath, Institution, InstitutionKind, Programme
from programmes.summary import summary
from programmes.tests.helpers import HASH_KEY, make_business, make_programme, make_worker

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
APP_LOGINS = {"admin": ("+970599800001", "admin-demo-password"), "business": ("+970599800002", "business-demo-pass"),
              "worker": ("+970599800003", "worker-demo-password")}


def bearer(user):
    return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SeedAppLoginTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.programme = demo.build("جمعية", "m@wathb.invalid", "manager-password-x", demo.DEFAULT_PROGRAMME_NAME,
                                   "f@wathb.invalid", "finance-password-x", APP_LOGINS)

    def test_every_role_signs_in_with_phone_and_password(self):
        for role, (phone, password) in APP_LOGINS.items():
            with self.subTest(role=role):
                local = "0" + phone[4:]  # as typed in the app
                r = self.client.post("/api/v1/auth/login/", {"phone": local, "password": password}, format="json")
                self.assertEqual(r.status_code, 200, r.data)
                user = User.objects.get(phone=phone)
                self.assertEqual(user.role, {"admin": Role.ADMIN, "business": Role.BUSINESS, "worker": Role.WORKER}[role])
        self.assertEqual(User.objects.get(phone=APP_LOGINS["business"][0]).business_profile.legal_name, "مخبز السنابل")
        worker = User.objects.get(phone=APP_LOGINS["worker"][0])
        self.assertTrue(worker.worker_profile.is_test)
        self.assertTrue(all(d.kind == L.VERIFIED for d in L.days(self.programme) if d.worker_id == worker.pk))

    def test_businesses_and_numbers(self):
        rows = {b.legal_name: (b.category, b.capacity) for b in BusinessProfile.objects.all()}
        self.assertEqual(rows["مخبز السنابل"], ("FOOD", 2))
        self.assertEqual(rows["مستودع البيدر"], ("LOADING", 3))
        free = BusinessProfile.objects.filter(category="CONSTRUCTION", programme_memberships__isnull=True)
        self.assertEqual(sorted(free.values_list("capacity", flat=True)), [3, 5, 8, 10])  # in no programme
        s = summary(self.programme)
        self.assertEqual((s["days"]["total"], s["days"]["verified"], s["support_due"]["amount"],
                          s["support_paid"]["amount"]), (113, 104, 208000, 156000))
        admin = User.objects.get(phone=APP_LOGINS["admin"][0])
        later = make_programme(start=TODAY + 5 * DAY, category="CONSTRUCTION")
        names = [r["name"] for r in self.client.get(f"/api/v1/admin/programmes/{later.pk}/suggested-businesses/",
                                                    **bearer(admin)).data]
        # the four new ones, the carpentry workshop (fund ones overlap) and the sample's three construction workshops,
        # whose programme ended on 18 Dec 2026 (programmes/sample_seed.py)
        self.assertEqual(len(names), 8)


    def test_the_fund_is_seeded(self):
        from fund import services as fund_services
        from fund.models import Campaign, Donation, OutboxEmail
        campaign = Campaign.objects.get()
        self.assertEqual((campaign.status, campaign.fund.kind, campaign.currency), ("LIVE", "WATHB_FUND", "USD"))
        self.assertEqual(Donation.objects.count(), 20)
        self.assertEqual(sorted(set(Donation.objects.values_list("currency", flat=True))), ["AUD", "EUR", "GBP", "USD"])
        self.assertEqual(Donation.objects.filter(transfer__isnull=True).count(), 4)  # in transit
        self.assertGreater(fund_services.balance("CONSTRUCTION"), 0)
        self.assertGreater(fund_services.unassigned_total(), 0)
        self.assertEqual(OutboxEmail.objects.count(), 20)

    def test_the_first_fund_check_activates_one_programme(self):
        from fund import services as fund_services
        from fund import weekly
        from fund.models import CheckTrigger, ProgrammeWeek
        from programmes.models import Programme
        week = datetime.date(2026, 11, 28)
        quorums = {p.name: weekly.quorum(p, week)[0]
                   for p in Programme.objects.filter(funding_path="FUND", category="CONSTRUCTION")}
        self.assertEqual(sorted(quorums.values()), [96_000, 432_000])
        balance = fund_services.balance("CONSTRUCTION")
        self.assertLess(96_000, balance)
        self.assertGreater(432_000, balance)
        check, _ = weekly.run_check(week, CheckTrigger.DEMO)
        self.assertEqual([pw.reserved for pw in ProgrammeWeek.objects.all()], [96_000])
        self.assertEqual(fund_services.balance("CONSTRUCTION"), balance - 96_000)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SimulateWeekTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599810001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.programme = make_programme(start=TODAY - 20 * DAY, weeks=4, eligibility=Eligibility.OPEN,
                                        operating_days_per_week=3, category="CONSTRUCTION")
        self.small = self.business("+970599810002", "ورشة صغيرة", capacity=1)
        self.big = self.business("+970599810003", "ورشة كبيرة", capacity=2)
        self.real = self.business("+970599810004", "منشأة حقيقية", capacity=2, is_test=False)
        make_worker("+970599810005", is_test=True)

    def business(self, phone, name, capacity, is_test=True):
        _, b = make_business(phone, name=name, is_test=is_test)
        b.capacity, b.category = capacity, "CONSTRUCTION"
        b.save(update_fields=["capacity", "category"])
        services.add_business(self.programme, b, self.programme.start_date)
        return b

    def post(self, body):
        return self.client.post("/api/v1/admin/demo/simulate-week/", body, format="json", **bearer(self.admin))

    def test_refused_outside_demo_mode(self):
        self.assertFalse(getattr(settings, "DEMO_MODE", False))
        r = self.post({"programme": self.programme.pk})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(AuditEvent.objects.filter(action="demo_week_simulated").exists())

    @override_settings(DEMO_MODE=True)
    def test_one_week_within_each_cap(self):
        r = self.post({"programme": self.programme.pk})
        self.assertEqual(r.status_code, 201, r.data)
        # 3 operating days (Saturday to Monday): the first week with one inside the programme, Fridays never.
        first_week = datetime.date.fromisoformat(r.data["week_start"])
        self.assertIn(first_week, L.programme_weeks(self.programme))
        self.assertTrue(all(datetime.date.fromisoformat(d).weekday() in (5, 6, 0) for d in r.data["dates"]))
        by_name = {b["name"]: b["days"] for b in r.data["businesses"]}
        dates = len(r.data["dates"])
        self.assertEqual(by_name, {"ورشة صغيرة": min(1 * dates, 3), "ورشة كبيرة": min(2 * dates, 6)})  # cap = capacity × 3
        days = L.days(self.programme)
        self.assertEqual(len(days), r.data["days_created"])
        self.assertTrue(all(d.kind == L.VERIFIED for d in days))
        self.assertEqual(len(days), len({(d.worker_id, d.work_date) for d in days}))
        workers = User.objects.filter(pk__in={d.worker_id for d in days})
        self.assertTrue(all(w.worker_profile.is_test for w in workers))
        self.assertTrue(AuditEvent.objects.filter(action="demo_week_simulated", actor=self.admin).exists())
        self.assertNotIn("منشأة حقيقية", by_name)
        # Pseudonyms in the OPEN programme, and the next call fills the next week.
        self.assertEqual(summary(self.programme)["days"]["verified"], len(days))
        nxt = self.post({"programme": self.programme.pk})
        self.assertEqual(nxt.data["week_start"], (first_week + 7 * DAY).isoformat())

    @override_settings(DEMO_MODE=True)
    def test_no_started_week_left(self):
        future = make_programme(start=TODAY + 10 * DAY, eligibility=Eligibility.OPEN)
        self.assertEqual(self.post({"programme": future.pk}).status_code, 400)
        self.assertEqual(self.post({"programme": 999999}).status_code, 404)


class AppConfigTests(APITestCase):
    def test_demo_mode_only_on_the_demo_service(self):
        self.assertNotIn("demo_mode", self.client.get("/api/v1/app/config/").data)
        with override_settings(DEMO_MODE=True):
            self.assertIs(self.client.get("/api/v1/app/config/").data["demo_mode"], True)
        settings_dir = Path(settings.BASE_DIR) / "yawmiyati" / "settings"
        for name in ("base.py", "production.py"):
            self.assertNotIn("DEMO_MODE", (settings_dir / name).read_text())


class DefaultShareMethodTests(APITestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599820001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)

    def create(self, institution, **extra):
        body = {"name": "برنامج", "institution": institution.pk, "category": "FOOD",
                "start_date": (TODAY + 10 * DAY).isoformat(), "end_date": (TODAY + 37 * DAY).isoformat(),
                "reference_daily_wage": 4000, "support_per_day": 2000, "support_budget": 100000, **extra}
        return self.client.post("/api/v1/admin/programmes/", body, format="json", **bearer(self.admin))

    def test_three_texts_by_path(self):
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        association = Institution.objects.create(name="جمعية")
        expected = {
            FundingPath.FUND: "يدفع صندوق وَثْب حصة الدعم لكل منشأة أسبوعيًا من حساب الحملات المخصص، بعد كشف الأيام الموثّقة.",
            FundingPath.INSTITUTION_INDIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من تمويل مانحها، بعد كشف الأيام الموثّقة.",
            FundingPath.INSTITUTION_DIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من ميزانيتها، بعد كشف الأيام الموثّقة.",
        }
        self.assertEqual(DEFAULT_SHARE_METHOD, expected)
        for path, institution in ((FundingPath.FUND, fund), (FundingPath.INSTITUTION_INDIRECT, association),
                                  (FundingPath.INSTITUTION_DIRECT, association)):
            with self.subTest(path=path):
                r = self.create(institution, funding_path=path, share_payment_method="")
                self.assertEqual(r.status_code, 201, r.data)
                self.assertEqual(r.data["share_payment_method"], expected[path])

    def test_an_existing_text_is_kept_and_an_emptied_one_gets_the_default(self):
        association = Institution.objects.create(name="جمعية")
        r = self.create(association, share_payment_method="نص الجهة الخاص")
        self.assertEqual(r.data["share_payment_method"], "نص الجهة الخاص")
        url = f"/api/v1/admin/programmes/{r.data['id']}/"
        kept = self.client.patch(url, {"name": "اسم آخر"}, format="json", **bearer(self.admin))
        self.assertEqual(kept.data["share_payment_method"], "نص الجهة الخاص")
        emptied = self.client.patch(url, {"share_payment_method": ""}, format="json", **bearer(self.admin))
        self.assertEqual(emptied.data["share_payment_method"], DEFAULT_SHARE_METHOD[FundingPath.INSTITUTION_INDIRECT])
        self.assertEqual(Programme.objects.get(pk=r.data["id"]).share_payment_method,
                         DEFAULT_SHARE_METHOD[FundingPath.INSTITUTION_INDIRECT])


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SeedDonorTests(APITestCase):
    DONOR = ("demo.donor@example.com", "WTHB-DEM0-2026")

    @classmethod
    def setUpTestData(cls):
        demo.build("جمعية", "m@wathb.invalid", "manager-password-x", demo.DEFAULT_PROGRAMME_NAME,
                   "f@wathb.invalid", "finance-password-x", APP_LOGINS, donor=cls.DONOR)

    def test_the_demo_donor_signs_in_and_sees_a_partly_used_donation(self):
        from fund.attribution import load
        from fund.models import Donation, OutboxEmail
        email, code = self.DONOR
        donations = list(Donation.objects.filter(donor__email=email).order_by("donated_at"))
        self.assertEqual([d.category for d in donations], ["CONSTRUCTION", ""])
        uses, _ = load()
        used = uses[donations[0].pk]
        self.assertTrue(0 < used.used < used.credited)  # partly used by the seeded 28 Nov week
        self.assertEqual(used.weeks, [datetime.date(2026, 11, 28)])
        self.assertFalse(OutboxEmail.objects.filter(body__contains=code).exists())  # never emailed
        r = self.client.post("/donor/login/", {"email": email, "code": code.lower()})
        self.assertRedirects(r, "/donor/choose/", fetch_redirect_response=False)
        options = self.client.get("/donor/choose/").content.decode()
        self.assertIn("Construction", options)
        self.assertIn("Cleaning", options)
        self.client.post("/donor/choose/", {"donation": donations[1].pk, "category": "CLEANING"})
        portal = self.client.get("/donor/").content.decode()
        self.assertIn("Being paid as wages", portal)
        self.assertIn("…2026", portal)
