"""The SMS admin rules, shared by the admin API (sms.admin_api, the phone apps) and the admin web panel
(adminweb.sms), so the two can never differ.

- summary(): sending on or off (and why), the HotSMS account read now, the phone-code counts and the last 7 days.
- messages(filters): the message list, newest first, narrowed by purpose, state, delivery status (or "NONE": no
  report yet) and creation date (Gaza days, both ends included). message_json() is each row, phone masked.
- send_test(), connect_webhook(), resend(): each raises ActionError(code, detail, status) where the API answered an
  error; detail is the API's own Arabic sentence (sometimes HotSMS's explanation), code lets the panel say it in
  its language.
The webhook URL, HOTSMS_DLR_KEY and HOTSMS_API_TOKEN never leave these functions: not in a return value, an error or
an audit event.
"""
import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count
from django.utils import timezone

from programmes.services import audit
from sms import codes, hotsms, monitor, outbox, texts
from sms.models import DeliveryStatus, SmsAccount, SmsMessage, SmsPurpose, SmsState

GAZA = ZoneInfo("Asia/Gaza")
NO_REPORT = "NONE"
DLR_PATH = "/hooks/hotsms/dlr/"
UNREACHABLE = "تعذّر الوصول إلى HotSMS. حاول بعد قليل."
MAY_ARRIVE_TWICE = ("لا نعرف إن وصلت هذه الرسالة: ربما وصلت، فإن أعدت إرسالها قد تصل مرتين. "
                    "أرسل مع confirm_unknown لتأكيد الإعادة.")


class ActionError(Exception):
    """code: what went wrong; detail: the API's Arabic sentence; reason: a finer code (outbox.PROBLEMS,
    CONNECT_PROBLEMS); answer: HotSMS's answer, when it refused (hotsms.explain says it in either language)."""

    def __init__(self, code, detail, status=400, reason=None, answer=None):
        super().__init__(code)
        self.code, self.detail, self.status, self.reason, self.answer = code, detail, status, reason, answer


# ── reading ──────────────────────────────────────────────────────────────────────

def message_json(m):
    return {"id": m.pk, "phone": outbox.mask_phone(m.phone), "purpose": m.purpose,
            "purpose_display": m.get_purpose_display(), "state": m.state, "state_display": m.get_state_display(),
            "delivery_status": m.delivery_status,
            "delivery_display": m.get_delivery_status_display() if m.delivery_status else "",
            "attempts": m.attempts, "last_error": m.last_error, "provider_http_status": m.provider_http_status,
            "provider_code": m.provider_code,
            "total_cost": m.total_cost, "created_at": m.created_at.isoformat(),
            "sent_at": m.sent_at.isoformat() if m.sent_at else None,
            "delivery_reported_at": m.delivery_reported_at.isoformat() if m.delivery_reported_at else None,
            "can_resend": outbox.can_resend(m), "resend_of": m.resend_of_id}


def account_json(account):
    state = account.webhook_state if account.webhook_state in monitor.WEBHOOK_STATES else ""
    credits = monitor.number(account.credits)
    return {"credits": account.credits, "credits_low": credits is not None
            and credits < settings.SMS_LOW_CREDIT_THRESHOLD,
            "webhook_state": account.webhook_state,
            "webhook_display": monitor.WEBHOOK_STATES.get(state, account.webhook_state),
            "checked_at": account.checked_at.isoformat() if account.checked_at else None,
            "error": account.check_error}


CONNECT_PROBLEMS = {"no_token": "HOTSMS_API_TOKEN غير مضبوط.",
                    "dlr_key": "HOTSMS_DLR_KEY غير مضبوط (٣٢ حرفًا على الأقل).",
                    "base_url": "PUBLIC_BASE_URL يجب أن يبدأ بـ https://."}


def connect_problem_code():
    if not settings.HOTSMS_API_TOKEN:
        return "no_token"
    if len(settings.HOTSMS_DLR_KEY) < 32:
        return "dlr_key"
    from urllib.parse import urlsplit
    base = urlsplit(settings.PUBLIC_BASE_URL)
    if base.scheme != "https" or not base.netloc:
        return "base_url"
    return None


def connect_problem():
    code = connect_problem_code()
    return CONNECT_PROBLEMS[code] if code else None


def summary():
    """As GET summary/: reads the HotSMS account now when it is configured."""
    account = monitor.refresh() if hotsms.configured() else SmsAccount.get()
    since = timezone.now() - datetime.timedelta(days=7)
    recent = SmsMessage.objects.filter(created_at__gte=since)
    by_state = dict(recent.values_list("state").annotate(n=Count("pk")))
    by_delivery = dict(recent.exclude(delivery_status="").values_list("delivery_status").annotate(n=Count("pk")))
    return {
        "enabled": outbox.problem() is None, "problem": outbox.problem() or "",
        "configured": hotsms.configured(), "sender": settings.HOTSMS_SENDER,
        "wage_reminders": settings.SMS_WAGE_REMINDERS_ENABLED,
        "low_credit_threshold": settings.SMS_LOW_CREDIT_THRESHOLD,
        "can_connect_webhook": not connect_problem(),
        "phone_codes": codes.global_usage(),
        "account": account_json(account),
        "last_7_days": {
            "states": [{"state": s, "display": s.label, "count": by_state.get(s.value, 0)} for s in SmsState],
            "deliveries": [{"status": s, "display": s.label, "count": by_delivery.get(s.value, 0)}
                           for s in DeliveryStatus]},
    }


def _day(value):
    try:
        return datetime.date.fromisoformat(str(value or ""))
    except ValueError:
        return None


def clean_filters(params):
    """The filters understood, from query parameters (unknown values are dropped, never an error)."""
    out = {}
    if params.get("purpose") in SmsPurpose.values:
        out["purpose"] = params["purpose"]
    if params.get("state") in SmsState.values:
        out["state"] = params["state"]
    if params.get("delivery") in (*DeliveryStatus.values, NO_REPORT):
        out["delivery"] = params["delivery"]
    for key in ("from", "to"):
        day = _day(params.get(key))
        if day:
            out[key] = day
    return out


def messages(filters=None):
    """SmsMessage rows, newest first, narrowed by clean_filters() output."""
    f = filters or {}
    rows = SmsMessage.objects.all()
    if "purpose" in f:
        rows = rows.filter(purpose=f["purpose"])
    if "state" in f:
        rows = rows.filter(state=f["state"])
    if "delivery" in f:
        rows = rows.filter(delivery_status="" if f["delivery"] == NO_REPORT else f["delivery"])
    if "from" in f:
        rows = rows.filter(created_at__gte=datetime.datetime.combine(f["from"], datetime.time.min, tzinfo=GAZA))
    if "to" in f:
        rows = rows.filter(created_at__lt=datetime.datetime.combine(f["to"] + datetime.timedelta(days=1),
                                                                    datetime.time.min, tzinfo=GAZA))
    return rows


# ── acting ───────────────────────────────────────────────────────────────────────

def send_test(admin, ip=None):
    """«رسالة تجريبية لرقمي»: the fixed text to the admin's own registered phone, sent now; one a minute.
    Returns (ok, the API's sentence, message)."""
    reason = outbox.problem()
    if reason:
        raise ActionError("disabled", reason, reason=outbox.problem_code())
    minute = timezone.now().strftime("%Y%m%d%H%M")
    message = outbox.queue(admin.phone, SmsPurpose.TEST, texts.TEST, f"test:{admin.pk}:{minute}", user=admin)
    if message.state != SmsState.QUEUED or message.attempts:
        raise ActionError("once_a_minute", "أرسلت رسالة تجريبية قبل أقل من دقيقة.", 429)
    message = outbox.send_now(message)
    audit(admin, "sms_test_sent", "SmsMessage", message.pk, ip=ip, state=message.state)
    sentences = {
        SmsState.SENT: "قبلت HotSMS الرسالة. تصلك خلال دقيقة، ويظهر تقرير التسليم هنا إن كان الويب هوك مربوطًا.",
        SmsState.FILTERED: "حجبت HotSMS الرسالة.",
        SmsState.QUEUED: "تعذّر الوصول إلى HotSMS؛ ستُعاد المحاولة تلقائيًا.",
    }
    return (message.state == SmsState.SENT,
            sentences.get(message.state, message.last_error or message.get_state_display()), message)


def webhook_url():
    """The delivery-report URL HotSMS calls: each variable as a named query parameter, our key first. Built and used
    here only: never returned to a caller, shown or logged."""
    from urllib.parse import quote
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return (f"{base}{DLR_PATH}?key={quote(settings.HOTSMS_DLR_KEY, safe='')}"
            "&rid={request_id}&mid={message_id}&to={mobile}&st={status_code}&s={status}&t={dlr_time}")


def connect_webhook(admin, ip=None):
    """«ربط الويب هوك»: saves the webhook URL (webhook_url(), never shown) at HotSMS and asks for a test report.
    Returns (test_ok, the API's sentence, the account re-read)."""
    reason = connect_problem()
    if reason:
        raise ActionError("cannot_connect", reason, reason=connect_problem_code())
    try:
        saved = hotsms.save_webhook(webhook_url())
        if not saved.ok:
            raise ActionError("provider", hotsms.explain(saved), answer=saved)
        tested = hotsms.test_webhook()
    except (hotsms.NotReached, hotsms.Unsure):
        raise ActionError("unreachable", UNREACHABLE, 502)
    audit(admin, "sms_webhook_connected", "SmsAccount", 1, ip=ip, test_ok=tested.ok)
    account = monitor.refresh()
    sentence = ("رُبط الويب هوك، وطلبنا من HotSMS تقريرًا تجريبيًا." if tested.ok
                else f"رُبط الويب هوك، وتعذّر التقرير التجريبي: {hotsms.explain(tested)}")
    return tested.ok, sentence, account


def resend(admin, message, confirm_unknown=False, ip=None):
    """«إعادة الإرسال» of a FAILED or UNKNOWN message (never a phone code): a new message, sent now. UNKNOWN needs
    confirm_unknown (it may arrive twice). Returns the new message."""
    if not outbox.can_resend(message):
        raise ActionError("not_resendable", "تُعاد فقط رسالة تعذّر إرسالها أو غير مؤكدة، ولا يُعاد رمز تحقق.")
    reason = outbox.problem()
    if reason:
        raise ActionError("disabled", reason, reason=outbox.problem_code())
    if message.state == SmsState.UNKNOWN and confirm_unknown is not True:
        raise ActionError("may_arrive_twice", MAY_ARRIVE_TWICE, 409)
    new = outbox.resend(message)
    audit(admin, "sms_resent", "SmsMessage", new.pk, ip=ip, resend_of=message.pk, old_state=message.state,
          state=new.state)
    return new
