"""Wathb's SMS outbox (HotSMS). Nothing is sent unless SMS_SENDING_ENABLED and HOTSMS_API_TOKEN are set.

- queue(): writes a QUEUED row only, idempotent on the dedupe key.
- send_due(): from the lazy run (fund.weekly.lazy, which the 15-minute cron reaches through app/config). Hands the
  work to a background thread, like notifications.push, so HotSMS never slows the request it runs in; one run at a
  time per process. The command run_fund_check calls run_due() directly.
- Never to a test account or to a number that belongs to one (they may be real people's numbers): the message is
  recorded SKIPPED_TEST and HotSMS is not called.
- run_due(): claims due rows one by one (select_for_update(skip_locked=True): two workers never take the same row),
  at most RUN_LIMIT per run, one HotSMS request per recipient.
- Retry on our own only when the request certainly did not reach HotSMS (DNS failure, connection refused, connect
  timeout). After a read timeout, a 5xx, an answer without request_id, or a run that stopped mid-request, the message
  is UNKNOWN and never resent automatically: the admin decides.
- Logs carry the message id, state and HotSMS code only: never the phone, the body or the token.
"""
import datetime
import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from sms import breaker, hotsms
from sms.models import SmsMessage, SmsPurpose, SmsState

logger = logging.getLogger(__name__)

RUN_LIMIT = 50
MAX_ATTEMPTS = 5
# After attempt n did not reach HotSMS, attempt n + 1 waits RETRY_DELAYS[n - 1].
RETRY_DELAYS = [datetime.timedelta(minutes=m) for m in (5, 15, 30, 60)]
# A claim older than this belongs to a run that stopped mid-request (the read timeout is 15 seconds).
STALE_CLAIM = datetime.timedelta(minutes=5)
INTERRUPTED = "انقطع الإرسال قبل معرفة النتيجة: ربما وصلت الرسالة، فلم تُعَد."
PAUSED = "أُوقف الاتصال بـHotSMS مؤقتًا بعد أعطال متتالية؛ ستُرسل لاحقًا."

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="sms")
_running = threading.Lock()


PROBLEMS = {"sending_off": "الإرسال متوقف: SMS_SENDING_ENABLED ليس true.",
            "no_token": "HOTSMS_API_TOKEN غير مضبوط.",
            "no_sender": "HOTSMS_SENDER غير مضبوط."}


def problem_code():
    """Why nothing can be sent now, as a code (PROBLEMS), or None."""
    if not settings.SMS_SENDING_ENABLED:
        return "sending_off"
    if not settings.HOTSMS_API_TOKEN:
        return "no_token"
    if not settings.HOTSMS_SENDER:
        return "no_sender"
    return None


def problem():
    """Why nothing can be sent now (an Arabic sentence naming the variables), or None."""
    code = problem_code()
    return PROBLEMS[code] if code else None


def provider_mobile(phone):
    """+970599123456 → 970599123456 (HotSMS's format)."""
    return phone.lstrip("+")


def wathb_phone(mobile):
    """HotSMS's {mobile} (970599123456) back to Wathb's E.164, or "" when it is not a Palestinian mobile."""
    from accounts.utils import normalize_phone
    raw = "".join(ch for ch in str(mobile or "") if ch.isdigit() or ch == "+")
    if raw[:3] in ("970", "972"):
        raw = "+" + raw
    try:
        return normalize_phone(raw)
    except ValueError:
        return ""


def mask_phone(phone):
    return f"{phone[:6]}•••••{phone[-2:]}" if len(phone) > 8 else "•••"


TEST_ACCOUNT = "حساب اختبار: لا تُرسل إليه رسائل نصية."


def is_test_phone(phone, user=None):
    """A test account, or a number that belongs to one."""
    from accounts.models import User
    from accounts.test_data import is_test_user
    if user is not None and is_test_user(user):
        return True
    owner = User.objects.filter(phone=phone).select_related("worker_profile", "business_profile").first() \
        if phone else None
    return owner is not None and is_test_user(owner)


def queue(phone, purpose, body, dedupe_key, user=None, **fields):
    """The message for this dedupe key: written QUEUED the first time (SKIPPED_TEST for a test account), returned as
    it is afterwards."""
    defaults = {"phone": phone, "purpose": purpose, "body": body, "user": user, **fields}
    if is_test_phone(phone, user):
        defaults.update(state=SmsState.SKIPPED_TEST, last_error=TEST_ACCOUNT, claimed_at=None)
    try:
        with transaction.atomic():
            return SmsMessage.objects.get_or_create(dedupe_key=dedupe_key[:120], defaults=defaults)[0]
    except IntegrityError:  # the same key at the same moment
        return SmsMessage.objects.get(dedupe_key=dedupe_key[:120])


def send_due():
    """Start a background run (never waits for HotSMS, never raises). False when off or already running."""
    if problem():
        return False
    if not _running.acquire(blocking=False):
        return False
    try:
        _executor.submit(_thread_main)
    except Exception as exc:  # noqa: BLE001
        _running.release()
        logger.warning("SMS run not started (%s)", type(exc).__name__)
        return False
    return True


def _thread_main():
    from django.db import connection
    try:
        run_due()
        from sms import monitor
        monitor.check_due()
    except Exception as exc:  # noqa: BLE001
        logger.error("SMS run failed (%s)", type(exc).__name__)
    finally:
        connection.close()  # the thread's own connection
        _running.release()


def due(now=None):
    now = now or timezone.now()
    return (SmsMessage.objects.filter(state=SmsState.QUEUED)
            .filter(Q(next_attempt_at__isnull=True) | Q(next_attempt_at__lte=now))
            .filter(Q(claimed_at__isnull=True) | Q(claimed_at__lt=now - STALE_CLAIM)))


def run_due(now=None, limit=RUN_LIMIT):
    """Send what is due, synchronously. Returns how many HotSMS accepted."""
    if problem():
        return 0
    sent = 0
    for pk in list(due(now).order_by("pk").values_list("pk", flat=True)[:limit]):
        message = send(pk, now)
        sent += bool(message and message.state in (SmsState.SENT, SmsState.FILTERED))
    return sent


def _claim(pk, now=None):
    now = now or timezone.now()
    with transaction.atomic():
        message = due(now).select_for_update(skip_locked=True).filter(pk=pk).first()
        if message is None:
            return None
        if message.claimed_at is not None:  # a run stopped mid-request: it may have gone out
            message.state, message.claimed_at, message.last_error = SmsState.UNKNOWN, None, INTERRUPTED
            message.next_attempt_at = None
            message.save(update_fields=["state", "claimed_at", "last_error", "next_attempt_at", "updated_at"])
            logger.info("SMS %s: %s (interrupted)", message.pk, message.state)
            return None
        if is_test_phone(message.phone, message.user):  # became a test account after it was queued
            message.state, message.last_error = SmsState.SKIPPED_TEST, TEST_ACCOUNT
            message.save(update_fields=["state", "last_error", "updated_at"])
            return None
        message.attempts += 1
        message.claimed_at = now
        message.save(update_fields=["attempts", "claimed_at", "updated_at"])
    return message


def _raw(value):
    if value is None:
        return ""
    return (value if isinstance(value, str) else json.dumps(value))[:20]


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() not in ("", "0", "false", "no", "null")
    if isinstance(value, (list, dict)):
        return bool(value)
    return bool(value)


def _why(answer):
    """Why HotSMS refused, with its own HTTP status and code (sms.hotsms.explain does not always say them)."""
    text = hotsms.explain(answer)
    if "HTTP" not in text:
        text = f"{text} (HTTP {answer.http_status}، رمز {answer.code or '—'})"
    return text[:200]


def _record(message, answer):
    """Apply HotSMS's answer to a send: its HTTP status and code are kept on the message, success or not."""
    message.provider_http_status = answer.http_status
    message.provider_code, message.provider_message = answer.code, answer.message
    response = answer.data.get("provider_response")
    response = response if isinstance(response, dict) else {}
    if answer.payload is None or answer.http_status >= 500:
        message.state, message.last_error = SmsState.UNKNOWN, _why(answer)
        return
    if not answer.ok:
        if answer.http_status < 300 and answer.status is not False:
            message.state = SmsState.UNKNOWN  # a 2xx we do not understand: it may have gone out
        else:
            message.state = SmsState.FAILED
        message.last_error = _why(answer)
        return
    request_id = str(response.get("request_id") or "")[:32]
    if answer.data.get("provider") != "queue_sms" or not request_id:
        message.state, message.last_error = SmsState.UNKNOWN, "قبلت HotSMS الطلب دون رقم طلب: لا نعرف إن أُرسلت."
        message.request_id = request_id
        return
    refs = response.get("sms_refs")
    message.request_id = request_id
    message.sms_refs = refs if isinstance(refs, list) else ([] if refs is None else [refs])
    message.total_cost = _raw(response.get("total_cost"))
    message.filter_flag, message.filtered = _raw(response.get("filter_flag")), _raw(response.get("filtered"))
    filtered = response.get("filtered")
    try:
        filtered_count = int(filtered) if not isinstance(filtered, (list, dict)) else len(filtered)
    except (TypeError, ValueError):
        filtered_count = 1 if _truthy(filtered) else 0
    if _truthy(response.get("filter_flag")) or filtered_count:
        message.state, message.last_error = SmsState.FILTERED, "حجبت HotSMS الرسالة (filter_flag/filtered)."
    else:
        message.state, message.last_error, message.sent_at = SmsState.SENT, "", timezone.now()


def send(pk, now=None):
    """One attempt for one due message. Never raises; returns the message (None when not due or taken)."""
    try:
        message = _claim(pk, now)
    except Exception as exc:  # noqa: BLE001
        logger.error("SMS %s: not claimed (%s)", pk, type(exc).__name__)
        return None
    if message is None:
        return None
    return _attempt(message)


def _attempt(message, text=None):
    """One HotSMS request for a claimed message (text: what is sent when the stored body is masked). Never raises."""
    pk = message.pk
    try:
        if not breaker.acquire():  # HotSMS keeps failing: not called now; the message waits, its attempt not spent
            message.attempts = max(message.attempts - 1, 0)
            message.claimed_at, message.last_error = None, PAUSED
            message.next_attempt_at = breaker.reopens_at()
            message.save()
            logger.info("SMS %s: not sent, the HotSMS breaker is open", message.pk)
            return message
        try:
            answer = hotsms.send(provider_mobile(message.phone), text or message.body)
        except hotsms.NotReached:
            breaker.failure()
            if message.attempts >= MAX_ATTEMPTS:
                message.state = SmsState.FAILED
                message.last_error = f"تعذّر الوصول إلى HotSMS بعد {message.attempts} محاولات."
                message.next_attempt_at = None
            else:
                message.last_error = "تعذّر الوصول إلى HotSMS؛ ستُعاد المحاولة."
                message.next_attempt_at = timezone.now() + RETRY_DELAYS[message.attempts - 1]
        except hotsms.Unsure as exc:
            breaker.failure()
            message.state = SmsState.UNKNOWN
            message.last_error = f"لم يصل ردّ HotSMS ({exc}): ربما أُرسلت، فلم تُعَد."
        except hotsms.NotConfigured:
            breaker.release()
            message.attempts -= 1
            message.last_error = "HOTSMS_API_TOKEN غير مضبوط."
        else:
            (breaker.failure if breaker.provider_failed(answer) else breaker.success)()
            _record(message, answer)
        message.claimed_at = None
        message.save()
        logger.info("SMS %s: %s (attempt %s, code %s)", message.pk, message.state, message.attempts,
                    message.provider_code)
        return message
    except Exception as exc:  # noqa: BLE001: never break the run; no exception text (it can carry the phone)
        logger.error("SMS %s: not attempted (%s)", pk, type(exc).__name__)
        return None


def send_now(message):
    """The admin's test SMS: this one message at once, in the request."""
    return send(message.pk) or SmsMessage.objects.get(pk=message.pk)


def send_immediately(phone, purpose, masked_body, text, dedupe_key, user=None):
    """A phone code: the user is waiting, so it goes now, in the request. The row is written already claimed, so
    the background run never takes it; only the masked text is stored. Never retried: a message that did not go is
    FAILED (the user asks for a new code)."""
    message = queue(phone, purpose, masked_body, dedupe_key, user=user, attempts=1, claimed_at=timezone.now())
    if message.state != SmsState.QUEUED or message.sent_at:
        return message
    message = _attempt(message, text) or SmsMessage.objects.get(pk=message.pk)
    if message.state == SmsState.QUEUED:
        message.state, message.next_attempt_at = SmsState.FAILED, None
        message.last_error = message.last_error or "تعذّر الوصول إلى HotSMS."
        message.save(update_fields=["state", "next_attempt_at", "last_error", "updated_at"])
    return message


RESENDABLE = (SmsState.FAILED, SmsState.UNKNOWN)


def can_resend(message):
    """«إعادة الإرسال»: FAILED or UNKNOWN, never a phone code (its stored text is masked; the user asks again)."""
    return message.state in RESENDABLE and message.purpose != SmsPurpose.PHONE_CODE


def resend(message):
    """A new message with the same text, linked to the old one, sent now. The old request_id is never reused."""
    stamp = timezone.now().strftime("%Y%m%d%H%M%S%f")
    new = queue(message.phone, message.purpose, message.body, f"resend:{message.pk}:{stamp}", user=message.user,
                resend_of=message)
    if new.state != SmsState.QUEUED:
        return new
    return send_now(new)
