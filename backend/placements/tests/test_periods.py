"""Phase 4 (docs/PLACEMENTS.md, section 10): paying by period. One period pay per seat and period, closed by the cycle
once; one transfer by the host; one confirmation by the worker that verifies every covered day atomically; one
report that disputes them all, settled by the Wathb admin as today and read-only for the institution; late pay pauses
the seat, recording the payment lifts it and missed days are never created; nothing answers while off."""
import datetime
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from fund.models import OutboxEmail
from jobs.models import JobListing
from notifications.models import Notification
from placements import days, periods
from placements.models import PeriodPay, PeriodPayDay, PeriodPayStatus, SeatStatus
from placements.tests.helpers import api, list_worker, make_admin, make_member, make_worker
from placements.tests.test_absence import AbsenceBase, org_client
from placements.tests.test_days import gaza
from programmes import ledger as L
from programmes.models import MemberRole, PayPeriod
from programmes.tests.helpers import make_business, make_programme
from wages.models import PaymentDeclaration, PaymentDeclarationStatus, ProofLevel, WageObligation, WageObligationStatus
from yawmiyati import cycle

PP = "/api/v1/placements/period-pays/"


class PeriodBase(AbsenceBase):
    """Weekly pay (Saturday to Friday), ten days of grace (so the last full week's pay is never late by the real
    clock; the late tests move the cycle's clock themselves), the seat active for two weeks."""

    def setUp(self):
        super().setUp()
        self.programme.pay_period = PayPeriod.WEEK
        self.programme.pay_grace_days = 10
        self.programme.save(update_fields=["pay_period", "pay_grace_days"])
        self.admin = make_admin()

    def last_full_week(self):
        """The working days of the week before the current one (all in the past), oldest first, and the period."""
        today = datetime.date.today()
        start, end = periods.period_bounds(self.programme, today)
        prev_start, prev_end = start - datetime.timedelta(days=7), start - datetime.timedelta(days=1)
        work = [prev_start + datetime.timedelta(days=i) for i in range(7)
                if self.placement.is_working_day(prev_start + datetime.timedelta(days=i))]
        return work, prev_start, prev_end

    def closed_pay(self, n=2):
        """n recorded days of the last full week, their pay closed by the cycle: DUE."""
        work, start, end = self.last_full_week()
        wages = [self.record(d) for d in work[:n]]
        after = gaza(end + datetime.timedelta(days=1), 10)
        periods.tick(after)
        pp = PeriodPay.objects.get(seat=self.seat, period_start=start)
        self.assertEqual((pp.status, pp.days.count(), pp.total_amount), (PeriodPayStatus.DUE, n, 8000 * n))
        return pp, wages, end

    def declare(self, pp, reference="JP-1001", expect=200):
        r = api(self.host_user).post(f"{PP}{pp.pk}/declare/", {"transaction_reference": reference}, format="json")
        self.assertEqual(r.status_code, expect, r.content[:300])
        pp.refresh_from_db()
        return r.json()


class CycleTests(PeriodBase):

    def test_the_cycle_opens_closes_once_and_only_for_seats_with_recorded_days(self):
        work, start, end = self.last_full_week()
        self.record(work[0])
        self.absent(work[1])  # no wage: never covered
        other = make_worker("+970599840001", name="مهندس آخر")
        list_worker(self.programme, other)
        app = api(other).post(f"/api/v1/placements/placements/{self.placement.pk}/apply/").json()
        api(self.host_user).post(f"/api/v1/placements/placements/{self.placement.pk}/applications/{app['id']}/offer/")
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.first_day, 9)):
            api(other).post(f"/api/v1/placements/seats/{periods.PlacementSeat.objects.get(worker=other).pk}/accept/")
        # during the period: OPEN with a running total; a second run creates nothing twice
        during = gaza(work[0], 20)
        cycle.run(during)
        cycle.run(during)
        self.assertEqual(PeriodPay.objects.count(), 1)
        pp = PeriodPay.objects.get()
        self.assertEqual((pp.seat_id, pp.status, pp.period_start, pp.period_end, pp.total_amount, pp.days.count()),
                         (self.seat.pk, PeriodPayStatus.OPEN, start, end, 8000, 1))
        self.assertEqual(pp.due_date, end + datetime.timedelta(days=10))
        self.assertEqual(AuditEvent.objects.filter(action="period_pay_opened").count(), 1)
        # the day after the period: closed once, both parties told once
        after = gaza(end + datetime.timedelta(days=1), 10)
        cycle.run(after)
        cycle.run(after)
        pp.refresh_from_db()
        self.assertEqual((pp.status, pp.closed_at is not None), (PeriodPayStatus.DUE, True))
        self.assertEqual(AuditEvent.objects.filter(action="period_pay_closed").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.host_user, title__startswith="مستحق: أجر فترة").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.worker, title__startswith="أُغلقت فترة").count(), 1)
        self.assertEqual(PeriodPayDay.objects.count(), 1)
        self.assertFalse(PeriodPay.objects.filter(seat__worker=other).exists())
        # the covered wage keeps its state and its due date; the period follows the pay period
        wage = WageObligation.objects.get(period_pay_day__period_pay=pp)
        self.assertEqual((wage.status, wage.due_date), (WageObligationStatus.PENDING, pp.due_date))

    def test_period_bounds_for_week_and_month(self):
        day = datetime.date(2027, 3, 17)  # a Wednesday
        self.assertEqual(periods.period_bounds(self.programme, day), (datetime.date(2027, 3, 13), datetime.date(2027, 3, 19)))
        self.programme.pay_period = PayPeriod.MONTH
        self.assertEqual(periods.period_bounds(self.programme, day), (datetime.date(2027, 3, 1), datetime.date(2027, 3, 31)))
        self.assertEqual(periods.period_bounds(self.programme, datetime.date(2028, 2, 10)),
                         (datetime.date(2028, 2, 1), datetime.date(2028, 2, 29)))


class ConfirmationTests(PeriodBase):

    def test_one_declaration_one_confirmation_verifies_every_covered_day(self):
        pp, (w1, w2), end = self.closed_pay()
        detail = api(self.host_user).get(f"{PP}{pp.pk}/").json()
        self.assertEqual((detail["status"], detail["days_count"], detail["total_amount"], len(detail["days"])), ("DUE", 2, 16000, 2))
        self.assertEqual(api(self.host_user).post(f"{PP}{pp.pk}/declare/", {}, format="json").status_code, 400)
        data = self.declare(pp)
        self.assertEqual((data["status"], data["transaction_reference"]), ("AWAITING_ACK", "JP-1001"))
        for w in (w1, w2):
            w.refresh_from_db()
            self.assertEqual(w.status, WageObligationStatus.AWAITING_ACK)
            d = PaymentDeclaration.objects.get(wage_obligation=w)
            self.assertEqual((d.status, d.transaction_reference, d.payee_wallet, d.declared_amount),
                             (PaymentDeclarationStatus.SUBMITTED, "JP-1001", self.seat.payee_wallet, 8000))
        self.assertEqual(self.declare(pp, expect=400)["error"], "not_payable")
        self.assertIn("أكّد الاستلام مرة واحدة", Notification.objects.get(recipient=self.worker, notification_type="PAYMENT_DECLARED").body)
        self.assertEqual(api(self.worker).get(f"{PP}{pp.pk}/").json()["transaction_reference"], "1001")  # last 4 for the worker
        # no partial confirmation through the per-day endpoints
        r = api(self.worker).post(f"/api/v1/wages/{w1.pk}/acknowledge/")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "placement_period"))
        r = api(self.worker).post(f"/api/v1/wages/{w1.pk}/dispute-payment/", {"category": "PAYMENT_NOT_RECEIVED"}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "placement_period"))
        # the worker confirms once, with the password here (or the device in the app)
        self.assertEqual(api(self.worker).post(f"{PP}{pp.pk}/confirm/", {"password": "wrong"}, format="json").status_code, 403)
        self.assertEqual(api(self.host_user).post(f"{PP}{pp.pk}/confirm/", {}, format="json").status_code, 403)
        r = api(self.worker).post(f"{PP}{pp.pk}/confirm/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["status"], "VERIFIED")
        for w in (w1, w2):
            w.refresh_from_db()
            self.assertEqual((w.status, w.proof_level), (WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK))
            self.assertEqual(PaymentDeclaration.objects.get(wage_obligation=w).status, PaymentDeclarationStatus.ACKNOWLEDGED)
        self.assertEqual(AuditEvent.objects.filter(action="payment_acknowledged", details__period_pay_id=pp.pk).count(), 2)
        self.assertEqual(AuditEvent.objects.filter(action="period_pay_confirmed").count(), 1)
        self.assertTrue(Notification.objects.filter(recipient=self.host_user, notification_type="PAYMENT_VERIFIED").exists())
        # support owed follows: both days are verified days in the programme's ledger, as today
        self.assertEqual(sum(1 for d in L.days(self.programme) if d.kind == L.VERIFIED), 2)
        # a second confirmation does nothing
        r = api(self.worker).post(f"{PP}{pp.pk}/confirm/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "not_awaiting"))
        self.assertEqual(AuditEvent.objects.filter(action="period_pay_confirmed").count(), 1)

    def test_a_failure_in_the_middle_rolls_everything_back(self):
        pp, (w1, w2), end = self.closed_pay()
        self.declare(pp)
        real = WageObligation.mark_verified_paid
        calls = []

        def flaky(self_wage, proof_level):
            calls.append(self_wage.pk)
            if len(calls) == 2:
                raise RuntimeError("the second day fails")
            return real(self_wage, proof_level)

        with mock.patch.object(WageObligation, "mark_verified_paid", flaky):
            with self.assertRaises(RuntimeError):
                periods.confirm(pp, self.worker)
        self.assertEqual(len(calls), 2)
        pp.refresh_from_db()
        self.assertEqual(pp.status, PeriodPayStatus.AWAITING_ACK)
        for w in (w1, w2):
            w.refresh_from_db()
            self.assertEqual((w.status, w.proof_level), (WageObligationStatus.AWAITING_ACK, ""))
            self.assertEqual(PaymentDeclaration.objects.get(wage_obligation=w).status, PaymentDeclarationStatus.SUBMITTED)
        self.assertFalse(AuditEvent.objects.filter(action__in=["payment_acknowledged", "period_pay_confirmed"]).exists())

    def test_admin_phone_follow_up_per_day_as_today_then_the_worker_confirms_the_rest(self):
        pp, (w1, w2), end = self.closed_pay()
        self.declare(pp)
        r = api(self.admin).patch(f"/api/v1/wages/{w1.pk}/admin-phone-resolve/", {"action": "confirmed_by_phone", "notes": "اتصلت"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(api(self.worker).get(f"{PP}{pp.pk}/").json()["status"], "AWAITING_ACK")
        api(self.worker).post(f"{PP}{pp.pk}/confirm/", {}, format="json")
        w1.refresh_from_db()
        w2.refresh_from_db()
        self.assertEqual((w1.proof_level, w2.proof_level), (ProofLevel.ADMIN_PHONE, ProofLevel.WORKER_ACK))
        pp.refresh_from_db()
        self.assertEqual(pp.status, PeriodPayStatus.VERIFIED)
        self.assertEqual(sum(1 for d in L.days(self.programme) if d.kind == L.VERIFIED), 1)  # only the worker's own proof counts


class DisputeTests(PeriodBase):

    def test_a_report_disputes_every_day_the_admin_decides_as_today_the_institution_only_reads(self):
        pp, (w1, w2), end = self.closed_pay()
        self.declare(pp)
        self.assertEqual(api(self.worker).post(f"{PP}{pp.pk}/report/", {"category": "LATE"}, format="json").status_code, 400)
        r = api(self.worker).post(f"{PP}{pp.pk}/report/", {"category": "WAGE_DISPUTED", "description": "وصل نصف المبلغ"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["status"], "DISPUTED")
        for w in (w1, w2):
            w.refresh_from_db()
            self.assertEqual(w.status, WageObligationStatus.DISPUTED)
            self.assertEqual(PaymentDeclaration.objects.get(wage_obligation=w).status, PaymentDeclarationStatus.DISPUTED)
            self.assertEqual(Dispute.objects.get(wage_obligation=w).status, DisputeStatus.OPEN)
        self.assertEqual(Dispute.objects.count(), 2)
        self.assertIn("ناقص", Notification.objects.get(recipient=self.host_user, notification_type="PAYMENT_REJECTED").body)
        # the institution reads the dispute and its outcome, never the text, never a phone; cannot decide
        for member in (self.manager, self.me, self.finance):
            data = org_client(member).get(f"/api/v1/org/programmes/{self.programme.pk}/period-pays/").json()
            row = data["period_pays"][0]
            self.assertEqual((row["status"], row["days"][0]["dispute"]["status"], row["days"][0]["dispute"]["outcome"]), ("DISPUTED", "OPEN", None))
            self.assertNotIn("وصل نصف المبلغ", str(data))
            self.assertNotIn("0599", str(data))
            self.assertIn("عامل", row["worker"])
        self.assertEqual(org_client(self.manager).post(f"{PP}{pp.pk}/settle/", {"action": "verify", "review_notes": "x"}, format="json").status_code, 403)
        self.assertEqual(api(self.host_user).post(f"{PP}{pp.pk}/settle/", {"action": "verify", "review_notes": "x"}, format="json").status_code, 403)
        self.assertEqual(api(self.worker).post(f"{PP}{pp.pk}/settle/", {"action": "verify", "review_notes": "x"}, format="json").status_code, 403)
        # the admin settles one day through today's endpoint, the other through the period: reject it
        d1 = PaymentDeclaration.objects.get(wage_obligation=w1)
        r = api(self.admin).post(f"/api/v1/wages/{w1.pk}/declarations/{d1.pk}/verify/", {"action": "verify", "review_notes": "ثبت التحويل"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(api(self.admin).get(f"{PP}{pp.pk}/").json()["status"], "DISPUTED")
        self.assertEqual(api(self.admin).post(f"{PP}{pp.pk}/settle/", {"action": "reject", "review_notes": ""}, format="json").json()["error"], "notes_required")
        r = api(self.admin).post(f"{PP}{pp.pk}/settle/", {"action": "reject", "review_notes": "لم يثبت اليوم الثاني"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        w1.refresh_from_db()
        w2.refresh_from_db()
        self.assertEqual((w1.status, w1.proof_level, w2.status), (WageObligationStatus.VERIFIED_PAID, ProofLevel.DISPUTE_RESOLVED, WageObligationStatus.DUE))
        self.assertEqual(Dispute.objects.filter(status=DisputeStatus.RESOLVED).count(), 2)
        self.assertIn(r.json()["status"], ("DUE", "LATE"))  # the host pays the rejected day again
        self.assertTrue(Notification.objects.filter(recipient=self.host_user, title__startswith="مطلوب دفع أجر فترة").exists())
        self.declare(pp, reference="JP-2002")
        self.assertEqual(PaymentDeclaration.objects.filter(wage_obligation=w2).count(), 2)
        self.assertEqual(PaymentDeclaration.objects.filter(wage_obligation=w1).count(), 1)
        api(self.worker).post(f"{PP}{pp.pk}/confirm/", {}, format="json")
        w2.refresh_from_db()
        self.assertEqual((w2.status, w2.proof_level), (WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK))
        row = org_client(self.finance).get(f"/api/v1/org/programmes/{self.programme.pk}/period-pays/").json()["period_pays"][0]
        self.assertEqual(row["status"], "VERIFIED")
        self.assertEqual({d["dispute"]["outcome"] for d in row["days"]}, {"verified"})
        from placements.tests.helpers import sign_in_member
        sign_in_member(self.client, self.manager)
        html = self.client.get(reverse("programmes:placements")).content.decode()
        self.assertIn("أجور الفترات", html)
        self.assertIn("حُسم: ثبت الدفع", html)


class LatePayTests(PeriodBase):

    def test_late_pauses_the_seat_stops_generation_and_payment_lifts_it_without_backfill(self):
        pp, (w1,), end = self.closed_pay(n=1)
        due = pp.due_date
        on_due = gaza(due, 10)
        periods.tick(on_due)
        pp.refresh_from_db()
        self.assertEqual(pp.status, PeriodPayStatus.DUE)  # due day itself: not late yet; the host was reminded
        self.assertEqual(Notification.objects.filter(recipient=self.host_user, title__startswith="تذكير: أجر فترة").count(), 1)
        late_day = due + datetime.timedelta(days=1)
        periods.tick(gaza(late_day, 0, ))
        periods.tick(gaza(late_day, 1))
        pp.refresh_from_db()
        self.seat.refresh_from_db()
        self.assertEqual((pp.status, pp.late_since, self.seat.status), (PeriodPayStatus.LATE, late_day, SeatStatus.PAUSED_UNPAID))
        self.assertEqual(AuditEvent.objects.filter(action="period_pay_late").count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="seat_paused_unpaid").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.worker, title__startswith="تأخر أجر فترة").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.host_user, title__startswith="تأخر أجر فترة").count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.admin, title__startswith="أجر فترة متأخر").count(), 1)
        self.assertEqual(sorted(OutboxEmail.objects.filter(kind="placements").values_list("to_email", flat=True)),
                         ["finance@p3.org", "manager@p3.org", "me@p3.org"])
        worker_view = api(self.worker).get(f"{PP}{pp.pk}/").json()
        self.assertIn("منذ", worker_view["late_message"])
        self.assertIn("أبلغ عن مشكلة في الأجر", worker_view["late_message"])
        # the host and the admin read their own sentence, never the worker's
        host_view = api(self.host_user).get(f"{PP}{pp.pk}/").json()
        admin_view = api(self.admin).get(f"{PP}{pp.pk}/").json()
        self.assertNotIn("أبلغ عن مشكلة", host_view["late_message"])
        for word in ("منذ", "المقعد متوقف", "سجّل الدفع", "لا تُحتسب"):
            self.assertIn(word, host_view["late_message"])
        self.assertIn(self.placement.business.legal_name, admin_view["late_message"])
        self.assertEqual(len({worker_view["late_message"], host_view["late_message"], admin_view["late_message"]}), 3)
        self.assertEqual([d["wage_status_display"] for d in host_view["days"]], ["مسجَّل"])  # never «قيد الانتظار»
        # no new days while paused
        missed = [late_day + datetime.timedelta(days=i) for i in range(1, 8) if self.placement.is_working_day(late_day + datetime.timedelta(days=i))]
        before = set(JobListing.objects.filter(placement_seat=self.seat).values_list("work_date", flat=True))
        for d in missed:
            self.assertEqual(days.generate(gaza(d, 7)), 0)
            self.assertEqual(days.generate(gaza(d, 20)), 0)
        self.assertEqual(set(JobListing.objects.filter(placement_seat=self.seat).values_list("work_date", flat=True)), before)
        # the host records the payment after the work day began: the pause lifts from tomorrow, nothing is backfilled
        pay_day = missed[-1]
        with mock.patch("django.utils.timezone.now", return_value=gaza(pay_day, 12)):
            self.declare(pp)
        self.seat.refresh_from_db()
        self.assertEqual((self.seat.status, self.seat.generate_from), (SeatStatus.ACTIVE, pay_day + datetime.timedelta(days=1)))
        self.assertTrue(AuditEvent.objects.filter(action="seat_resumed").exists())
        self.assertIn("استؤنف", Notification.objects.filter(recipient=self.worker, related_model="PlacementSeat").latest("created_at").title)
        self.assertEqual(days.generate(gaza(pay_day, 13)), 0)  # not today
        nxt = days.next_working_day(self.placement, pay_day)
        self.assertEqual(days.generate(gaza(nxt, 7)), 1)
        self.assertEqual(set(JobListing.objects.filter(placement_seat=self.seat).values_list("work_date", flat=True)), before | {nxt})
        self.assertEqual(days.ensure_day(self.seat, missed[0], gaza(nxt, 7)), (None, False))
        pp.refresh_from_db()
        self.assertEqual(pp.status, PeriodPayStatus.AWAITING_ACK)
        # declared: the worker is asked to confirm, the host and the admin told it waits; the reference is isolated
        worker_view = api(self.worker).get(f"{PP}{pp.pk}/").json()
        host_view = api(self.host_user).get(f"{PP}{pp.pk}/").json()
        admin_view = api(self.admin).get(f"{PP}{pp.pk}/").json()
        self.assertEqual(worker_view["report_hint"], periods.REPORT_HINT)
        self.assertIn("\u2066JP-1001\u2069", host_view["report_hint"])
        self.assertIn("بانتظار تأكيد العامل", host_view["report_hint"])
        self.assertIn(self.placement.business.legal_name, admin_view["report_hint"])
        self.assertEqual(len({worker_view["report_hint"], host_view["report_hint"], admin_view["report_hint"]}), 3)
        self.assertEqual({d["wage_status_display"] for d in host_view["days"]}, {"بانتظار تأكيد العامل"})
        self.assertIn("\u2066JP-1001\u2069", Notification.objects.filter(recipient=self.worker, title__startswith="أعلنت").latest("created_at").body)
        # the phase 5 hook: an approved extension moves the effective due date
        periods.extend_due_date(pp, due + datetime.timedelta(days=10), self.admin)
        pp.refresh_from_db()
        self.assertEqual(pp.effective_due_date, due + datetime.timedelta(days=10))


class IsolationTests(PeriodBase):

    def test_other_parties_get_404_or_403_and_nothing_answers_while_off(self):
        pp, wages, end = self.closed_pay()
        other_host_user, _ = make_business("+970599840002")
        other_worker = make_worker("+970599840003")
        self.assertEqual(api(other_host_user).get(f"{PP}{pp.pk}/").status_code, 404)
        self.assertEqual(api(other_host_user).post(f"{PP}{pp.pk}/declare/", {"transaction_reference": "X"}, format="json").status_code, 404)
        self.assertEqual(api(other_worker).post(f"{PP}{pp.pk}/confirm/", {}, format="json").status_code, 404)
        self.assertEqual(api(other_worker).get(PP).json(), [])
        self.assertEqual(api(self.worker).post(f"{PP}{pp.pk}/declare/", {"transaction_reference": "X"}, format="json").status_code, 403)
        other_programme = make_programme(name="برنامج آخر")
        stranger = make_member(other_programme, MemberRole.MANAGER, email="manager@other.org")
        self.assertEqual(org_client(stranger).get(f"/api/v1/org/programmes/{self.programme.pk}/period-pays/").status_code, 404)
        self.assertEqual(org_client(self.finance).get(f"/api/v1/org/programmes/{self.programme.pk}/period-pays/").status_code, 200)
        with override_settings(PLACEMENTS_ENABLED=False):
            everyone = (self.worker, self.host_user, self.admin)
            for url, users in ((PP, everyone), (f"{PP}{pp.pk}/", everyone), (f"{PP}{pp.pk}/declare/", (self.host_user,)),
                               (f"{PP}{pp.pk}/confirm/", (self.worker,)), (f"{PP}{pp.pk}/report/", (self.worker,)),
                               (f"{PP}{pp.pk}/settle/", (self.admin,))):
                for user in users:
                    self.assertEqual(api(user).get(url).status_code, 404, url)
                    self.assertEqual(api(user).post(url, {"transaction_reference": "X", "action": "verify", "review_notes": "x"}, format="json").status_code, 404, url)
            self.assertEqual(org_client(self.manager).get(f"/api/v1/org/programmes/{self.programme.pk}/period-pays/").status_code, 404)
            self.assertEqual(periods.tick(gaza(end + datetime.timedelta(days=9), 10)), 0)
            self.assertNotIn("period_pay_status", str(APIClient().get("/api/v1/app/rules/").json()))
        pp.refresh_from_db()
        self.assertEqual(pp.status, PeriodPayStatus.DUE)
