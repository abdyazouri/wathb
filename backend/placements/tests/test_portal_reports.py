"""Phase 6 (docs/PLACEMENTS.md, section 12, portal and reports): the dashboard numbers of a placement programme against
a fixture with known counts, recorded and verified never summed, the day log's state column, a page per placement, the
period statement as a view over the weekly ledger (split by work date, nothing written), retention, the report rows and
CSV, roles and decision buttons, another institution's 404, clean exports, pseudonyms, the setting off, and a daily
programme's pages unchanged."""
import datetime
import re
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from audit.models import AuditEvent
from placements import absence, periods, reporting
from placements.models import PeriodPay, PeriodPayStatus, PlacementApplication, PlacementSeat, SeatStatus
from placements.tests.helpers import ON, api, list_worker, make_member, make_worker, sign_in_member
from placements.tests.test_days import gaza
from placements.tests.test_periods import PP, PeriodBase
from programmes import ledger as L
from programmes import services as programme_services
from programmes.models import MemberRole, PayPeriod, StatementLine, SupportPayment, WeeklyStatement
from programmes.tests.helpers import HASH_KEY, make_business, make_day, make_programme
from wages.models import WageObligation

FORBIDDEN = [re.compile(r"\+97[02]\d{6,}"), re.compile(r"(?<![\d٠-٩])059\d{7}(?!\d)"), re.compile("JP-1001"), re.compile("نص اعتراض تجريبي")]


def assert_clean(test, content, where):
    text = content.decode("utf-8") if isinstance(content, bytes) else content
    for pattern in FORBIDDEN:
        test.assertIsNone(pattern.search(text), f"{pattern.pattern} found in {where}")


class PortalBase(PeriodBase):
    """Seat A: two verified days (week before last), one recorded day, one excused and three unexcused absences (last
    week), a pending termination request and a pending extension request. Seat B: one recorded day whose period pay
    went late, so the seat is paused."""

    def setUp(self):
        super().setUp()
        self.placement.start_date = datetime.date.today() - datetime.timedelta(days=30)  # the week before last is inside
        self.placement.save(update_fields=["start_date"])
        # two full past weeks of working days
        work, start, end = self.last_full_week()
        before = [d - datetime.timedelta(days=7) for d in work]
        p1, p2, p3 = before[0], before[1], before[2]
        w1, w2, w3, w4, w5 = work[:5]
        self.verified_days = [p1, p2]
        self.recorded_day, self.excused_day, self.absent_days = w1, w2, [w3, w4, w5]
        for d in (p1, p2):
            self.record(d)
        periods.tick(gaza(before[-1] + datetime.timedelta(days=1), 10))
        pay_a = periods.PeriodPay.objects.get(seat=self.seat, period_start=start - datetime.timedelta(days=7))
        self.declare(pay_a)
        r = api(self.worker).post(f"{PP}{pay_a.pk}/confirm/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.record(w1)
        excused, = self.absent(w2)
        api(self.worker).post(f"/api/v1/placements/absences/{excused.pk}/excuse/", {"kind": "ILLNESS", "note": "حمى"}, format="json")
        self.absent(w3, w4, w5)
        self.request()  # the termination request, pending
        periods.tick(gaza(end + datetime.timedelta(days=1), 10))
        self.pay_b_week = periods.PeriodPay.objects.get(seat=self.seat, period_start=start)
        r = api(self.host_user).post(f"{PP}{self.pay_b_week.pk}/extension/", {"reason_kind": "CASH_SHORTAGE",
                                                                             "requested_until": (self.pay_b_week.due_date + datetime.timedelta(days=5)).isoformat()}, format="json")
        self.assertEqual(r.status_code, 201, r.content[:300])
        # seat B: a recorded day two weeks ago whose pay fell late
        self.worker_b = make_worker("+970599860001", name="مهندس ثانٍ")
        list_worker(self.programme, self.worker_b)
        app = api(self.worker_b).post(f"/api/v1/placements/placements/{self.placement.pk}/apply/").json()
        api(self.host_user).post(f"/api/v1/placements/placements/{self.placement.pk}/applications/{app['id']}/offer/")
        self.seat_b = PlacementSeat.objects.get(worker=self.worker_b)
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.first_day, 9)):
            api(self.worker_b).post(f"/api/v1/placements/seats/{self.seat_b.pk}/accept/")
        self.seat_b.refresh_from_db()
        from placements import days as day_rules
        listing, _ = day_rules.ensure_day(self.seat_b, p3, gaza(p3, 7))
        from assignments.models import Assignment
        task = Assignment.objects.get(job=listing)
        with mock.patch("django.utils.timezone.now", return_value=gaza(p3, 9)):
            api(self.worker_b).post(f"/api/v1/assignments/{task.pk}/attendance/", {"work_date": p3.isoformat()}, format="json")
            api(self.worker_b).post(f"/api/v1/assignments/{task.pk}/completion/", {}, format="json")
            api(self.host_user).patch(f"/api/v1/assignments/{task.pk}/completion/confirm/")
        periods.tick(gaza(before[-1] + datetime.timedelta(days=1), 11))
        pay_b = periods.PeriodPay.objects.get(seat=self.seat_b)
        periods.tick(gaza(pay_b.due_date + datetime.timedelta(days=1), 1))
        pay_b.refresh_from_db()
        self.seat_b.refresh_from_db()
        self.assertEqual((pay_b.status, self.seat_b.status), (PeriodPayStatus.LATE, SeatStatus.PAUSED_UNPAID))

    def page(self, member, name, *args, **query):
        self.client.logout()
        sign_in_member(self.client, member)
        url = reverse(name, args=args)
        if query:
            from urllib.parse import urlencode
            url += "?" + urlencode(query)
        return self.client.get(url)


class DashboardTests(PortalBase):

    def test_each_number_against_the_fixture_and_never_summed(self):
        n = reporting.dashboard_numbers(self.programme)
        self.assertEqual((n["recorded"], n["verified"], n["other_proof"], n["absent"], n["excused"]), (2, 2, 0, 3, 1))
        self.assertEqual(n["seats"], {"ACTIVE": 1, "PAUSED_UNPAID": 1})
        self.assertEqual((n["late_pays"], n["open_extensions"], n["open_terminations"]), (1, 1, 1))
        self.assertNotIn("total", n)
        html = self.page(self.manager, "programmes:dashboard").content.decode()
        for label, value in (("الأيام المسجَّلة", "٢"), ("الأيام الموثّقة", "٢"), ("المقاعد", "٢"), ("أجور فترات متأخرة", "١"),
                             ("طلبات تمديد قيد النظر", "١"), ("طلبات إنهاء قيد النظر", "١")):
            self.assertRegex(html, rf'<div class="l">{label}</div>\s*<div class="v">{value}</div>', label)
        self.assertIn("لا يُجمع الرقمان معًا", html)
        self.assertIn("نشط ١ · متوقف: أجر متأخر ١", html)
        # the decisions are reachable from the counts
        self.assertIn(f'href="{reverse("programmes:extension-requests")}"', html)
        self.assertIn(f'href="{reverse("programmes:termination-requests")}"', html)
        self.assertIn("طلبات إنهاء تنتظر قرارًا: ١", html)
        self.assertIn("طلبات تمديد تنتظر قرارًا: ١", html)
        self.assertIn("أجور فترات متأخرة ومقاعد متوقفة: ١", html)
        assert_clean(self, html, "dashboard")
        self.assertNotIn("مهندسة", html)

    def test_each_number_once_the_recorded_breakdown_sums_and_the_period_wording(self):
        """The polish of the placement dashboard: no daily card repeats a placement number, the recorded days break down
        into what their wage waits for and sum to the total, the days outside «المسجَّلة» are named (they are why the
        weekly ledger's pending count was larger), one banner, pay-period wording, every elapsed week, own icons."""
        from placements.portal import recorded_breakdown
        from programmes import ledger as L
        n = reporting.dashboard_numbers(self.programme)
        b = recorded_breakdown(self.programme)
        self.assertEqual(b["unpaid"] + b["awaiting"] + b["disputed"], n["recorded"])
        # the cause of the two different counts: the ledger's pending days are the recorded ones plus the absent and the
        # not yet recorded generated days (no wage yet), which «الأيام المسجَّلة» never counts
        c = L.count(L.days(self.programme))
        from assignments.models import Assignment
        states = reporting.day_states(self.programme)
        open_so_far = sum(1 for pk, date in Assignment.objects.filter(pk__in=states).values_list("pk", "job__work_date")
                          if states[pk] == reporting.OPEN and date <= datetime.date.today())  # the ledger stops at today
        self.assertEqual(c.pending, n["recorded"] + n["absent"] + n["excused"] + open_so_far)
        self.assertGreater(c.pending, n["recorded"])
        html = self.page(self.manager, "programmes:dashboard").content.decode()
        for label in ("الأيام الموثّقة", "الأيام المسجَّلة", "أيام خارج المسجَّلة"):
            self.assertEqual(html.count(f'<div class="l">{label}</div>'), 1, label)
        self.assertNotIn('<div class="l">قيد الانتظار</div>', html)
        self.assertNotIn('<div class="l">بإثبات آخر</div>', html)
        from programmes.views import Fmt
        ar = Fmt("ar")
        self.assertIn(f"لم يُدفع أجرها بعد {ar.n(b['unpaid'])} · بانتظار إقرار العامل {ar.n(b['awaiting'])} · اعتراض مفتوح {ar.n(b['disputed'])}", html)
        self.assertIn(f"غائب {ar.n(n['absent'])} · غائب بعذر {ar.n(n['excused'])} · لم يُسجَّل بعد {ar.n(n['open'])}", html)
        # one banner holding both definitions
        self.assertEqual(html.count('<p class="def">'), 1)
        self.assertEqual(html.count("اليوم الموثّق:"), 1)
        self.assertIn("اليوم المسجَّل:", html)
        # pay-period wording instead of the weekly ledger's, in the attention list and the menu
        self.assertNotIn("كشوف أسابيع انتهت", html)
        unpaid_periods = PeriodPay.objects.filter(seat__placement__programme=self.programme, status__in=["DUE", "LATE"]).count()
        self.assertGreater(unpaid_periods, 0)
        self.assertIn(f"أجور فترات مستحقة لم يُسجَّل تحويلها: {ar.n(unpaid_periods)}", html)
        self.assertNotIn(">الكشوف الأسبوعية<", html)
        self.assertLess(html.index(">كشف الفترة<"), html.index(">الكشوف الأسبوعية (تفصيل كشف الفترة)<"))
        self.assertIn(f'href="{reverse("programmes:statements")}"', html)  # the ledger page stays reachable
        # every elapsed week on the chart, the empty ones too, and none of the weeks ahead
        elapsed = L.week_number(self.programme, L.current_week(self.programme))
        self.assertEqual(html.count('<div class="col"'), elapsed)
        self.assertGreater(len(L.programme_weeks(self.programme)), elapsed)
        self.assertIn('class="chart fit"', html)
        # the gear icon belongs to «إعدادات البرنامج» only; every new item has its own shape
        self.assertEqual(html.count("M19.4 15a1.7"), 1)
        assert_clean(self, html, "dashboard")

    def test_the_day_log_has_the_state_column_with_the_absence_marker(self):
        html = self.page(self.manager, "programmes:days").content.decode()
        self.assertIn("حالة اليوم", html)
        from programmes.views import Fmt
        f = Fmt("ar")
        def row(day):
            m = re.search(rf"<tr><td>{re.escape(f.date(day))}</td>.*?</tr>", html, re.S)
            self.assertIsNotNone(m, day)
            return m.group(0)
        self.assertIn(">موثّق<", row(self.verified_days[0]))
        self.assertIn(">مسجَّل<", row(self.recorded_day))
        self.assertIn(">غائب بعذر<", row(self.excused_day))
        self.assertIn(">غائب<", row(self.absent_days[0]))
        assert_clean(self, html, "days")


class PlacementPageTests(PortalBase):

    def test_a_page_per_placement_with_seats_days_and_period_pays_for_every_role(self):
        for member in (self.manager, self.me, self.finance):
            r = self.page(member, "programmes:placement-detail", self.placement.pk)
            self.assertEqual(r.status_code, 200, member.role)
            html = r.content.decode()
            self.assertIn("مهندس موقع", html)
            self.assertIn("أيام المقعد", html)
            self.assertIn("مرض (حمى)", html)
            self.assertIn("متأخر", html)
            self.assertIn("قيد النظر", html)  # the extension request on the period pay
            self.assertNotIn("مهندسة", html)
            assert_clean(self, html, f"placement page as {member.role}")
            self.assertEqual(self.page(member, "programmes:placements").status_code, 200)
        listing = self.page(self.manager, "programmes:placements").content.decode()
        self.assertIn(reverse("programmes:placement-detail", args=[self.placement.pk]), listing)
        # only the manager sees decision buttons on the decision pages
        for member, expected in ((self.manager, True), (self.me, False), (self.finance, False)):
            html = self.page(member, "programmes:extension-requests").content.decode()
            self.assertEqual('value="approve"' in html, expected, member.role)
        html = self.page(self.me, "programmes:termination-requests").content.decode()
        self.assertNotIn('value="approve"', html)
        self.assertIn('value="approve"', self.page(self.manager, "programmes:termination-requests").content.decode())
        # another institution: 404 on every new page and export
        other = make_member(make_programme(name="برنامج آخر"), MemberRole.MANAGER, email="manager@other.org")
        for name, args in (("programmes:placement-detail", [self.placement.pk]), ("programmes:period-statement", []),
                           ("programmes:period-statement-csv", [])):
            self.assertEqual(self.page(other, name, *args).status_code, 404, name)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY, PLACEMENTS_ENABLED=True)
class PeriodStatementTests(TestCase):

    def setUp(self):
        from placements.tests.helpers import make_placement_programme
        today = datetime.date.today()
        ws = L.week_start(today) - datetime.timedelta(days=7)
        while ws.month == (ws + datetime.timedelta(days=6)).month or ws + datetime.timedelta(days=6) >= today:
            ws -= datetime.timedelta(days=7)
        self.week = ws
        self.programme = make_placement_programme(start=ws - datetime.timedelta(days=14), weeks=12, pay_period=PayPeriod.MONTH,
                                                  weekly_days_cap_per_business=3)
        self.host_user, self.host = make_business("+970599870001", name="مكتب")
        programme_services.add_business(self.programme, self.host, joined_on=self.programme.start_date)
        self.worker = make_worker("+970599870002", name="مهندسة")
        list_worker(self.programme, self.worker)
        self.manager = make_member(self.programme, MemberRole.MANAGER, email="m@p6.org")
        self.finance = make_member(self.programme, MemberRole.FINANCE, email="f@p6.org")
        # five verified days in the crossing week: the first two in month 1, three in month 2, cap 3
        self.days = [ws + datetime.timedelta(days=i) for i in range(7)]
        self.month1 = [d for d in self.days if d.month == ws.month][-2:]
        self.month2 = [d for d in self.days if d.month != ws.month][:3]
        for d in self.month1 + self.month2:
            make_day(self.programme, self.host, self.worker, d, wage_status="VERIFIED_PAID", proof="WORKER_ACK", wage=8000)
        make_day(self.programme, self.host, self.worker, self.month2[0] - datetime.timedelta(days=7), wage_status="VERIFIED_PAID", proof="ADMIN_PHONE")

    def spans(self):
        return {s[0].replace(day=1): s for s in reporting.period_spans(self.programme, datetime.date.today())}

    def test_equals_the_verified_days_of_the_span_split_by_work_date_and_writes_nothing(self):
        before = (WeeklyStatement.objects.count(), StatementLine.objects.count(), SupportPayment.objects.count(), AuditEvent.objects.count(),
                  list(WageObligation.objects.values_list("status", "proof_level", "due_date")))
        rate = self.programme.support_rate
        spans = self.spans()
        m1 = reporting.period_statement(self.programme, *spans[self.month1[0].replace(day=1)])
        m2 = reporting.period_statement(self.programme, *spans[self.month2[0].replace(day=1)])
        r1, r2 = m1["rows"][0], m2["rows"][0]
        self.assertEqual((r1["verified_days"], r1["capped_out_days"], r1["wages_confirmed"], r1["support_owed"]), (2, 0, 16000, 2 * rate))
        self.assertEqual((r2["verified_days"], r2["capped_out_days"], r2["wages_confirmed"], r2["support_owed"]), (3, 2, 24000, 1 * rate))
        self.assertEqual(r1["other_proof_days"] + r2["other_proof_days"], 1)
        # the two months together are the week line's amount due: nothing counted twice, nothing lost
        ledger = L.Ledger(self.programme)
        line = ledger.lines[(self.week, self.host.pk)]
        self.assertEqual(r1["support_owed"] + r2["support_owed"], line.amount_due)
        self.assertEqual(r1["verified_days"] + r2["verified_days"], sum(1 for d in ledger.days if d.kind == L.VERIFIED))
        after = (WeeklyStatement.objects.count(), StatementLine.objects.count(), SupportPayment.objects.count(), AuditEvent.objects.count(),
                 list(WageObligation.objects.values_list("status", "proof_level", "due_date")))
        self.assertEqual(before, after)

    def test_the_page_and_the_export_for_every_role_and_404_while_off(self):
        spans = self.spans()
        start = spans[self.month2[0].replace(day=1)][0].isoformat()
        for member in (self.manager, self.finance):
            self.client.logout()
            sign_in_member(self.client, member)
            r = self.client.get(reverse("programmes:period-statement") + f"?period={start}")
            self.assertEqual(r.status_code, 200)
            html = r.content.decode()
            self.assertIn("كشف الفترة", html)
            self.assertIn("مكتب", html)
            self.assertIn("٣", html)
            self.assertNotIn("مهندسة", html)
            csv = self.client.get(reverse("programmes:period-statement-csv") + f"?period={start}")
            self.assertEqual(csv.status_code, 200)
            body = csv.content.decode("utf-8-sig")
            self.assertIn("period_start,period_end,host,verified_days,other_proof_days,verified_days_over_cap,wages_confirmed_agorot,support_owed_agorot", body)
            self.assertIn(f"مكتب,3,", body)
            self.assertIn("TOTAL,3,", body)
            assert_clean(self, body, "statement csv")
            self.assertTrue(AuditEvent.objects.filter(action="org_download", details__kind="period-statement").exists())
        # the WEEK period never crosses anything: one span per week
        self.programme.pay_period = PayPeriod.WEEK
        self.programme.save(update_fields=["pay_period"])
        self.assertTrue(all((e - s).days <= 6 for s, e in reporting.period_spans(self.programme)))
        with override_settings(PLACEMENTS_ENABLED=False):
            self.client.logout()
            sign_in_member(self.client, self.manager)
            self.assertEqual(self.client.get(reverse("programmes:period-statement")).status_code, 404)
            self.assertEqual(self.client.get(reverse("programmes:period-statement-csv")).status_code, 404)
            self.assertNotIn("كشف الفترة", self.client.get(reverse("programmes:reports")).content.decode())


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY, PLACEMENTS_ENABLED=True)
class RetentionTests(TestCase):

    def test_counts_only_days_after_the_end_at_the_same_host_without_support(self):
        from placements.tests.helpers import make_placement_programme
        from placements.models import Placement, PlacementStatus
        today = datetime.date.today()
        programme = make_placement_programme(start=today - datetime.timedelta(days=100), weeks=8, retention_months=3)
        end = programme.end_date
        host_user, host = make_business("+970599880001", name="مكتب")
        other_user, other_host = make_business("+970599880002", name="مطعم")
        programme_services.add_business(programme, host, joined_on=programme.start_date)
        worker = make_worker("+970599880003")
        worker2 = make_worker("+970599880004")
        list_worker(programme, worker)
        list_worker(programme, worker2)
        placement = Placement.objects.create(programme=programme, business=host, title="مهندس", category="CONSTRUCTION",
                                             start_date=programme.start_date, end_date=end, working_weekdays=[6, 0, 1, 2, 3],
                                             start_time=datetime.time(8), end_time=datetime.time(15), daily_wage=8000, seat_count=2,
                                             status=PlacementStatus.ENDED)
        for w in (worker, worker2):
            app = PlacementApplication.objects.create(placement=placement, worker=w, status="OFFERED")
            PlacementSeat.objects.create(placement=placement, worker=w, application=app, status=SeatStatus.COMPLETED)
        from assignments.models import Assignment, AssignmentStatus
        from jobs.models import ApplicationStatus, JobApplication, JobListing

        def plain_day(business, w, day, programme_=None):
            job = JobListing.objects.create(business=business, title="يوم", description="d", location_address="غزة", location_city="غزة",
                                            work_date=day, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=5000,
                                            status="FILLED", programme=programme_)
            app = JobApplication.objects.create(job=job, worker=w, status=ApplicationStatus.ACCEPTED)
            Assignment.objects.create(job=job, worker=w, application=app, terms_snapshot=job.material_terms_snapshot(),
                                      status=AssignmentStatus.COMPLETED)

        plain_day(host, worker, end + datetime.timedelta(days=3))          # counts
        plain_day(host, worker, end + datetime.timedelta(days=10))         # counts (same seat, second day)
        plain_day(host, worker2, end - datetime.timedelta(days=2))         # before the end: no
        plain_day(other_host, worker2, end + datetime.timedelta(days=5))   # another host: no
        plain_day(host, worker2, end + datetime.timedelta(days=6), programme_=programme)  # supported: no
        plain_day(host, worker2, end + datetime.timedelta(days=100))       # after retention_months: no
        r = reporting.retention(programme, today=end + datetime.timedelta(days=120))
        self.assertEqual((r["active"], r["seats"], r["retained"], r["days"]), (True, 2, 1, 2))
        self.assertEqual(r["window_end"], reporting._add_months(end, 3))
        self.assertEqual(reporting.retention(programme, today=end)["active"], False)
        rows = reporting.report_csv_rows(programme, None, today=end + datetime.timedelta(days=120))
        self.assertIn(("retention_seats_still_working_at_host", 1), rows)
        self.assertIn(("retention_unsupported_days", 2), rows)
        manager = make_member(programme, MemberRole.MANAGER, email="m@ret.org")
        sign_in_member(self.client, manager)
        html = self.client.get(reverse("programmes:dashboard")).content.decode()
        self.assertIn("بعد نهاية البرنامج", html)
        report = self.client.get(reverse("programmes:reports")).content.decode()
        self.assertIn("الاستمرار بعد البرنامج", report)


class ReportTests(PortalBase):

    def test_report_rows_csv_and_print_carry_the_placement_numbers(self):
        r = reporting.report_numbers(self.programme)
        self.assertEqual((r["recorded"], r["verified"], r["absent"], r["excused"], r["late_pays"], r["terminations"], r["withdrawals"]),
                         (2, 2, 3, 1, 1, 0, 0))
        self.assertEqual((r["termination_requests"], r["extensions"]["totals"]["requests"], r["extensions"]["totals"]["pending"]), (1, 1, 1))
        self.assertEqual(r["extensions"]["by_host"][0]["host"], self.host.legal_name)
        self.assertIsNotNone(r["retention"])
        month = datetime.date.today().replace(day=1)
        page = self.page(self.me, "programmes:reports", month=month.isoformat()).content.decode()
        for label in ("أيام مسجَّلة (لم يُدفع أجرها)", "أيام موثّقة (أكّدها العامل)", "أيام غياب", "مقاعد أُنهيت", "انسحابات",
                      "أجور فترات تأخرت", "طلبات التمديد", "طلبات التمديد بحسب الجهة المستضيفة"):
            self.assertIn(label, page)
        csv = self.page(self.finance, "programmes:report-summary-csv").content.decode("utf-8-sig")
        for key in ("placement_days_recorded,2", "placement_days_verified,2", "absent_days,4", "absent_days_excused,1",
                    "termination_requests,1", "period_pays_late,1", "extension_requests,1", "extension_requests_decided_by_wathb,0",
                    f'extension_requests_host:{self.host.legal_name},"1 requests, 0 approved, 0 days granted"'):
            self.assertIn(key, csv, key)
        assert_clean(self, csv, "summary csv")
        printed = self.page(self.manager, "programmes:report-print", month=month.isoformat()).content.decode()
        self.assertIn("طلبات التمديد", printed)
        assert_clean(self, printed, "print")

    def test_exports_and_pages_stay_clean_after_a_dispute_with_text(self):
        pay = self.pay_b_week
        self.declare(pay)
        r = api(self.worker).post(f"{PP}{pay.pk}/report/", {"category": "WAGE_DISPUTED", "description": "نص اعتراض تجريبي"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        for name, args in (("programmes:dashboard", []), ("programmes:days", []), ("programmes:placements", []),
                           ("programmes:placement-detail", [self.placement.pk]), ("programmes:period-statement", []),
                           ("programmes:period-statement-csv", []), ("programmes:report-summary-csv", []),
                           ("programmes:report-days-csv", []), ("programmes:extension-requests", []), ("programmes:termination-requests", [])):
            r = self.page(self.manager, name, *args)
            self.assertEqual(r.status_code, 200, name)
            assert_clean(self, r.content, name)
            self.assertNotIn("مهندسة", r.content.decode())
        self.assertIn("قيد نظر مشرف وَثْب", self.page(self.manager, "programmes:placement-detail", self.placement.pk).content.decode())


class SettingOffAndDailyTests(PortalBase):

    def test_flag_off_404_on_every_new_route_and_no_new_column_or_card(self):
        with override_settings(PLACEMENTS_ENABLED=False):
            for name, args in (("programmes:placement-detail", [self.placement.pk]), ("programmes:period-statement", []),
                               ("programmes:period-statement-csv", [])):
                self.assertEqual(self.page(self.manager, name, *args).status_code, 404, name)
            html = self.page(self.manager, "programmes:dashboard").content.decode()
            self.assertNotIn("الأيام المسجَّلة", html)
            self.assertNotIn("كشف الفترة", html)
            self.assertNotIn("حالة اليوم", self.page(self.manager, "programmes:days").content.decode())
            self.assertNotIn("placement_days_recorded", self.page(self.manager, "programmes:report-summary-csv").content.decode("utf-8-sig"))

    def test_a_daily_programme_renders_the_same_with_the_setting_on_and_off(self):
        daily = make_programme(start=datetime.date.today() - datetime.timedelta(days=30), weeks=8)
        host_user, host = make_business("+970599890001", name="مطعم")
        programme_services.add_business(daily, host, joined_on=daily.start_date)
        worker = make_worker("+970599890002")
        list_worker(daily, worker)
        make_day(daily, host, worker, datetime.date.today() - datetime.timedelta(days=3), wage_status="VERIFIED_PAID", proof="WORKER_ACK")
        make_day(daily, host, worker, datetime.date.today() - datetime.timedelta(days=2), wage_status="AWAITING_ACK")
        manager = make_member(daily, MemberRole.MANAGER, email="m@daily.org")
        clock = re.compile(r"[\d٠-٩]{1,2}:[\d٠-٩]{2}")
        csrf = re.compile(r'name="csrfmiddlewaretoken" value="[^"]+"')
        pages = (("programmes:dashboard", {}), ("programmes:days", {}), ("programmes:reports", {}),
                 ("programmes:report-summary-csv", {}), ("programmes:report-days-csv", {}), ("programmes:report-print", {}),
                 ("programmes:report-print", {"final": "1"}))
        rendered = {}
        for flag in (True, False):
            with override_settings(PLACEMENTS_ENABLED=flag):
                for name, query in pages:
                    r = self.page(manager, name, **query)
                    self.assertEqual(r.status_code, 200, name)
                    rendered[(flag, name, tuple(query))] = csrf.sub("", clock.sub("", r.content.decode("utf-8")))
                    self.assertNotIn("حالة اليوم", rendered[(flag, name, tuple(query))])
        for name, query in pages:
            self.assertEqual(rendered[(True, name, tuple(query))], rendered[(False, name, tuple(query))], name)
