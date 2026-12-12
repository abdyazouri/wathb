"""One reminder for a support payment the business has not answered.

A business gets one notification when a support payment is recorded (fund DAILY_SUPPORT_PAID, institution
SUPPORT_PAYMENT_RECORDED). If a day later it has neither confirmed receipt nor said it did not receive it, it gets one
reminder: in the app, naming the button of its kind («لم يصلني» for a fund daily payment, «لم أستلمها» for an
institution's weekly one), and by SMS too when SMS_WAGE_REMINDERS_ENABLED (one text for both, naming neither). It is sent from the same lazy cycle and at the same
evening hour as the wage reminders (fund.daily.REMINDER_HOUR, Gaza time), once per payment
(reminder_sent_at, claimed before anything is sent). Still unanswered after RECONCILIATION_SUPPORT_DAYS, the payment
appears in the weekly reconciliation.
"""
import datetime

from django.conf import settings
from django.utils import timezone

WAIT = datetime.timedelta(days=1)


def _claim(model, pk, now):
    """Mark the payment reminded; False if another run already did (two lazy calls at once)."""
    return model.objects.filter(pk=pk, reminder_sent_at__isnull=True).update(reminder_sent_at=now) == 1


def _remind(user, notification_type, body, related_model, related_id, sms_key):
    from notifications.models import Notification
    Notification.objects.create(recipient=user, notification_type=notification_type, title="تذكير", body=body,
                                related_model=related_model, related_id=related_id)
    if settings.SMS_WAGE_REMINDERS_ENABLED:
        import sms
        from sms import texts
        from sms.models import SmsPurpose
        sms.queue(user.phone, SmsPurpose.SUPPORT_REMINDER_BUSINESS, texts.SUPPORT_REMINDER, sms_key, user=user)


def send(now=None):
    """The reminders due now; returns how many were sent."""
    from fund.daily import GAZA, REMINDER_HOUR
    from fund.models import DailyPayment
    from notifications.models import NotificationType
    from programmes.ledger import week_number
    from programmes.models import BusinessConfirmation, SupportPayment
    from programmes.views import Fmt
    from yawmiyati.money import to_arabic_indic
    now = now or timezone.now()
    if now.astimezone(GAZA).hour < REMINDER_HOUR:
        return 0
    sent = 0
    due = DailyPayment.objects.filter(business_status=BusinessConfirmation.PENDING, reminder_sent_at__isnull=True,
                                      recorded_at__lte=now - WAIT).select_related("business__user")
    for p in due:
        if not _claim(DailyPayment, p.pk, now):
            continue
        _remind(p.business.user, NotificationType.DAILY_SUPPORT_REMINDER,
                f"هل وصلتكم حصة الدعم عن يوم {Fmt('ar').date(p.work_date)}؟ أكّدوا الاستلام من «دفعات الدعم»، "
                "أو اضغطوا «لم يصلني».", "Programme", str(p.programme_id), f"support-reminder:daily:{p.pk}")
        sent += 1
    due = SupportPayment.objects.filter(business_status=BusinessConfirmation.PENDING, reminder_sent_at__isnull=True,
                                        recorded_at__lte=now - WAIT).select_related(
        "line__business__user", "line__statement__programme__institution")
    for p in due:
        if not _claim(SupportPayment, p.pk, now):
            continue
        programme = p.line.statement.programme
        week = to_arabic_indic(week_number(programme, p.line.statement.week_start))
        _remind(p.line.business.user, NotificationType.SUPPORT_PAYMENT_REMINDER,
                f"هل وصلتكم دفعة الدعم من {programme.institution.name} عن الأسبوع {week}؟ أكّدوا الاستلام من "
                "«دفعات الدعم»، أو اضغطوا «لم أستلمها».", "SupportPayment", str(p.pk), f"support-reminder:weekly:{p.pk}")
        sent += 1
    return sent
