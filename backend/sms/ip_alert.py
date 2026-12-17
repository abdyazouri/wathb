"""HotSMS refused a call because the server's IP is not on the account's allow list (HTTP 403, code 1402): the
admins get an in-app notification (and its push) at once, with the server's current outbound IP to add in the HotSMS
portal (Settings > Security). Once per IP, and again at most every RESEND if it keeps failing. Never breaks the call
it runs in. The IP is HotSMS's own if its message names one, otherwise what an echo service sees."""
import datetime
import logging
import re

import requests
from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)
ECHO_URL = "https://api.ipify.org?format=json"
RESEND = datetime.timedelta(hours=6)
IPV4 = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


def outbound_ip(answer=None):
    found = IPV4.search(answer.message) if answer is not None and answer.message else None
    if found:
        return found.group(1)
    try:
        r = requests.get(ECHO_URL, timeout=(3, 5))
        ip = str(r.json().get("ip") or "")[:45]
        return ip if IPV4.fullmatch(ip) or ":" in ip else ""
    except Exception:  # noqa: BLE001: the alert goes out without the IP rather than not at all
        logger.warning("Outbound IP lookup failed")
        return ""


def report(answer, now=None):
    try:
        return _report(answer, now or timezone.now())
    except Exception:  # noqa: BLE001
        logger.exception("The HotSMS IP alert failed")
        return False


def _report(answer, now):
    from accounts.models import Role, User
    from notifications.models import Notification, NotificationType
    from programmes.services import audit
    from sms.models import SmsAccount
    ip = outbound_ip(answer)
    with transaction.atomic():
        SmsAccount.get()
        account = SmsAccount.objects.select_for_update().get(pk=1)
        if account.ip_alerted == ip and account.ip_alerted_at and now - account.ip_alerted_at < RESEND:
            return False
        account.ip_alerted, account.ip_alerted_at = ip, now
        account.save(update_fields=["ip_alerted", "ip_alerted_at"])
        where = f"أضف العنوان {ip} في بوابة HotSMS" if ip else "لم نعرف عنوان الخادم الآن؛ اسأل دعم Render عنه وأضفه في بوابة HotSMS"
        body = (f"رفضت HotSMS الإرسال لأن عنوان IP الخادم غير مسموح (رمز 1402). {where} (Settings > Security)، "
                "ثم أعد إرسال الرسائل الفاشلة من «الرسائل النصية».")
        for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
            Notification.objects.create(recipient=admin, notification_type=NotificationType.SMS_ALERT,
                                        title="HotSMS رفضت عنوان الخادم", body=body)
        audit(None, "sms_ip_not_allowed", "SmsAccount", 1, ip=ip)
    return True
