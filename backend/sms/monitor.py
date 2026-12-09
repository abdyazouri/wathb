"""The HotSMS account, read at most every six hours on the background path (sms.outbox): the credits and the
delivery-report webhook's state. The admins get one in-app notification a day when the credits fall below
SMS_LOW_CREDIT_THRESHOLD, or when the webhook is paused or disabled."""
import datetime
import logging
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from sms import hotsms
from sms.models import SmsAccount

logger = logging.getLogger(__name__)
GAZA = ZoneInfo("Asia/Gaza")
EVERY = datetime.timedelta(hours=6)
STOPPED = ("paused", "disabled")
WEBHOOK_STATES = {"active": "يعمل", "paused": "متوقف مؤقتًا", "disabled": "معطّل", "": "غير مربوط"}


def number(value):
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def read():
    """(credits as given or "", webhook state or "", error sentence or ""). Two calls to HotSMS."""
    credits, state, errors = "", "", []
    for name, fetch in (("credits", hotsms.credits), ("webhook", hotsms.webhook)):
        try:
            answer = fetch()
        except (hotsms.NotReached, hotsms.Unsure):
            errors.append("تعذّر الوصول إلى HotSMS.")
            continue
        if not answer.ok:
            errors.append(hotsms.explain(answer))
            continue
        if name == "credits":
            value = answer.data.get("credits")
            credits = "" if value is None else str(value)[:30]
        else:
            state = str(answer.data.get("state") or "").lower()[:20]
    return credits, state, " ".join(dict.fromkeys(errors))[:200]


def refresh(now=None):
    """Read the account now and keep the reading. Returns the SmsAccount row."""
    account = SmsAccount.get()
    account.credits, account.webhook_state, account.check_error = read()
    account.checked_at = now or timezone.now()
    account.save()
    return account


def check_due(now=None):
    """At most every six hours (one process wins the slot), then the alerts."""
    if not hotsms.configured():
        return None
    now = now or timezone.now()
    SmsAccount.get()
    won = SmsAccount.objects.filter(pk=1).filter(Q(checked_at__isnull=True) | Q(checked_at__lt=now - EVERY)) \
        .update(checked_at=now)
    if not won:
        return None
    account = refresh(now)
    alert(account, now)
    return account


def _notify_admins(body):
    from accounts.models import Role, User
    from notifications.models import Notification, NotificationType
    for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
        Notification.objects.create(recipient=admin, notification_type=NotificationType.SMS_ALERT,
                                    title="تنبيه الرسائل النصية", body=body)


def alert(account, now=None):
    """One notification a day per kind; returns the kinds sent."""
    from yawmiyati.money import to_arabic_indic
    today = (now or timezone.now()).astimezone(GAZA).date()
    sent = []
    credits = number(account.credits)
    if credits is not None and credits < settings.SMS_LOW_CREDIT_THRESHOLD and account.low_credit_alerted_on != today:
        shown = account.credits if credits != int(credits) else str(int(credits))
        _notify_admins(f"رصيد الرسائل النصية منخفض: {to_arabic_indic(shown)}. اشحن الرصيد من بوابة HotSMS.")
        account.low_credit_alerted_on = today
        sent.append("low_credit")
    if account.webhook_state in STOPPED and account.webhook_alerted_on != today:
        _notify_admins(f"تقارير تسليم الرسائل النصية متوقفة (الويب هوك {WEBHOOK_STATES[account.webhook_state]}). "
                       "افتح «الرسائل النصية» واضغط «ربط الويب هوك».")
        account.webhook_alerted_on = today
        sent.append("webhook")
    if sent:
        account.save(update_fields=["low_credit_alerted_on", "webhook_alerted_on"])
        logger.info("SMS account alerts: %s", ", ".join(sent))
    return sent


def otp_cap_alert(cap, now=None):
    """The global cap on phone codes was reached: one notification a day to the admins. Returns whether sent."""
    from yawmiyati.money import to_arabic_indic
    today = (now or timezone.now()).astimezone(GAZA).date()
    SmsAccount.get()
    if not SmsAccount.objects.filter(pk=1).exclude(otp_cap_alerted_on=today).update(otp_cap_alerted_on=today):
        return False
    limit, window = ((settings.SMS_OTP_HOURLY_CAP, "في ساعة") if cap == "hourly"
                     else (settings.SMS_OTP_DAILY_CAP, "في يوم"))
    _notify_admins(f"بلغت رموز التحقق الحد ({to_arabic_indic(limit)} {window}): لا تُرسل رموز جديدة حتى ينخفض العدد. "
                   "قد يكون أحدهم يطلب رموزًا كثيرة؛ افتح «الرسائل النصية».")
    logger.info("SMS phone-code cap reached (%s): admins told", cap)
    return True
