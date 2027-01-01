"""The sample placement programme of the demo service (placements/demo_seed.py, manage.py seed_placement_demo): its
guards, its idempotence, what it creates, what it leaves alone, and the institution pages that show it."""
import datetime
import time
from html import unescape
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from assignments.models import Assignment
from audit.models import AuditEvent
from fund.models import DailyPayment, Donation, PoolEntry
from jobs.models import JobListing
from placements import absence, demo_seed
from placements.models import (ExtensionStatus, PayExtensionRequest, PeriodPay, PeriodPayStatus, Placement, PlacementAbsence,
                               PlacementApplication, PlacementSeat, PlacementStatus, SeatStatus, TerminationRequest,
                               TerminationRequestStatus)
from programmes import sample_seed
from programmes.models import (InstitutionMember, Programme, ProgrammeBusiness, ProgrammeMoney, SupportPayment, StatementLine,
                               WeeklyStatement)
from programmes.tests.helpers import HASH_KEY
from wages.models import PaymentDeclaration, WageObligation

ON = dict(PLACEMENTS_ENABLED=True, ELIGIBILITY_HASH_KEY=HASH_KEY, DEMO_MODE=True)
TODAY = datetime.date(2026, 12, 31)  # a Thursday, late in the month: every state of the story is reachable


def _sample_task_ids():
    """The sample programme's tasks as flat id steps (a four-table join crawls on the never-analysed test database)."""
    job_ids = list(JobListing.objects.filter(programme__name=sample_seed.PROGRAMME).values_list("pk", flat=True))
    return list(Assignment.objects.filter(job_id__in=job_ids).values_list("pk", flat=True))


def snapshot():
    """Everything the seed must not touch: the rows of the other programmes and every money row."""
    return {
        "programmes": sorted(Programme.objects.exclude(name=demo_seed.PROGRAMME).values_list("pk", "name", "kind", "start_date", "end_date")),
        "money": list(ProgrammeMoney.objects.order_by("pk").values_list("pk", "amount", "kind")),
        "support_payments": SupportPayment.objects.count(), "statement_lines": StatementLine.objects.count(),
        "weekly_statements": WeeklyStatement.objects.count(), "daily_payments": DailyPayment.objects.count(),
        "donations": Donation.objects.count(), "pool": PoolEntry.objects.count(),
        "sample_wages": sorted(WageObligation.objects.filter(assignment_id__in=_sample_task_ids())
                               .values_list("pk", "status", "proof_level")),
    }


@override_settings(**ON)
class DemoSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("+970599450098", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        with override_settings(**ON):
            cls.sample = sample_seed.seed(cls.admin)
            cls.before = snapshot()
            cls.programme = demo_seed.seed(cls.admin, today=TODAY, logins={
                "manager": ("placements-manager@wathb.invalid", "Manager-Pass-2026!"),
                "host": ("+970599800101", "Host-Pass-2026!!"), "worker": ("+970599800102", "Worker-Pass-2026")})
        cls.plan = demo_seed.Plan(TODAY)

    def seat(self, key):
        """By the worker's list reference (the test worker's phone is the login's, not the pseudonym's)."""
        placement = Placement.objects.get(programme=self.programme, title=demo_seed.PLACEMENTS["P" + key[0]][1])
        listed = self.programme.eligible_workers.get(reference=f"TEST-W{demo_seed.SEATS[key] + 1:02d}")
        return PlacementSeat.objects.get(placement=placement, worker=listed.worker)

    def pays(self, key):
        return list(PeriodPay.objects.filter(seat=self.seat(key)).order_by("period_start"))

    # ── the programme and its people ────────────────────────────────────────

    def test_the_programme_its_hosts_and_its_list(self):
        p = self.programme
        self.assertEqual(p.institution, self.sample.institution)
        self.assertEqual((p.kind, p.eligibility, p.payer, p.pay_period, p.pay_grace_days, p.absence_threshold_days),
                         ("PLACEMENT", "LIST", "INSTITUTION", "MONTH", 3, 3))
        self.assertIn("مثال", p.name)
        self.assertTrue(p.start_date <= self.plan.p1_start and p.end_date > TODAY)
        hosts = BusinessProfile.objects.filter(legal_name__in=[h[0] for h in demo_seed.HOSTS])
        self.assertEqual(hosts.count(), 2)
        self.assertEqual(set(hosts.values_list("host_kind", flat=True)), {"COMPANY", "ASSOCIATION"})
        self.assertTrue(all(h.is_test and "مثال" in h.legal_name for h in hosts))
        self.assertEqual(ProgrammeBusiness.objects.filter(programme=p).count(), 2)
        listed = p.eligible_workers.filter(worker__isnull=False)
        self.assertEqual(listed.count(), demo_seed.WORKERS)
        self.assertTrue(all(e.reference.startswith("TEST-") for e in listed))
        workers = WorkerProfile.objects.filter(user__in=listed.values_list("worker", flat=True))
        self.assertTrue(all(w.is_test and "مثال" in w.full_name for w in workers))
        # the hand-run accounts, and nobody else, can sign in
        usable = [u for u in User.objects.filter(pk__in=listed.values_list("worker", flat=True)) if u.has_usable_password()]
        self.assertEqual([u.phone for u in usable], ["+970599800102"])
        host_users = User.objects.filter(business_profile__in=hosts)
        self.assertEqual([u.phone for u in host_users if u.has_usable_password()], ["+970599800101"])
        manager = InstitutionMember.objects.get(user__email="placements-manager@wathb.invalid")
        self.assertEqual((manager.institution, manager.role), (self.sample.institution, "MANAGER"))
        self.assertTrue(manager.user.has_usable_password())

    def test_four_placements_and_nine_seats_in_every_state(self):
        placements = {pl.title: pl for pl in Placement.objects.filter(programme=self.programme)}
        self.assertEqual(len(placements), 4)
        p1, p2, p3, p4 = (placements[demo_seed.PLACEMENTS[k][1]] for k in ("P1", "P2", "P3", "P4"))
        self.assertEqual((p1.status, p2.status, p3.status, p4.status),
                         (PlacementStatus.ENDED, PlacementStatus.RUNNING, PlacementStatus.PUBLISHED, PlacementStatus.RUNNING))
        self.assertEqual((p1.end_date, p3.start_date > TODAY), (self.plan.e2, True))
        self.assertEqual(PlacementSeat.objects.filter(placement__programme=self.programme).count(), 9)
        from collections import Counter
        by_status = Counter(PlacementSeat.objects.filter(placement__programme=self.programme).values_list("status", flat=True))
        self.assertEqual(dict(by_status), {SeatStatus.COMPLETED: 3, SeatStatus.PAUSED_UNPAID: 1, SeatStatus.WITHDRAWN: 1,
                                     SeatStatus.ACCEPTED: 2, SeatStatus.OFFERED: 1, SeatStatus.ACTIVE: 1})
        self.assertEqual(self.seat("2b").end_reason, demo_seed.WITHDRAWAL_REASON)
        self.assertEqual(PlacementApplication.objects.filter(placement=p3, status="PENDING").count(), 1)

    def test_the_test_worker_works_every_day_and_has_one_period_to_confirm_or_report(self):
        """The hand run on a Friday or a Saturday: the test worker's seat has a day that day too, and its pay of two
        months ago was declared by the host and waits, so both buttons of the period can be tried at once."""
        seat = self.seat("4a")
        self.assertEqual((seat.status, seat.worker.phone), (SeatStatus.ACTIVE, "+970599800102"))
        self.assertEqual(seat.placement.weekdays, [0, 1, 2, 3, 4, 5, 6])
        self.assertEqual(seat.placement.start_date, self.plan.m2)
        self.assertEqual(seat.placement.business.legal_name, demo_seed.HOSTS[1][0])  # the hand run's host
        generated = set(seat.day_listings.values_list("work_date", flat=True))
        self.assertTrue(any(d.weekday() == 4 for d in generated) and any(d.weekday() == 5 for d in generated))
        self.assertEqual([(pp.period_start, pp.status) for pp in self.pays("4a")],
                         [(self.plan.m2, PeriodPayStatus.AWAITING_ACK), (self.plan.m1, PeriodPayStatus.VERIFIED), (self.plan.m0, PeriodPayStatus.OPEN)])
        awaiting = self.pays("4a")[0]
        self.assertTrue(awaiting.transaction_reference.startswith("TEST-"))
        self.assertEqual(awaiting.days.count(), (self.plan.e2 - self.plan.m2).days + 1)  # every day of the month
        # the test worker can still apply elsewhere, but not hold a second seat (placing.accept refuses it)
        self.assertEqual(PlacementApplication.objects.filter(worker=seat.worker, status="PENDING").count(), 1)

    def test_period_pays_extensions_absences_and_the_termination_request(self):
        pays = PeriodPay.objects.filter(seat__placement__programme=self.programme)
        statuses = sorted(pays.values_list("status", flat=True))
        self.assertEqual(statuses.count(PeriodPayStatus.VERIFIED), 8)
        self.assertEqual(statuses.count(PeriodPayStatus.AWAITING_ACK), 2)  # 1b's M-2 and the test worker's M-2
        self.assertEqual(statuses.count(PeriodPayStatus.DISPUTED), 1)
        self.assertEqual(statuses.count(PeriodPayStatus.LATE), 2)  # 2a's M-2 (seat paused) and 2b's M-1 (the rerouted request)
        self.assertEqual(statuses.count(PeriodPayStatus.OPEN), 2)  # 2b's days of this month before the pause, and 4a's
        late = pays.get(status=PeriodPayStatus.LATE, seat=self.seat("2a"))
        self.assertEqual((late.seat.status, late.late_since), (SeatStatus.PAUSED_UNPAID, self.plan.e2 + datetime.timedelta(days=4)))
        self.assertEqual(set(pays.filter(status=PeriodPayStatus.AWAITING_ACK).values_list("seat", flat=True)), {self.seat("1b").pk, self.seat("4a").pk})
        disputed = pays.get(status=PeriodPayStatus.DISPUTED)
        self.assertEqual(disputed.seat, self.seat("1c"))
        self.assertTrue(all(w.status == "DISPUTED" for w in WageObligation.objects.filter(period_pay_day__period_pay=disputed)))
        # every transfer carries a TEST- reference: flat id lists step by step (a five-table join on the never-analysed
        # test database turns into a cross product of nested loops that runs for minutes)
        seat_ids = list(PlacementSeat.objects.filter(placement__programme=self.programme).values_list("pk", flat=True))
        job_ids = list(JobListing.objects.filter(placement_seat_id__in=seat_ids).values_list("pk", flat=True))
        task_ids = list(Assignment.objects.filter(job_id__in=job_ids).values_list("pk", flat=True))
        wage_ids = list(WageObligation.objects.filter(assignment_id__in=task_ids).values_list("pk", flat=True))
        declarations = list(PaymentDeclaration.objects.filter(wage_obligation_id__in=wage_ids))
        self.assertTrue(declarations)
        self.assertTrue(all(d.transaction_reference.startswith("TEST-") for d in declarations))
        self.assertTrue(all(pp.transaction_reference.startswith("TEST-") for pp in pays.exclude(transaction_reference="")))
        # extensions: one technical approved by Wathb, one rerouted and pending with the institution
        requests = PayExtensionRequest.objects.filter(period_pay__seat__placement__programme=self.programme)
        approved = requests.get(status=ExtensionStatus.APPROVED)
        self.assertEqual((approved.technical, approved.decided_as, approved.period_pay.seat), (True, "WATHB", self.seat("1a")))
        self.assertEqual(approved.period_pay.status, PeriodPayStatus.VERIFIED)
        self.assertEqual(approved.period_pay.extended_until, approved.requested_until)
        rerouted = requests.get(status=ExtensionStatus.REROUTED)
        self.assertEqual((rerouted.technical, rerouted.decider, rerouted.period_pay.seat), (True, "INSTITUTION", self.seat("2b")))
        self.assertEqual((rerouted.period_pay.period_start, rerouted.period_pay.status), (self.plan.m1, PeriodPayStatus.LATE))
        # every request is dated inside the story, before its own decision (never at build time)
        from placements.days import gaza_date
        self.assertEqual(gaza_date(approved.created_at), self.plan.m2 + datetime.timedelta(days=1))
        self.assertLess(approved.created_at, approved.decided_at)
        self.assertLess(gaza_date(approved.created_at), gaza_date(approved.decided_at))
        self.assertEqual(gaza_date(rerouted.created_at), self.plan.m0)
        self.assertLess(gaza_date(rerouted.created_at), gaza_date(rerouted.rerouted_at))
        self.assertEqual(gaza_date(TerminationRequest.objects.get(seat=self.seat("2a")).created_at), self.plan.e2 + datetime.timedelta(days=4))  # the termination request too
        # absences: three or more unexcused in a row on 2a (the termination request), two on 2b with one excused
        self.assertEqual(TerminationRequest.objects.filter(seat__placement__programme=self.programme).count(), 1)
        req = TerminationRequest.objects.get(seat=self.seat("2a"))
        self.assertEqual((req.status, len(req.absent_days) >= 3), (TerminationRequestStatus.PENDING, True))
        absences_2b = PlacementAbsence.objects.filter(seat=self.seat("2b")).order_by("work_date")
        self.assertEqual([a.excused for a in absences_2b], [True, False])
        self.assertEqual(absences_2b[0].excuse_kind, "ILLNESS")
        # 1a's worker kept working at the company after P1 ended: ordinary days, no programme, no seat
        retention = list(WageObligation.objects.filter(assignment__worker=self.seat("1a").worker, assignment__job__programme__isnull=True,
                                                       assignment__job__placement_seat__isnull=True).values_list("pk", flat=True))
        self.assertEqual(len(retention), 2)
        self.assertTrue(all(d.transaction_reference.startswith("TEST-RET") for d in PaymentDeclaration.objects.filter(wage_obligation_id__in=retention)))
        # nothing left that an automatic action would change at once
        from placements import periods
        from placements.models import PeriodPay as PP
        before = sorted(PP.objects.filter(seat__placement__programme=self.programme).values_list("pk", "status"))
        periods.tick(demo_seed.gaza(TODAY, 9))
        self.assertEqual(before, sorted(PP.objects.filter(seat__placement__programme=self.programme).values_list("pk", "status")))

    def test_the_admin_summary_and_the_portal_dashboard_count_the_same_days(self):
        """The admin app's «قيد الانتظار» card is the portal's recorded days (unpaid + awaiting + disputed), with the
        absent, excused and not-yet-recorded days apart; never the ledger's pending that adds the absences."""
        from placements import portal, reporting
        from programmes.summary import summary
        with mock.patch("django.utils.timezone.now", return_value=demo_seed.gaza(TODAY, 12)):
            s = summary(self.programme)
            n = reporting.dashboard_numbers(self.programme)
            b = portal.recorded_breakdown(self.programme)
        p = s["placements"]  # under the additive key an unaware client ignores (docs/PLACEMENTS_ISOLATION.md)
        self.assertEqual(p["recorded"], n["recorded"])
        self.assertEqual(p["recorded"], b["unpaid"] + b["awaiting"] + b["disputed"])
        self.assertEqual((p["unpaid"], p["awaiting"], p["disputed"]), (b["unpaid"], b["awaiting"], b["disputed"]))
        self.assertEqual((p["absent"], p["excused"], p["open"]), (n["absent"], n["excused"], n["open"]))
        self.assertEqual(p["outside"], n["absent"] + n["excused"] + n["open"])
        self.assertEqual((s["days"]["pending"], s["days"]["awaiting_ack"], s["days"]["open_dispute"]), (n["recorded"], b["awaiting"], b["disputed"]))
        self.assertGreater(p["unpaid"], 0)
        # an ordinary programme carries no placement block and keeps the ledger's pending
        self.assertIsNone(summary(self.sample)["placements"])

    # ── what it leaves alone, and running twice ─────────────────────────────

    def test_no_generated_day_is_both_absent_and_recorded(self):
        """The repair check (docs/PLACEMENTS.md, section 9): an absent day never holds a completion or a wage."""
        self.assertEqual(absence.inconsistent_days(), [])

    def test_touches_nothing_else_and_runs_once(self):
        self.assertEqual(snapshot(), self.before)
        count = AuditEvent.objects.count()
        again = demo_seed.seed(self.admin, today=TODAY)
        self.assertEqual(again, self.programme)
        self.assertEqual(AuditEvent.objects.count(), count)
        self.assertEqual(Programme.objects.filter(name=demo_seed.PROGRAMME).count(), 1)
        # the sample entry still opens the original sample programme first
        self.assertEqual(Programme.objects.filter(institution=self.sample.institution).order_by("-start_date", "name").first(), self.sample)

    # ── the portal ──────────────────────────────────────────────────────────

    def sign_in(self):
        member = InstitutionMember.objects.get(user__email=sample_seed.MEMBERS[0][2])  # the read-only sample manager
        self.client.force_login(member.user, backend="programmes.backends.InstitutionEmailBackend")
        session = self.client.session
        session["org_login_at"] = time.time()
        session["org_programme"] = str(self.programme.pk)
        session.save()

    def page(self, name, query="", args=()):
        r = self.client.get(reverse(f"programmes:{name}", args=args) + query)
        self.assertEqual(r.status_code, 200, name)
        return unescape(r.content.decode())

    def test_the_institution_pages_show_every_state(self):
        self.sign_in()
        with mock.patch("django.utils.timezone.now", return_value=demo_seed.gaza(TODAY, 12)):
            dashboard = self.page("dashboard")
            self.assertIn(demo_seed.PROGRAMME, dashboard)
            placements = self.page("placements")
            for title in (demo_seed.PLACEMENTS[k][1] for k in ("P1", "P2", "P3", "P4")):
                self.assertIn(title, placements)
            for label in ("متوقف", "انسحب", "مكتمل", "متأخر", "بانتظار تأكيد العامل", "متنازَع عليه", "مدفوع ومؤكَّد"):
                self.assertIn(label, placements)
            self.assertNotIn("عامل مثال", placements)  # pseudonyms only
            requests = self.page("termination-requests")
            self.assertIn("قيد النظر", requests)
            extensions = self.page("extension-requests")
            self.assertIn("محوَّل إلى المؤسسة", extensions)
            self.assertIn("مقبول", extensions)
            statement = self.page("period-statement", f"?period={self.plan.m2.isoformat()}")
            self.assertIn(demo_seed.HOSTS[0][0], statement)

    # ── the command and its guards ──────────────────────────────────────────

    def run_command(self):
        from types import SimpleNamespace
        out = StringIO()
        # the suite runs on PostgreSQL; the demo's own guard (SQLite only) is stepped over to reach the other checks
        with mock.patch("placements.management.commands.seed_placement_demo.connection", SimpleNamespace(vendor="sqlite")):
            call_command("seed_placement_demo", stdout=out)
        return out.getvalue()

    def test_the_command_refuses_another_database(self):
        from types import SimpleNamespace
        with mock.patch("placements.management.commands.seed_placement_demo.connection", SimpleNamespace(vendor="postgresql")):
            with self.assertRaisesMessage(CommandError, "SQLite"):
                call_command("seed_placement_demo", stdout=StringIO())

    def test_the_command_refuses_outside_the_demo_and_while_placements_are_off(self):
        with override_settings(DEMO_MODE=False):
            with self.assertRaisesMessage(CommandError, "DEMO_MODE"):
                self.run_command()
        with override_settings(PLACEMENTS_ENABLED=False):
            with self.assertRaisesMessage(CommandError, "PLACEMENTS_ENABLED"):
                self.run_command()
        with mock.patch.dict("os.environ", {"DEMO_HOST_PHONE": "0599800103", "DEMO_HOST_PASSWORD": ""}):
            with self.assertRaisesMessage(CommandError, "DEMO_HOST_PASSWORD"):
                self.run_command()

    def test_the_command_is_idempotent_and_needs_the_sample_institution(self):
        self.assertIn("Already seeded", self.run_command())
        name = self.sample.institution.name
        self.sample.institution.name = "أخرى"
        self.sample.institution.save(update_fields=["name"])
        try:
            with self.assertRaisesMessage(CommandError, "seed_org_demo"):
                self.run_command()
        finally:
            self.sample.institution.name = name
            self.sample.institution.save(update_fields=["name"])


@override_settings(**ON)
class DemoSeedEarlyMonthTests(TestCase):
    """Run on the second of a month: the current month has no recorded day yet; the rerouted request sits on the last
    month's pay, still inside its grace, and nothing breaks."""

    def test_the_story_holds_on_the_second_of_the_month(self):
        admin = User.objects.create_user("+970599450097", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        sample_seed.seed(admin)
        today = datetime.date(2027, 2, 2)
        programme = demo_seed.seed(admin, today=today)
        pays = PeriodPay.objects.filter(seat__placement__programme=programme)
        self.assertEqual(pays.filter(status=PeriodPayStatus.LATE).count(), 1)
        self.assertEqual(pays.filter(status=PeriodPayStatus.AWAITING_ACK).count(), 2)  # 1b's, and the test worker's M-2 (M-1 is only due)
        self.assertEqual(pays.filter(status=PeriodPayStatus.DISPUTED).count(), 1)
        self.assertGreaterEqual(pays.filter(status=PeriodPayStatus.VERIFIED).count(), 7)
        rerouted = PayExtensionRequest.objects.get(status=ExtensionStatus.REROUTED, period_pay__seat__placement__programme=programme)
        self.assertLessEqual(today, rerouted.period_pay.effective_due_date)
        self.assertEqual(rerouted.period_pay.status, PeriodPayStatus.DUE)  # asked on a closed, due period
        self.assertEqual(PlacementSeat.objects.filter(placement__programme=programme).count(), 9)
        self.assertEqual(TerminationRequest.objects.filter(seat__placement__programme=programme, status="PENDING").count(), 1)
