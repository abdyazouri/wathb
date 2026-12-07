"""The fund's weekly check: quorum, choice, priority, once per week, the lazy trigger across daylight saving,
reserve and release, support only in active weeks, settlement, late days, admin payments, notifications, demo."""
import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role, User
from fund import services, weekly
from fund.models import CheckTrigger, EntryKind, PoolEntry, ProgrammeWeek, ShortfallAlert, WeeklyCheck, WeekStatus
from jobs.models import JobApplication, JobListing
from notifications.models import Notification, NotificationType
from programmes import ledger as L
from programmes import services as programme_services
from programmes.models import FundingPath, Institution, InstitutionKind, Programme
from programmes.tests.helpers import make_business, make_day, make_worker, saturday_on_or_before

GAZA = ZoneInfo("Asia/Gaza")
TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
THIS_SATURDAY = saturday_on_or_before(TODAY)
PAST = THIS_SATURDAY - 21 * DAY  # a week that ended more than seven days ago


class WeeklyBase(APITestCase):
    phone = 0

    def setUp(self):
        self.fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        self.admin = User.objects.create_user("+970599950001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        # The check that is due now has "already run": API calls run due checks lazily, which these tests drive
        # themselves (test_lazy_trigger… covers the lazy path).
        WeeklyCheck.objects.create(target_week=weekly.check_moment()[1], trigger=CheckTrigger.SCHEDULE)

    def business(self, capacity, name="ورشة"):
        WeeklyBase.phone += 1
        _, b = make_business(f"+9705999{WeeklyBase.phone:05d}", name=f"{name} {WeeklyBase.phone}", is_test=True)
        b.capacity, b.category = capacity, "CONSTRUCTION"
        b.save(update_fields=["capacity", "category"])
        return b

    def programme(self, capacities, support=2000, start=None, end=None, days=6, name="برنامج", category="CONSTRUCTION"):
        start = start or PAST - 14 * DAY
        p = Programme.objects.create(
            institution=self.fund, name=name, start_date=start, end_date=end or start + 90 * DAY,
            reference_daily_wage=4000, support_per_day=support, support_cap_per_day=support, support_budget=10_000_000,
            category=category, funding_path=FundingPath.FUND, operating_days_per_week=days,
            share_payment_method="x")
        for c in capacities:
            programme_services.add_business(p, self.business(c), start)
        return p

    def fill(self, amount, category="CONSTRUCTION"):
        services.append_entry(category, EntryKind.CREDIT, amount, note="test")

    def auth(self, user=None):
        return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user or self.admin).access_token}"}


class QuorumTests(WeeklyBase):
    def test_full_and_partial_weeks(self):
        p = self.programme([3, 5], start=PAST, end=PAST + 27 * DAY)
        self.assertEqual(weekly.quorum(p, PAST)[0], 2000 * 8 * 6)
        q, details = weekly.quorum(p, PAST + 7 * DAY)
        self.assertEqual((details["operating_days"], details["worker_days"]), (6, 48))
        mid = self.programme([2], start=PAST + 3 * DAY, end=PAST + 30 * DAY)  # starts on a Tuesday
        self.assertEqual(weekly.quorum(mid, PAST)[0], 2000 * 2 * 3)  # Tuesday, Wednesday, Thursday
        five = self.programme([4], start=PAST, days=5)
        self.assertEqual(weekly.quorum(five, PAST)[0], 2000 * 4 * 5)  # Saturday to Wednesday
        late = self.programme([], start=PAST)
        b = self.business(1)
        programme_services.add_business(late, b, PAST + 2 * DAY)  # joins on Monday
        self.assertEqual(weekly.quorum(late, PAST)[0], 2000 * 1 * 4)
        self.assertEqual(weekly.quorum(self.programme([None]), PAST)[0], 0)


class ChoiceTests(WeeklyBase):
    def cands(self, *rows):
        return [{"programme": SimpleNamespace(pk=i + 1), "quorum": q, "waited": w} for i, (q, w) in enumerate(rows)]

    def test_largest_set_that_fits(self):
        chosen, note = weekly.choose(self.cands((30_000, 0), (26_000, 0), (24_000, 0), (12_000, 0)), 50_000, 3)
        self.assertEqual(sorted(c["quorum"] for c in chosen), [24_000, 26_000])
        self.assertEqual(note, "")

    def test_priority_after_n_checks_then_the_best_fit(self):
        chosen, _ = weekly.choose(self.cands((30_000, 3), (26_000, 0), (24_000, 1), (12_000, 0)), 50_000, 3)
        self.assertEqual([c["quorum"] for c in chosen], [30_000, 12_000])
        chosen, _ = weekly.choose(self.cands((60_000, 5), (10_000, 0)), 50_000, 3)  # does not fit: skipped
        self.assertEqual([c["quorum"] for c in chosen], [10_000])

    def test_tie_prefers_the_longest_waiting(self):
        chosen, _ = weekly.choose(self.cands((20_000, 0), (20_000, 2), (20_000, 1)), 20_000, 3)
        self.assertEqual([c["waited"] for c in chosen], [2])

    def test_more_than_fifteen_is_longest_waiting_first(self):
        rows = [(1_000, i % 3) for i in range(16)]
        chosen, note = weekly.choose(self.cands(*rows), 3_000, 99)
        self.assertEqual(len(chosen), 3)
        self.assertTrue(all(c["waited"] == 2 for c in chosen))
        self.assertIn("longest waiting first", note)


class CheckTests(WeeklyBase):
    def test_one_check_per_week_activates_what_fits_and_notifies_once(self):
        small = self.programme([3, 5], name="صغير")  # 96,000
        big = self.programme([10, 10], support=4000, name="كبير")  # 480,000
        self.fill(100_000)
        worker = make_worker("+970599960001")
        job = JobListing.objects.create(business=small.memberships.first().business, title="t", description="d",
                                        location_address="غزة", location_city="غزة", work_date=TODAY, category="CONSTRUCTION",
                                        start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=4000)
        JobApplication.objects.create(job=job, worker=worker)
        check, created = weekly.run_check(PAST, CheckTrigger.DEMO)
        self.assertTrue(created)
        pw = ProgrammeWeek.objects.get()
        self.assertEqual((pw.programme, pw.status, pw.reserved), (small, WeekStatus.ACTIVE, 96_000))
        self.assertEqual(services.balance("CONSTRUCTION"), 4_000)
        self.assertEqual(weekly.checks_waited(big), 1)
        self.assertEqual(weekly.checks_waited(small), 0)
        log = check.log["categories"][0]
        self.assertEqual((log["balance_before"], log["reserved"], log["balance_after"], log["chosen"]),
                         (100_000, 96_000, 4_000, [small.pk]))
        business_notes = Notification.objects.filter(notification_type=NotificationType.FUND_WEEK_ACTIVATED)
        self.assertEqual(business_notes.count(), 2)
        self.assertIn("يمكنك تشغيل حتى", business_notes.first().body)
        self.assertIn("انشر فرص عمل الأسبوع من التطبيق.", business_notes.first().body)
        worker_notes = Notification.objects.filter(notification_type=NotificationType.SUPPORTED_OPPORTUNITIES)
        self.assertEqual([n.body for n in worker_notes], ["فرص عمل مدعومة في بناء وترميم هذا الأسبوع."])
        again, created = weekly.run_check(PAST, CheckTrigger.ADMIN)
        self.assertFalse(created)
        self.assertEqual((ProgrammeWeek.objects.count(), Notification.objects.count()), (1, 3))
        with self.assertRaises(services.FundError):
            weekly.run_check(PAST + DAY, CheckTrigger.DEMO)  # not a Saturday

    def test_lazy_trigger_wednesday_1800_gaza_across_daylight_saving(self):
        self.programme([2])
        self.fill(1_000_000)
        summer, winter = datetime.date(2026, 10, 14), datetime.date(2026, 11, 11)  # both Wednesdays
        offsets = {d: datetime.datetime.combine(d, datetime.time(12), tzinfo=GAZA).utcoffset() for d in (summer, winter)}
        self.assertNotEqual(offsets[summer], offsets[winter])  # one in daylight saving time, one not
        for day in (summer, winter):
            with self.subTest(day=day):
                target = day + 3 * DAY
                before = datetime.datetime.combine(day, datetime.time(17, 59), tzinfo=GAZA).astimezone(datetime.timezone.utc)
                at = datetime.datetime.combine(day, datetime.time(18, 0), tzinfo=GAZA).astimezone(datetime.timezone.utc)
                self.assertEqual(weekly.check_moment(before)[1], target - 7 * DAY)
                self.assertEqual(weekly.check_moment(at)[1], target)
                WeeklyCheck.objects.get_or_create(target_week=target - 7 * DAY, defaults={"trigger": "DEMO"})
                weekly.lazy(before)
                self.assertFalse(WeeklyCheck.objects.filter(target_week=target).exists())
                weekly.lazy(at)
                self.assertEqual(WeeklyCheck.objects.get(target_week=target).trigger, CheckTrigger.LAZY)

    def test_preview_and_coverage(self):
        self.programme([3, 5], name="صغير")
        self.programme([10, 10], support=4000, name="كبير")
        self.fill(120_000)
        r = self.client.get("/api/v1/admin/fund/check/preview/", **self.auth())
        cat = r.data["categories"][0]
        self.assertEqual((cat["balance"]["amount"], cat["would_reserve"]["amount"], cat["balance_after"]["amount"]),
                         (120_000, 96_000, 24_000))
        coverage = {w["name"]: (w["coverage_percent"], w["would_activate"]) for w in cat["waiting"]}
        self.assertEqual(coverage, {"صغير": (125, True), "كبير": (25, False)})


class SupportAndSettlementTests(WeeklyBase):
    def setUp(self):
        super().setUp()
        self.p = self.programme([2])  # quorum 24,000
        self.b = self.p.memberships.first().business
        self.fill(30_000)

    def test_support_only_in_active_weeks(self):
        inside = JobListing.objects.create(business=self.b, title="in", description="d", location_address="غزة",
                                           location_city="غزة", work_date=PAST + DAY, status="PUBLISHED",
                                           start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=4000)
        other = JobListing.objects.create(business=self.b, title="out", description="d", location_address="غزة",
                                          location_city="غزة", work_date=PAST + 8 * DAY, status="PUBLISHED",
                                          start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=4000)
        self.assertIsNone(programme_services.programme_for(self.b, PAST + DAY))
        worker = make_worker("+970599970001")
        make_day(self.p, self.b, worker, PAST + 2 * DAY, "VERIFIED_PAID", "WORKER_ACK")
        self.assertEqual(L.days(self.p), [])  # not an active week: not counted
        weekly.run_check(PAST, CheckTrigger.DEMO)
        inside.refresh_from_db(); other.refresh_from_db()
        self.assertEqual((inside.programme_id, other.programme_id), (self.p.pk, None))  # linked at activation
        self.assertEqual(len(L.days(self.p)), 1)

    def test_reserve_settle_release_and_late_day(self):
        weekly.run_check(PAST, CheckTrigger.DEMO)
        pw = ProgrammeWeek.objects.get()
        self.assertEqual(services.balance("CONSTRUCTION"), 6_000)
        for i in range(2):
            make_day(self.p, self.b, make_worker(f"+97059998000{i}"), PAST + i * DAY, "VERIFIED_PAID", "WORKER_ACK")
        week_end = PAST + 6 * DAY
        ProgrammeWeek.objects.filter(pk=pw.pk).update(  # activated, as in real use, before the week began
            activated_at=timezone.make_aware(datetime.datetime.combine(PAST - 3 * DAY, datetime.time(18))))
        self.assertEqual(weekly.settle_due(today=week_end + 6 * DAY), 0)  # not yet seven days
        self.assertEqual(weekly.settle_due(today=week_end + 7 * DAY), 1)
        pw.refresh_from_db()
        self.assertEqual((pw.status, pw.final_due, pw.released), (WeekStatus.SETTLED, 4_000, 20_000))
        self.assertEqual(services.balance("CONSTRUCTION"), 26_000)
        self.assertEqual(PoolEntry.objects.filter(programme_week=pw, kind=EntryKind.RELEASE).get().amount, 20_000)
        # A day verified after settlement: a new reserve from the pool…
        make_day(self.p, self.b, make_worker("+970599980009"), PAST + 3 * DAY, "VERIFIED_PAID", "WORKER_ACK")
        weekly.reconcile_settled()
        self.assertEqual(services.balance("CONSTRUCTION"), 24_000)
        self.assertEqual(weekly.held(pw), 6_000)
        # …or, when the pool lacks it, a shortfall alert (the pool never goes below zero).
        services.append_entry("CONSTRUCTION", EntryKind.RESERVE, -24_000, note="drain")
        make_day(self.p, self.b, make_worker("+970599980010"), PAST + 4 * DAY, "VERIFIED_PAID", "WORKER_ACK")
        weekly.reconcile_settled()
        self.assertEqual(services.balance("CONSTRUCTION"), 0)
        self.assertEqual(ShortfallAlert.objects.get(resolved_at__isnull=True).amount, 2_000)
        self.fill(5_000)
        weekly.reconcile_settled()
        self.assertFalse(ShortfallAlert.objects.filter(resolved_at__isnull=True).exists())
        self.assertEqual(services.balance("CONSTRUCTION"), 3_000)

    def test_admin_records_fund_line_payments(self):
        weekly.run_check(PAST, CheckTrigger.DEMO)
        make_day(self.p, self.b, make_worker("+970599990001"), PAST + DAY, "VERIFIED_PAID", "WORKER_ACK")
        pw = ProgrammeWeek.objects.get()
        week = self.client.get(f"/api/v1/admin/fund/weeks/{pw.pk}/", **self.auth()).data
        line = week["lines"][0]
        self.assertEqual((line["amount_due"]["amount"], line["can_pay"]), (2_000, True))
        url = f"/api/v1/admin/fund/statement-lines/{line['id']}/payment/"
        self.assertEqual(self.client.post(url, {"reference": ""}, format="json", **self.auth()).status_code, 400)
        r = self.client.post(url, {"reference": "FUND-TRF-1"}, format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["payment"]["reference"]), (201, "FUND-TRF-1"))
        self.assertTrue(Notification.objects.filter(recipient=self.b.user,
                                                    notification_type=NotificationType.SUPPORT_PAYMENT_RECORDED).exists())
        self.assertEqual(self.client.post(url, {"reference": "x"}, format="json", **self.auth()).status_code, 409)
        programme = self.client.get(f"/api/v1/admin/fund/programmes/{self.p.pk}/", **self.auth()).data
        self.assertEqual(programme["weeks"][0]["paid"]["amount"], 2_000)
        worker = make_worker("+970599990002")
        self.assertEqual(self.client.post(url, {"reference": "x"}, format="json", **self.auth(worker)).status_code, 403)


class DemoEndpointTests(WeeklyBase):
    def test_demo_endpoints_refused_outside_demo_mode(self):
        p = self.programme([2])
        self.fill(30_000)
        r = self.client.post("/api/v1/admin/fund/check/run/", {"week_start": PAST.isoformat()}, format="json", **self.auth())
        self.assertEqual(r.status_code, 403)
        weekly.run_check(PAST, CheckTrigger.DEMO)
        pw = ProgrammeWeek.objects.get()
        self.assertEqual(self.client.post(f"/api/v1/admin/fund/weeks/{pw.pk}/settle-now/", **self.auth()).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/admin/demo/simulate-week/", {"programme": p.pk}, format="json",
                                          **self.auth()).status_code, 403)

    def test_a_past_week_activated_today_waits_seven_days_before_settling(self):
        self.programme([2])
        self.fill(30_000)
        weekly.run_check(PAST, CheckTrigger.DEMO)  # PAST ended more than seven days ago
        self.assertEqual(weekly.settle_due(), 0)
        self.assertEqual(weekly.settle_due(today=TODAY + 7 * DAY), 1)

    @override_settings(DEMO_MODE=True)
    def test_demo_cycle(self):
        p = self.programme([2])
        self.fill(30_000)
        r = self.client.post("/api/v1/admin/fund/check/run/", {"week_start": PAST.isoformat()}, format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["categories"][0]["chosen"]), (201, [p.pk]))
        self.assertEqual(self.client.post("/api/v1/admin/fund/check/run/", {"week_start": PAST.isoformat()},
                                          format="json", **self.auth()).status_code, 409)
        sim = self.client.post("/api/v1/admin/demo/simulate-week/", {"programme": p.pk}, format="json", **self.auth())
        self.assertEqual((sim.status_code, sim.data.get("week_start")), (201, PAST.isoformat()), sim.data)
        self.assertEqual(sim.data["days_created"], 10)  # capacity 2 × 5 days (the demo leaves the last day quiet)
        pw = ProgrammeWeek.objects.get()
        settled = self.client.post(f"/api/v1/admin/fund/weeks/{pw.pk}/settle-now/", **self.auth()).data
        self.assertEqual((settled["status"], settled["due"]["amount"], settled["released"]["amount"]),
                         ("SETTLED", 20_000, 4_000))
        self.assertEqual(services.balance("CONSTRUCTION"), 30_000 - 24_000 + 4_000)
