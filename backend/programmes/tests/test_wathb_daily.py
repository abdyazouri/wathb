"""«وَثْب يدفع عنكم», phase b: no support until the money received covers the budget (and none for the days before);
an opportunity is supported only while the money not yet committed covers it (a raised budget runs on the money
received only); Wathb pays each business-day from the programme's balance, never above it; unconfirmed days close 7
days after the end while disputed ones stay held; the fund never sees this money; concurrent payments cannot overdraw
the balance (the programme row is locked)."""
import datetime
import threading

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from accounts.models import Role, User
from disputes.models import Dispute, DisputeStatus
from fund import daily
from fund.models import DailyPayment, PoolEntry
from jobs.models import JobListing, JobListingStatus
from notifications.models import Notification, NotificationType
from programmes import services, wathb
from programmes.models import MoneyKind, Payer, ProgrammeMoney
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before

DAY = datetime.timedelta(days=1)
TODAY = timezone.localdate()


class WathbBase:
    """Mixin: a «وَثْب يدفع عنكم» programme of 4 weeks around today, rate 25 ₪, two businesses of capacity 2."""
    budget = 20_000

    def fixture(self):
        self.admin = User.objects.create_user("+970599450001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.start = saturday_on_or_before(TODAY) - 14 * DAY
        self.programme = make_programme(start=self.start, weeks=4, payer=Payer.WATHB, support_budget=self.budget,
                                        support_per_day=2500, support_cap_per_day=2500)
        self.businesses = []
        for i in range(2):
            user, b = make_business(f"+97059947{i + 1:04d}", name=f"منشأة {i + 1}")
            b.capacity, b.support_wallet, b.support_wallet_provider = 2, f"059945{i:04d}", "JAWWAL_PAY"
            b.save(update_fields=["capacity", "support_wallet", "support_wallet_provider"])
            services.add_business(self.programme, b, self.start)
            self.businesses.append(b)
        self.n = 0

    def money_in(self, amount, kind=MoneyKind.INCOMING):
        ProgrammeMoney.objects.create(programme=self.programme, kind=kind, amount=amount, on_date=TODAY,
                                      reference=f"IN-{amount}-{ProgrammeMoney.objects.count()}", recorded_by=self.admin)
        wathb.refresh_funding(self.programme, self.admin)
        self.programme.refresh_from_db()

    def funded_from(self, day):
        self.programme.wathb_funded_on = day
        self.programme.save(update_fields=["wathb_funded_on"])

    def worker(self):
        self.n += 1
        return make_worker(f"+97059946{self.n:04d}", name=f"عامل {self.n}")

    def job(self, business, day, workers=2):
        return JobListing.objects.create(
            business=business, title="فرصة", description="d", location_address="غزة", location_city="غزة",
            work_date=day, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=5000,
            num_workers_needed=workers, status=JobListingStatus.PUBLISHED, published_at=timezone.now())


class FundingTests(WathbBase, TestCase):
    def setUp(self):
        self.fixture()
        self.next_sunday = saturday_on_or_before(TODAY) + 8 * DAY

    def linked(self, job):
        services.relink_open_jobs(job.business)
        job.refresh_from_db()
        return job.programme_id == self.programme.pk

    def test_no_support_until_the_budget_is_covered(self):
        job = self.job(self.businesses[0], self.next_sunday)
        self.money_in(self.budget - 1)
        self.assertIsNone(self.programme.wathb_funded_on)
        self.assertFalse(self.linked(job))
        self.money_in(1)  # covered: funded today, the open opportunity is linked and the businesses are told
        self.assertEqual(self.programme.wathb_funded_on, TODAY)
        self.assertTrue(self.linked(job))
        notes = Notification.objects.filter(notification_type=NotificationType.FUND_WEEK_ACTIVATED)
        self.assertEqual({n.recipient_id for n in notes}, {b.user_id for b in self.businesses})

    def test_no_support_for_the_days_before_the_funding(self):
        self.money_in(self.budget)
        yesterday = TODAY - DAY
        if daily.operating_day(self.programme, yesterday):
            self.assertIsNone(services.programme_for(self.businesses[0], yesterday))

    def test_only_what_the_money_received_covers(self):
        self.money_in(self.budget)  # 20,000 = 8 worker-days at 25 ₪
        a = self.job(self.businesses[0], self.next_sunday)
        b = self.job(self.businesses[1], self.next_sunday)
        c = self.job(self.businesses[0], self.next_sunday + DAY)
        d = self.job(self.businesses[1], self.next_sunday + DAY)
        self.assertTrue(all([self.linked(j) for j in (a, b, c, d)]))  # 4 × 2 × 2,500 = 20,000: all committed
        e = self.job(self.businesses[0], self.next_sunday + 2 * DAY, workers=1)
        self.assertFalse(self.linked(e))  # paused: nothing left to promise
        self.programme.support_budget = 30_000
        self.programme.save(update_fields=["support_budget"])
        self.assertFalse(self.linked(e))  # a raised budget runs on the money received only
        self.money_in(2_500)
        self.assertIsNotNone(self.programme.wathb_funded_on)  # never unfunded by the raised budget
        self.assertTrue(self.linked(e))

    def test_the_capacity_caps_the_commitment(self):
        self.money_in(self.budget)
        big = self.job(self.businesses[0], self.next_sunday, workers=5)  # capacity 2: 5,000, not 12,500
        self.assertTrue(self.linked(big))
        self.assertEqual(wathb.committed(self.programme), 5_000)

    def test_a_cancelled_programme_links_nothing(self):
        self.money_in(self.budget)
        self.programme.cancelled_on = TODAY
        self.programme.save(update_fields=["cancelled_on"])
        self.assertFalse(self.linked(self.job(self.businesses[0], self.next_sunday)))


class DailyPaymentTests(WathbBase, TestCase):
    def setUp(self):
        self.fixture()
        self.money_in(self.budget)
        self.funded_from(self.start)
        self.d1 = self.start + DAY

    def test_paid_from_the_programme_balance_and_the_business_is_told(self):
        make_day(self.programme, self.businesses[0], self.worker(), self.d1, "VERIFIED_PAID", "WORKER_ACK")
        day = daily.business_day(self.programme, self.businesses[0], self.d1)
        self.assertEqual((day.state, day.amount), (daily.READY, 2_500))
        payment = daily.record_payment(self.programme, self.businesses[0], self.d1, "JP-W-1", self.admin)
        self.assertEqual(wathb.money(self.programme)["paid"], 2_500)
        note = Notification.objects.filter(recipient=self.businesses[0].user,
                                           notification_type=NotificationType.DAILY_SUPPORT_PAID).get()
        self.assertIn(f"من {self.programme.institution.name}", note.body)
        self.assertIn("دفعها وَثْب عنها", note.body)
        self.assertEqual([d.state for d in daily.business_support_days(self.businesses[0]) if d.date == self.d1],
                         [daily.PAID])  # in the business's «دفعات الدعم»
        self.assertEqual(payment.amount, 2_500)
        self.assertFalse(PoolEntry.objects.exists())  # the fund never sees this money

    def test_never_above_the_balance(self):
        ProgrammeMoney.objects.create(programme=self.programme, kind=MoneyKind.RETURN, amount=self.budget - 2_000,
                                      on_date=TODAY, reference="R-1", recorded_by=self.admin)
        make_day(self.programme, self.businesses[0], self.worker(), self.d1, "VERIFIED_PAID", "WORKER_ACK")
        day = daily.business_day(self.programme, self.businesses[0], self.d1)
        self.assertEqual(daily.blocked_reason(day), "يتجاوز رصيد البرنامج")
        with self.assertRaises(daily.DailyError) as err:
            daily.record_payment(self.programme, self.businesses[0], self.d1, "JP-W-2", self.admin)
        self.assertEqual(str(err.exception), "over_reserve")

    def test_unconfirmed_days_close_7_days_after_the_end_disputed_ones_stay_held(self):
        ended = make_programme(start=self.start - 35 * DAY, weeks=4, payer=Payer.WATHB, support_budget=self.budget,
                               support_per_day=2500, support_cap_per_day=2500,
                               institution=self.programme.institution, name="برنامج انتهى")
        ended.wathb_funded_on = ended.start_date
        ended.save(update_fields=["wathb_funded_on"])
        self.assertLess(wathb.closes_on(ended), TODAY)
        _, waiting_biz = make_business("+970599459001", name="تنتظر")
        _, ready_biz = make_business("+970599459002", name="جاهزة")
        _, held_biz = make_business("+970599459003", name="موقوفة")
        day = ended.start_date + DAY
        for b in (waiting_biz, ready_biz, held_biz):
            b.capacity = 2
            b.save(update_fields=["capacity"])
        make_day(ended, waiting_biz, self.worker(), day, "AWAITING_ACK")
        make_day(ended, ready_biz, self.worker(), day, "VERIFIED_PAID", "WORKER_ACK")
        task = make_day(ended, held_biz, self.worker(), day, "AWAITING_ACK")
        Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=task, wage_obligation=task.wage_obligation,
                               raised_by=task.worker, description="x", status=DisputeStatus.OPEN)
        states = {d.business.legal_name: d.state for d in daily.business_days([ended])}
        self.assertEqual(states, {"تنتظر": daily.CLOSED, "جاهزة": daily.READY, "موقوفة": daily.HELD})
        self.assertEqual(wathb.returnable(ended), 0)  # nothing received in this test programme

    def test_the_fund_never_attributes_this_money(self):
        from fund import attribution
        make_day(self.programme, self.businesses[0], self.worker(), self.d1, "VERIFIED_PAID", "WORKER_ACK")
        daily.record_payment(self.programme, self.businesses[0], self.d1, "JP-W-3", self.admin)
        uses, _ = attribution.load()
        self.assertEqual(sum(u.used for u in uses.values()), 0)


class ConcurrentPaymentTests(WathbBase, TransactionTestCase):
    """Two ready days, money for one: two payments at the same moment, one succeeds."""

    def setUp(self):
        self.fixture()
        self.money_in(self.budget)
        self.funded_from(self.start)
        ProgrammeMoney.objects.create(programme=self.programme, kind=MoneyKind.RETURN, amount=self.budget - 2_500,
                                      on_date=TODAY, reference="R-1", recorded_by=self.admin)
        self.d1 = self.start + DAY
        for b in self.businesses:
            make_day(self.programme, b, self.worker(), self.d1, "VERIFIED_PAID", "WORKER_ACK")

    def test_the_balance_is_never_overdrawn(self):
        barrier = threading.Barrier(2)
        results = []

        def pay(business, reference):
            try:
                barrier.wait()
                daily.record_payment(self.programme, business, self.d1, reference, self.admin)
                results.append("paid")
            except daily.DailyError as exc:
                results.append(str(exc))
            finally:
                connection.close()

        threads = [threading.Thread(target=pay, args=(b, f"JP-C-{i}")) for i, b in enumerate(self.businesses)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["over_reserve", "paid"])
        self.assertEqual(DailyPayment.objects.filter(programme=self.programme).count(), 1)
        self.assertLessEqual(wathb.money(self.programme)["paid"], wathb.spend_cap(self.programme))


class BusinessSourceTests(WathbBase, TestCase):
    """«دفعات الدعم» names who pays: the institution through Wathb, or the fund."""

    def test_source_display(self):
        from rest_framework.test import APIClient
        self.fixture()
        self.money_in(self.budget)
        self.funded_from(self.start)
        make_day(self.programme, self.businesses[0], self.worker(), self.start + DAY, "VERIFIED_PAID", "WORKER_ACK")
        api = APIClient()
        api.force_authenticate(self.businesses[0].user)
        rows = api.get("/api/v1/programmes/daily-support/").data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual([r["source_display"] for r in rows],
                         [f"دعم يومي من {self.programme.institution.name}، يدفعه وَثْب"])
