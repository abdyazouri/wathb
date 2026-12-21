"""Daily support payments: ready only when everyone is confirmed or absent, the capacity limit, absence and a dispute
after it, the reminders and the next-day call, the hold while a dispute is open, recording a payment and its
notification, attribution and settlement, the wallet kept out of logs, the demo states, institution programmes
unchanged."""
import datetime
import json
from zoneinfo import ZoneInfo

from django.test import override_settings
from django.utils import timezone

from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from fund import attribution, chuffed, daily, services, weekly
from fund.models import CheckTrigger, DailyReminder, ProgrammeWeek, WeekStatus
from fund.tests import test_weekly as tw
from notifications.models import Notification, NotificationType
from programmes.tests.helpers import make_day, make_worker

GAZA = ZoneInfo("Asia/Gaza")
DAY = datetime.timedelta(days=1)
PAST = tw.PAST
D1 = PAST + DAY  # a Sunday in the activated week
TODAY_GAZA = timezone.localdate()


def gaza(day, hour, minute=0):
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=GAZA)


class DailyBase(tw.WeeklyBase):
    def setUp(self):
        super().setUp()
        self.p = self.programme([2])  # capacity 2, quorum 24,000
        self.b = self.p.memberships.first().business
        self.b.support_wallet, self.b.support_wallet_provider = "0599111222", "JAWWAL_PAY"
        self.b.save(update_fields=["support_wallet", "support_wallet_provider"])
        self.fill(30_000)
        weekly.run_check(PAST, CheckTrigger.DEMO)
        tw.WeeklyBase.phone += 100

    def worker(self, name="عامل"):
        tw.WeeklyBase.phone += 1
        return make_worker(f"+9705988{tw.WeeklyBase.phone:05d}", name=name)

    def work(self, worker, status="VERIFIED_PAID", proof="WORKER_ACK", day=D1):
        return make_day(self.p, self.b, worker, day, status, proof)

    def day(self, date=D1, now=None):
        found = [d for d in daily.business_days([self.p], date, date, now=now) if d.business.pk == self.b.pk]
        return found[0] if found else None


class ReadinessTests(DailyBase):
    def test_ready_only_when_everyone_confirmed_or_absent(self):
        a, b = self.worker(), self.worker()
        self.work(a)
        task_b = self.work(b, status="AWAITING_ACK", proof="")
        d = self.day()
        self.assertEqual((d.state, len(d.blocking), len(d.workers)), (daily.WAITING, 1, 2))
        wage = task_b.wage_obligation
        wage.mark_verified_paid("ADMIN_PHONE")  # the admin's phone confirmation counts
        self.assertEqual(self.day().state, daily.READY)

    def test_not_declared_and_all_absent_are_not_ready(self):
        task = self.work(self.worker(), status=None)  # accepted, the business has not declared the wage
        self.assertEqual(self.day().workers[0].status, daily.NOT_DECLARED)
        daily.mark_absent(task, self.admin)
        self.assertEqual(self.day().state, daily.WAITING)  # nobody confirmed: nothing to pay

    def test_the_capacity_limit(self):
        for _ in range(3):
            self.work(self.worker())  # three confirmed, capacity 2
        d = self.day()
        self.assertEqual((d.confirmed, d.counted, d.amount, d.state), (3, 2, 4_000, daily.READY))


class AbsenceAndHoldTests(DailyBase):
    def test_absence_then_a_dispute_holds_the_business(self):
        self.work(self.worker())
        absent = self.work(self.worker(), status=None)
        daily.mark_absent(absent, self.admin)
        note = Notification.objects.get(recipient=absent.worker, notification_type=NotificationType.WORKER_ABSENCE)
        self.assertIn("إن لم يكن ذلك صحيحًا، قدّم اعتراضًا من التطبيق.", note.body)
        d = self.day()
        self.assertEqual((d.state, d.confirmed, d.amount), (daily.READY, 1, 2_000))
        with self.assertRaises(daily.DailyError):
            daily.mark_absent(absent, self.admin)
        dispute = Dispute.objects.create(category="ATTENDANCE_DISPUTED", assignment=absent, raised_by=absent.worker,
                                         description="حضرت", status=DisputeStatus.OPEN)
        self.assertEqual(self.day().state, daily.HELD)
        dispute.status = DisputeStatus.RESOLVED
        dispute.save(update_fields=["status"])
        self.assertEqual(self.day().state, daily.READY)

    def test_any_open_dispute_holds_every_unpaid_day_of_the_business(self):
        self.work(self.worker(), day=D1)
        self.work(self.worker(), day=D1 + DAY)
        daily.record_payment(self.p, self.b, D1, "PAID-1", self.admin)
        other = make_day(self.p, self.b, self.worker(), PAST - 30 * DAY, "DISPUTED", "")  # elsewhere, long ago
        Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=other, raised_by=other.worker,
                               description="x", status=DisputeStatus.IN_REVIEW)
        self.assertEqual(self.day(D1).state, daily.PAID)  # already paid stays paid
        self.assertEqual(self.day(D1 + DAY).state, daily.HELD)
        with self.assertRaises(daily.DailyError):
            daily.record_payment(self.p, self.b, D1 + DAY, "X", self.admin)


class RemindersTests(DailyBase):
    def test_evening_reminders_once_and_the_next_day_call(self):
        awaiting = self.work(self.worker("سامي"), status="AWAITING_ACK", proof="")
        undeclared = self.work(self.worker("رامي"), status=None)
        self.assertEqual(daily.send_reminders(gaza(D1, 17, 59)), 0)
        self.assertEqual(daily.send_reminders(gaza(D1, 18, 30)), 2)
        self.assertEqual(daily.send_reminders(gaza(D1, 21, 0)), 0)  # once
        worker_note = Notification.objects.get(recipient=awaiting.worker, notification_type=NotificationType.WAGE_REMINDER_1D)
        self.assertIn("أكّد استلام أجرك", worker_note.body)
        business_note = Notification.objects.get(recipient=self.b.user, notification_type=NotificationType.WAGE_UNPAID_1D)
        self.assertIn("رامي", business_note.body)
        self.assertEqual(DailyReminder.objects.count(), 2)
        self.assertFalse(any(w.call for w in self.day(now=gaza(D1 + DAY, 23, 59)).workers))
        late = self.day(now=gaza(D1 + 2 * DAY, 0, 1))
        self.assertTrue(all(w.call for w in late.workers))
        self.assertEqual({w.phone for w in late.workers}, {awaiting.worker.phone, undeclared.worker.phone})

    def test_the_scheduled_command_sends_them_too(self):
        from io import StringIO
        from unittest import mock
        from django.core.management import call_command
        self.work(self.worker(), status="AWAITING_ACK", proof="", day=PAST)
        out = StringIO()
        with mock.patch("django.utils.timezone.now", return_value=gaza(TODAY_GAZA, 20)):
            call_command("run_fund_check", stdout=out)
        self.assertIn("Daily support reminders sent: 1.", out.getvalue())
        call_command("run_fund_check", stdout=StringIO())  # once
        self.assertEqual(DailyReminder.objects.count(), 1)

    def test_the_call_shows_name_and_phone_to_admins_only(self):
        self.work(self.worker("سامي"), status="AWAITING_ACK", proof="", day=PAST)
        rows = self.client.get(f"/api/v1/admin/fund/daily/?from={PAST}&to={PAST}", **self.auth()).data
        worker = rows[0]["days"][0]["workers"][0]
        self.assertEqual(worker["call"]["name"], "سامي")
        self.assertTrue(worker["call"]["phone"].startswith("+970"))
        self.assertEqual(rows[0]["days"][0]["state_display"], "ينتظر تأكيد ١ من ١")
        other = self.worker()
        self.assertEqual(self.client.get("/api/v1/admin/fund/daily/", **self.auth(other)).status_code, 403)


class ReminderSmsTests(DailyBase):
    """SMS_WAGE_REMINDERS_ENABLED: the same evening reminders by SMS, once per worker per business-day (one SMS to
    the business for all its undeclared workers); «الدفع اليومي» shows each worker's SMS, the undelivered first."""

    def test_off_by_default(self):
        from sms.models import SmsMessage
        self.work(self.worker(), status="AWAITING_ACK", proof="")
        self.assertEqual(daily.send_reminders(gaza(D1, 18, 30)), 1)
        self.assertEqual(SmsMessage.objects.count(), 0)

    @override_settings(SMS_WAGE_REMINDERS_ENABLED=True)
    def test_queued_once_for_the_same_recipients(self):
        from sms.models import SmsMessage, SmsPurpose, SmsState
        awaiting = self.work(self.worker(), status="AWAITING_ACK", proof="")
        self.work(self.worker(), status=None)
        self.work(self.worker(), status=None)
        self.assertEqual(daily.send_reminders(gaza(D1, 18, 30)), 3)
        daily.send_reminders(gaza(D1, 22, 0))
        worker_sms = SmsMessage.objects.get(purpose=SmsPurpose.WAGE_REMINDER_WORKER)
        business_sms = SmsMessage.objects.get(purpose=SmsPurpose.WAGE_REMINDER_BUSINESS)
        self.assertEqual((worker_sms.phone, worker_sms.user, worker_sms.state),
                         (awaiting.worker.phone, awaiting.worker, SmsState.QUEUED))
        self.assertEqual((business_sms.phone, business_sms.user), (self.b.user.phone, self.b.user))
        for m in (worker_sms, business_sms):
            self.assertLessEqual(len(m.body), 70)
        self.assertEqual(SmsMessage.objects.count(), 2)

    @override_settings(SMS_WAGE_REMINDERS_ENABLED=True)
    def test_never_to_a_test_account(self):
        from sms.models import SmsMessage, SmsState
        tester = self.worker()
        tester.worker_profile.is_test = True
        tester.worker_profile.save(update_fields=["is_test"])
        self.work(tester, status="AWAITING_ACK", proof="")
        daily.send_reminders(gaza(D1, 18, 30))
        self.assertEqual(SmsMessage.objects.get(user=tester).state, SmsState.SKIPPED_TEST)

    @override_settings(SMS_WAGE_REMINDERS_ENABLED=True)
    def test_the_daily_list_shows_the_sms_undelivered_first(self):
        from sms.models import DeliveryStatus, SmsMessage, SmsState
        reached = self.work(self.worker("واصل"), status="AWAITING_ACK", proof="", day=PAST)
        missed = self.work(self.worker("لم تصله"), status="AWAITING_ACK", proof="", day=PAST)
        quiet = self.work(self.worker("بلا رسالة"), status=None, day=PAST)
        daily.send_reminders(gaza(PAST, 19))
        SmsMessage.objects.filter(user=reached.worker).update(state=SmsState.SENT,
                                                              delivery_status=DeliveryStatus.DELIVERED)
        SmsMessage.objects.filter(user=missed.worker).update(state=SmsState.SENT,
                                                             delivery_status=DeliveryStatus.UNDELIVERED)
        workers = self.client.get(f"/api/v1/admin/fund/daily/?from={PAST}&to={PAST}", **self.auth()).data[0][
            "days"][0]["workers"]
        self.assertEqual(workers[0]["name"], "لم تصله")
        self.assertEqual(workers[0]["reminder_sms"]["display"], "الرسالة النصية: لم تصل")
        self.assertTrue(workers[0]["reminder_sms"]["failed"])
        by_name = {w["name"]: w["reminder_sms"] for w in workers}
        self.assertEqual(by_name["واصل"]["delivery_status"], "DELIVERED")
        self.assertIsNone(by_name["بلا رسالة"])  # its reminder went to the business
        self.assertEqual(quiet.worker.sms_messages.count(), 0)


class PaymentTests(DailyBase):
    def test_recording_a_payment_and_its_notification(self):
        self.work(self.worker())
        url = "/api/v1/admin/fund/daily/pay/"
        body = {"programme": self.p.pk, "business": self.b.pk, "date": D1.isoformat(), "reference": ""}
        self.assertEqual(self.client.post(url, body, format="json", **self.auth()).status_code, 400)
        r = self.client.post(url, {**body, "reference": "JP-TRF-77"}, format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["state"], r.data["amount"]["amount"]), (201, "PAID", 2_000))
        note = Notification.objects.get(recipient=self.b.user, notification_type=NotificationType.DAILY_SUPPORT_PAID)
        self.assertTrue(note.body.startswith("وصلتكم حصة الدعم عن يوم"))
        self.assertIn("٢٠ ₪", note.body)
        self.assertEqual(self.client.post(url, {**body, "reference": "again"}, format="json", **self.auth()).status_code, 409)
        listing = self.client.get(f"/api/v1/admin/fund/daily/?from={D1}&to={D1}", **self.auth()).data
        self.assertEqual(listing[0]["days"][0]["wallet"], {"number": "0599111222", "provider": "JAWWAL_PAY"})

    def test_waiting_day_cannot_be_paid(self):
        self.work(self.worker(), status="AWAITING_ACK", proof="")
        with self.assertRaises(daily.DailyError):
            daily.record_payment(self.p, self.b, D1, "X", self.admin)

    def test_the_wallet_never_reaches_the_audit_log(self):
        r = self.client.patch(f"/api/v1/admin/businesses/{self.b.pk}/programme-profile/",
                              {"support_wallet": "0599777888", "support_wallet_provider": "PALPAY"}, format="json",
                              **self.auth())
        self.assertEqual((r.status_code, r.data["support_wallet"]), (200, "+970599777888"))  # stored as E.164
        self.assertNotIn("599777888", json.dumps(list(AuditEvent.objects.values_list("details", flat=True)),
                                                 ensure_ascii=False))

    def test_activation_tells_businesses_they_are_paid_daily(self):
        note = Notification.objects.filter(notification_type=NotificationType.FUND_WEEK_ACTIVATED).first()
        self.assertIn("حصتكم تُصرف يوميًا بعد أن يؤكد كل عمالكم استلام أجورهم.", note.body)


class MoneyTests(DailyBase):
    def test_attribution_and_settlement_read_the_daily_payments(self):
        parsed = chuffed.Parsed(donation_id="d-1", campaign_id="", amount=10_000, currency="USD",
                                converted_amount=10_000, donated_at=timezone.now(), email="a@example.com",
                                first_name="A", category="CONSTRUCTION")
        from fund.models import Campaign
        campaign = Campaign.objects.create(fund=self.fund, title_ar="ح", title_en="C", status="LIVE")
        donation = chuffed.record(parsed, campaign, "CSV")[0]
        services.record_transfer(PAST - 5 * DAY, 50_000, "B", [donation])
        for i in range(2):
            self.work(self.worker(), day=D1 + i * DAY)
        self.work(self.worker(), status="AWAITING_ACK", proof="", day=D1 + 2 * DAY)  # waiting: not due
        daily.record_payment(self.p, self.b, D1, "P-1", self.admin)
        uses, _ = attribution.load()
        # FIFO: the test pool's earlier credit (fill) is not a donation; this donation is the only one.
        self.assertEqual((uses[donation.pk].used, uses[donation.pk].days_funded), (2_000, 1.0))
        pw = ProgrammeWeek.objects.get(programme=self.p)
        self.assertEqual(weekly.week_due(pw), 4_000)  # paid 2,000 + ready 2,000
        weekly.settle(pw)
        pw.refresh_from_db()
        self.assertEqual((pw.status, pw.final_due, pw.released), (WeekStatus.SETTLED, 4_000, 20_000))
        from programmes.summary import summary
        s = summary(self.p)
        self.assertEqual((s["support_due"]["amount"], s["support_paid"]["amount"]), (4_000, 2_000))


class OperatingDaysAndReserveTests(DailyBase):
    def test_a_friday_job_is_neither_supported_nor_paid(self):
        from programmes import services as programme_services
        friday = PAST + 6 * DAY
        self.assertIsNone(programme_services.programme_for(self.b, friday))
        self.assertEqual(programme_services.programme_for(self.b, PAST + 5 * DAY), self.p)  # Thursday
        make_day(self.p, self.b, self.worker(), friday, "VERIFIED_PAID", "WORKER_ACK")  # linked by hand anyway
        self.assertIsNone(self.day(friday))
        with self.assertRaises(daily.DailyError):
            daily.record_payment(self.p, self.b, friday, "X", self.admin)

    def test_the_guard_refuses_an_excess_over_the_week_reserve(self):
        self.b.capacity = 5  # raised mid-week: the reserve (24,000) was for capacity 2
        self.b.save(update_fields=["capacity"])
        for i in range(3):
            for _ in range(5):
                self.work(self.worker(), day=D1 + i * DAY)  # 5 × 2,000 = 10,000 a day
        daily.record_payment(self.p, self.b, D1, "P-1", self.admin)
        daily.record_payment(self.p, self.b, D1 + DAY, "P-2", self.admin)
        with self.assertRaises(daily.DailyError) as ctx:
            daily.record_payment(self.p, self.b, D1 + 2 * DAY, "P-3", self.admin)
        self.assertEqual(str(ctx.exception), "over_reserve")
        rows = self.client.get(f"/api/v1/admin/fund/daily/?from={D1 + 2 * DAY}&to={D1 + 2 * DAY}", **self.auth()).data
        self.assertEqual(rows[0]["days"][0]["blocked_reason"], "يتجاوز المبلغ المحجوز لهذا الأسبوع")
        r = self.client.post("/api/v1/admin/fund/daily/pay/", {"programme": self.p.pk, "business": self.b.pk,
                                                               "date": (D1 + 2 * DAY).isoformat(), "reference": "P-3"},
                             format="json", **self.auth())
        self.assertEqual((r.status_code, r.data["detail"]), (400, "يتجاوز المبلغ المحجوز لهذا الأسبوع"))
        self.assertEqual(daily.week_paid(self.p, PAST), 20_000)

    def test_activation_names_the_supported_days(self):
        note = Notification.objects.filter(notification_type=NotificationType.FUND_WEEK_ACTIVATED).first()
        self.assertIn("الأيام المدعومة: من السبت إلى الخميس.", note.body)


class SevenOperatingDaysTests(tw.WeeklyBase):
    def test_operating_days_seven_still_work(self):
        from programmes import services as programme_services
        p = self.programme([1], days=7)
        b = p.memberships.first().business
        self.fill(20_000)
        weekly.run_check(PAST, CheckTrigger.DEMO)  # reserve 1 × 7 × 2,000 = 14,000
        friday = PAST + 6 * DAY
        self.assertEqual(programme_services.programme_for(b, friday), p)
        make_day(p, b, make_worker("+970599966001"), friday, "VERIFIED_PAID", "WORKER_ACK")
        self.assertEqual(daily.record_payment(p, b, friday, "F-1", self.admin).amount, 2_000)
        note = Notification.objects.filter(notification_type=NotificationType.FUND_WEEK_ACTIVATED).first()
        self.assertIn("الأيام المدعومة: من السبت إلى الجمعة.", note.body)


class InstitutionProgrammesUnchangedTests(tw.WeeklyBase):
    def test_weekly_statement_payment_still_works(self):
        from programmes import ledger as L
        from programmes.tests.helpers import make_business, make_programme
        programme = make_programme(start=PAST - 7 * DAY)
        _, business = make_business("+970599977001")
        from programmes import services as programme_services
        programme_services.add_business(programme, business, programme.start_date)
        make_day(programme, business, make_worker("+970599977002"), PAST + DAY, "VERIFIED_PAID", "WORKER_ACK")
        payment = L.record_payment(programme, PAST, business.pk, "INST-1", self.admin)
        self.assertEqual(payment.amount, programme.support_rate)
        self.assertEqual(daily.business_days([programme]), [])  # the daily flow is for FUND programmes only


@override_settings(DEMO_MODE=True)
class DemoStatesTests(tw.WeeklyBase):
    def test_simulated_week_shows_every_state(self):
        p = self.programme([3, 2])
        self.fill(200_000)
        weekly.run_check(PAST, CheckTrigger.DEMO)
        r = self.client.post("/api/v1/admin/demo/simulate-week/", {"programme": p.pk}, format="json", **self.auth())
        self.assertEqual(r.status_code, 201, r.data)
        days = daily.business_days([p])
        states = [d.state for d in days]
        self.assertEqual(states.count(daily.HELD), 1)
        self.assertEqual(states.count(daily.WAITING), 1)
        self.assertGreater(states.count(daily.READY), len(states) // 2)
        self.assertTrue(any(w.status == daily.ABSENT for d in days for w in d.workers))
