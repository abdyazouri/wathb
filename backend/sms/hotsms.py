"""The HotSMS REST API v2 (https://hotsms.ps/api/rest/v2), with the static API token from the portal (Settings >
Security) as a Bearer header. Never auth/login (it can issue a new token and break the stored one), never the token
in a query string, never the token in a log.

Every answer is {"status", "code", "message", "data"}; success is code 1001. A request that certainly did not reach
HotSMS (DNS failure, connection refused, connect timeout) raises NotReached; any other transport error (a read
timeout, a dropped connection) raises Unsure: the request may have been received.
"""
import logging

import requests
from django.conf import settings
from urllib3.exceptions import ConnectTimeoutError

logger = logging.getLogger(__name__)

BASE_URL = "https://hotsms.ps/api/rest/v2"
TIMEOUT = (5, 15)  # seconds: connect, read
SUCCESS = 1001


class NotConfigured(Exception):
    pass


class NotReached(Exception):
    """The request certainly did not reach HotSMS: safe to try again."""


class Unsure(Exception):
    """The request may have reached HotSMS: never resend on our own."""


class Answer:
    def __init__(self, http_status, payload):
        self.http_status = http_status
        self.payload = payload if isinstance(payload, dict) else None
        p = self.payload or {}
        self.status = p.get("status")
        self.code = p.get("code") if isinstance(p.get("code"), int) else None
        self.message = str(p.get("message") or "")[:200]
        self.data = p.get("data") if isinstance(p.get("data"), dict) else {}

    @property
    def ok(self):
        return self.http_status < 300 and self.status is True and self.code == SUCCESS


def configured():
    return bool(settings.HOTSMS_API_TOKEN)


def _not_reached(exc):
    if isinstance(exc, requests.exceptions.ConnectTimeout):
        return True
    if isinstance(exc, requests.exceptions.ConnectionError) and not isinstance(exc, requests.exceptions.SSLError):
        reason = getattr(exc.args[0], "reason", None) if exc.args else None
        # urllib3: NewConnectionError (refused) and NameResolutionError (DNS) are ConnectTimeoutErrors.
        return isinstance(reason, ConnectTimeoutError)
    return False


def call(method, path, json=None, params=None):
    if not configured():
        raise NotConfigured("HOTSMS_API_TOKEN")
    headers = {"Authorization": f"Bearer {settings.HOTSMS_API_TOKEN}", "Accept": "application/json",
               "Content-Type": "application/json"}
    try:
        r = requests.request(method, BASE_URL + path, json=json, params=params, headers=headers, timeout=TIMEOUT)
    except requests.exceptions.RequestException as exc:
        logger.warning("HotSMS %s %s: %s", method, path, type(exc).__name__)
        if _not_reached(exc):
            raise NotReached(type(exc).__name__) from None
        raise Unsure(type(exc).__name__) from None
    try:
        payload = r.json()
    except ValueError:
        payload = None
    answer = Answer(r.status_code, payload)
    logger.info("HotSMS %s %s: HTTP %s, code %s", method, path, r.status_code, answer.code)
    if ip_refused(answer):
        from sms import ip_alert
        ip_alert.report(answer)  # the admins at once, with the server's outbound IP; never breaks the call
    return answer


IP_NOT_ALLOWED = 1402


def ip_refused(answer):
    return answer.http_status == 403 and answer.code == IP_NOT_ALLOWED


def send(mobile, message):
    """mobile without the plus (970599…)."""
    return call("POST", "/messages/send", json={"mobile": mobile, "message": message, "sender": settings.HOTSMS_SENDER})


def summary(mobile, message):
    """Routing, segments, cost and can_send; nothing is sent or charged."""
    return call("POST", "/messages/send/summary",
                json={"mobile": mobile, "message": message, "sender": settings.HOTSMS_SENDER})


def credits():
    return call("GET", "/credits")


def webhook():
    return call("GET", "/webhooks/dlr")


def save_webhook(url):
    return call("PUT", "/webhooks/dlr", json={"url": url})


def test_webhook():
    return call("POST", "/webhooks/dlr/test")


def deliveries(limit=20):
    return call("GET", "/webhooks/dlr/deliveries", params={"limit": limit})


ERRORS = {
    1004: "رفضت HotSMS الرمز: راجع HOTSMS_API_TOKEN (انسخه من البوابة: Settings > Security).",
    1401: "خدمة الـAPI غير مفعّلة على حساب HotSMS.",
    1402: "رفضت HotSMS عنوان IP الخادم (1402): أضفه في بوابة HotSMS (Settings > Security). أُرسل العنوان للمشرفين.",
    1703: "لا رقم جوال مسجّل في حساب HotSMS لتصله الرسالة التجريبية.",
}


def explain(answer):
    """A short Arabic sentence for an answer that is not a success."""
    if answer.code in ERRORS:
        return ERRORS[answer.code]
    if answer.http_status == 422:
        return "رفضت HotSMS البيانات (422): راجع الرقم والنص واسم المرسل HOTSMS_SENDER."
    if answer.code and 1801 <= answer.code <= 1806:
        return f"خطأ في الويب هوك عند HotSMS ({answer.code})."
    if answer.http_status >= 500:
        return f"خطأ عند HotSMS (HTTP {answer.http_status})."
    return f"ردّت HotSMS بخطأ (HTTP {answer.http_status}، رمز {answer.code or '—'})."
