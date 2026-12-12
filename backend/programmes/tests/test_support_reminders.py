"""One reminder for a support payment the business has not answered a day later: fund daily and institution weekly,
in the app and by SMS when SMS_WAGE_REMINDERS_ENABLED, at the wage reminders' evening hour, once per payment, never
after the business answered; from the lazy cycle."""
import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Role, User
from fund.models import DailyPayment
from notifications.models import Notification, NotificationType
from programmes import ledger as L
from programmes import services, support_reminders
from programmes.models import BusinessConfirmation, FundingPath, SupportPayment
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before
from sms.models import SmsMessage, SmsPurpose

GAZA = ZoneInfo("Asia/Gaza")
DAY = datetime.timedelta(days=1)


def gaza(day, hour):
    return datetime.datetime.combine(day, datetime.time(hour), tzinfo=GAZA)


class SupportRemindersTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599880101", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.biz_user, self.business = make_business("+970599880102", name="منشأة التذكير")
        self.programme = make_programme(funding_path=FundingPath.INSTITUTION_DIRECT)
        services.add_business(self.programme, self.business, self.programme.start_date)
        week = saturday_on_or_before(self.programme.start_date)
        self.week = week if week >= self.programme.start_date else week + 7 * DAY
        make_day(self.programme, self.business, make_worker("+970599880103"), self.week + DAY, "VERIFIED_PAID",
                 "WORKER_ACK")
        self.weekly = L.record_payment(self.programme, self.week, self.business.pk, "BANK-1", self.admin)
        fund = make_programme(funding_path=FundingPath.FUND, name="برنامج الصندوق")
        self.daily = DailyPayment.objects.create(programme=fund, business=self.business, work_date=self.week + DAY,
                                                 confirmed_workers=1, rate=2000, amount=2000, reference="F-1",
                                                 recorded_by=self.admin)
        self.paid_at = gaza(timezone.localdate(), 10)
        DailyPayment.objects.filter(pk=self.daily.pk).update(recorded_at=self.paid_at)
        SupportPayment.objects.filter(pk=self.weekly.pk).update(recorded_at=self.paid_at)

    def reminders(self):
        return Notification.objects.filter(recipient=self.biz_user, notification_type__in=(
            NotificationType.DAILY_SUPPORT_REMINDER, NotificationType.SUPPORT_PAYMENT_REMINDER))

    def test_a_day_later_in_the_evening_once(self):
        next_day = self.paid_at.date() + DAY
        self.assertEqual(support_reminders.send(gaza(next_day, 9)), 0)   # a day later, but before the evening
        self.assertEqual(support_reminders.send(gaza(self.paid_at.date(), 19)), 0)  # the same evening: too early
        self.assertEqual(support_reminders.send(gaza(next_day, 18)), 2)
        self.assertEqual(support_reminders.send(gaza(next_day, 21)), 0)  # once per payment
        self.assertEqual(support_reminders.send(gaza(next_day + 3 * DAY, 20)), 0)
        kinds = sorted(self.reminders().values_list("notification_type", flat=True))
        self.assertEqual(kinds, ["DAILY_SUPPORT_REMINDER", "SUPPORT_PAYMENT_REMINDER"])
        weekly = self.reminders().get(notification_type="SUPPORT_PAYMENT_REMINDER")
        self.assertEqual((weekly.related_model, weekly.related_id), ("SupportPayment", str(self.weekly.pk)))
        self.assertIn("«لم أستلمها»", weekly.body)  # the institution payment's button
        self.assertNotIn("لم يصلني", weekly.body)
        daily = self.reminders().get(notification_type="DAILY_SUPPORT_REMINDER")
        self.assertIn("«لم يصلني»", daily.body)
        self.assertFalse(SmsMessage.objects.exists())  # SMS_WAGE_REMINDERS_ENABLED is off
        self.assertIsNotNone(DailyPayment.objects.get(pk=self.daily.pk).reminder_sent_at)

    def test_never_after_the_business_answered(self):
        DailyPayment.objects.filter(pk=self.daily.pk).update(business_status=BusinessConfirmation.CONFIRMED)
        SupportPayment.objects.filter(pk=self.weekly.pk).update(business_status=BusinessConfirmation.NOT_RECEIVED)
        self.assertEqual(support_reminders.send(gaza(self.paid_at.date() + DAY, 19)), 0)
        self.assertFalse(self.reminders().exists())

    @override_settings(SMS_WAGE_REMINDERS_ENABLED=True)
    def test_by_sms_too_when_enabled(self):
        support_reminders.send(gaza(self.paid_at.date() + DAY, 19))
        messages = SmsMessage.objects.filter(purpose=SmsPurpose.SUPPORT_REMINDER_BUSINESS)
        self.assertEqual(messages.count(), 2)
        self.assertEqual({m.phone for m in messages}, {self.biz_user.phone})
        self.assertNotIn("₪", messages.first().body)
        self.assertEqual(messages.first().body, "وَثْب: أكّدوا في التطبيق وصول دفعة الدعم، أو أخبرونا إن لم تصل.")
        self.assertLessEqual(len(messages.first().body), 70)

    def test_from_the_lazy_cycle(self):
        from fund import weekly
        with mock.patch.object(support_reminders, "send", wraps=support_reminders.send) as send:
            weekly.lazy(gaza(self.paid_at.date() + DAY, 19))
        send.assert_called_once()
        self.assertEqual(self.reminders().count(), 2)
