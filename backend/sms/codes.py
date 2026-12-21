"""Phone codes by SMS: Wathb makes and checks its own (never HotSMS's auth/otp endpoints).

- Six ASCII digits from secrets; kept only as salted_hmac(code, phone, purpose), compared in constant time.
- Ten minutes; five wrong attempts kill the code; a new code for the same phone and purpose cancels the older ones.
- Limits from the database (PhoneCode rows, under one advisory lock): 60 seconds between two attempts for the same
  phone and purpose, 3 per phone an hour and 6 a day, 10 per client IP an hour (yawmiyati.request_ip: the address our
  proxy saw, not one the client wrote; still shared behind a carrier's NAT, so the per-phone limits stay the real
  protection). The 60 seconds count every attempt, a failed send included, so a request whose SMS failed cannot reach
  HotSMS again before the gap is over. A code whose SMS certainly did not go out (FAILED: the request never reached
  HotSMS or HotSMS refused it, as sms.outbox classifies it; or SKIPPED_TEST) does not count toward the hourly and
  daily per-phone limits; one that went out or is UNKNOWN does. The per-IP limit counts every code.
- While HotSMS keeps failing (sms.breaker open), a request is answered «busy» at once: no code row, no call.
- A global cap over all phones (SMS_OTP_HOURLY_CAP, SMS_OTP_DAILY_CAP, rolling), counted like the per-phone limits
  (a silent reset code sends nothing and does not count): reached, the answer is 503 «busy», HotSMS is not called,
  and the admins get one notification a day.
- The SMS goes at once (the user is waiting), through sms.outbox with the stored text masked. A test account never
  gets one.
- A right code gives a phone_token (django.core.signing, 15 minutes, single use: PhoneCode.token_used_at).
- Audit events for sent, verified, failed and locked; never the code.
"""
import datetime
import hashlib
import hmac
import logging
import math
import re
import secrets
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.core import signing
from django.db import connection, transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from sms import breaker, outbox, texts
from sms.models import CodePurpose, PhoneCode, SmsPurpose, SmsState

logger = logging.getLogger(__name__)
TTL = datetime.timedelta(minutes=10)
MAX_WRONG = 5
COOLDOWN = datetime.timedelta(seconds=60)
PER_PHONE_HOUR, PER_PHONE_DAY, PER_IP_HOUR = 3, 6, 10
TOKEN_AGE = 15 * 60
TOKEN_SALT = "wathb.phone-token"
HMAC_SALT = "wathb.phone-code"

MESSAGES = {
    "disabled": "التحقق برسالة نصية غير متاح الآن.",
    "cooldown": "انتظر قليلًا قبل طلب رمز جديد.",
    "hourly": "طلبت رموزًا كثيرة لهذا الرقم. حاول بعد ساعة.",
    "daily": "طلبت رموزًا كثيرة لهذا الرقم اليوم. حاول غدًا.",
    "ip": "طلبات كثيرة من هذه الشبكة. حاول بعد ساعة.",
    "send_failed": "تعذّر إرسال الرسالة الآن. اطلب رمزًا جديدًا.",
    "test_account": "لا تُرسل رسائل نصية إلى حسابات الاختبار.",
    "busy": "الخدمة مشغولة الآن، جرّب بعد قليل.",
    "no_code": "لا رمز صالح لهذا الرقم. اطلب رمزًا جديدًا.",
    "wrong": "الرمز غير صحيح.",
    "expired": "انتهت صلاحية الرمز. اطلب رمزًا جديدًا.",
    "locked": "أخطأت في الرمز خمس مرات. اطلب رمزًا جديدًا.",
    "token": "انتهت صلاحية التحقق من الرقم. أكّد رقمك برمز جديد.",
}
STATUS = {"disabled": 503, "busy": 503, "cooldown": 429, "hourly": 429, "daily": 429, "ip": 429, "send_failed": 502}

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sms-code")


class CodeError(Exception):
    def __init__(self, code, retry_after=None, attempts_left=None, cap=None):
        super().__init__(code)
        self.code, self.retry_after, self.attempts_left, self.cap = code, retry_after, attempts_left, cap

    @property
    def detail(self):
        if self.code == "wrong" and self.attempts_left:
            from yawmiyati.money import to_arabic_indic
            return f"الرمز غير صحيح. بقيت {to_arabic_indic(self.attempts_left)} محاولات." if self.attempts_left > 1 \
                else "الرمز غير صحيح. بقيت محاولة واحدة."
        return MESSAGES[self.code]

    @property
    def status(self):
        return STATUS.get(self.code, 400)

    def body(self):
        data = {"error": self.code, "detail": self.detail}
        if self.retry_after is not None:
            data["retry_after"] = self.retry_after
        return data


def available():
    """Codes can be sent now: SMS_OTP_ENABLED, and SMS sending is configured."""
    return bool(settings.SMS_OTP_ENABLED) and outbox.problem() is None


def verification_required():
    """Registration needs a verified phone. Without SMS_OTP_ENABLED nobody could register, so it needs both."""
    return bool(settings.SMS_PHONE_VERIFICATION_REQUIRED and settings.SMS_OTP_ENABLED)


def code_hash(code, phone, purpose):
    return salted_hmac(HMAC_SALT, f"{code}:{phone}:{purpose}", algorithm="sha256").hexdigest()


def new_code():
    return f"{secrets.randbelow(10 ** 6):06d}"


def _lock():
    """One code request at a time (the limits, the global cap included, are read and written in one transaction)."""
    key = int.from_bytes(hashlib.sha256(b"phone-codes").digest()[:8], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def _seconds(delta):
    return max(1, math.ceil(delta.total_seconds()))


# sms.outbox: FAILED only when no SMS can have gone out (never reached HotSMS, or refused by it); UNKNOWN may have.
NOT_SENT = (SmsState.FAILED, SmsState.SKIPPED_TEST)


def counted(rows):
    """The codes that count toward the per-phone limits: all but those whose SMS certainly did not go out (a silent
    reset code, with no SMS, counts)."""
    return rows.exclude(sms__state__in=NOT_SENT)


def check_limits(phone, purpose, ip, now):
    # The gap counts the attempt, not the successful send: every row for this phone and purpose, a failed one included.
    last = PhoneCode.objects.filter(phone=phone, purpose=purpose).order_by("-created_at").first()
    if last and now - last.created_at < COOLDOWN:
        raise CodeError("cooldown", retry_after=_seconds(last.created_at + COOLDOWN - now))
    rows = counted(PhoneCode.objects.filter(phone=phone))
    hour = list(rows.filter(created_at__gt=now - datetime.timedelta(hours=1)).order_by("created_at")
                .values_list("created_at", flat=True))
    if len(hour) >= PER_PHONE_HOUR:
        raise CodeError("hourly", retry_after=_seconds(hour[-PER_PHONE_HOUR] + datetime.timedelta(hours=1) - now))
    day = list(rows.filter(created_at__gt=now - datetime.timedelta(days=1)).order_by("created_at")
               .values_list("created_at", flat=True))
    if len(day) >= PER_PHONE_DAY:
        raise CodeError("daily", retry_after=_seconds(day[-PER_PHONE_DAY] + datetime.timedelta(days=1) - now))
    if ip and PhoneCode.objects.filter(ip_address=ip, created_at__gt=now - datetime.timedelta(hours=1)).count() \
            >= PER_IP_HOUR:
        raise CodeError("ip", retry_after=3600)
    usage = global_usage(now)
    if usage["last_hour"] >= settings.SMS_OTP_HOURLY_CAP:
        raise CodeError("busy", cap="hourly")
    if usage["last_24h"] >= settings.SMS_OTP_DAILY_CAP:
        raise CodeError("busy", cap="daily")


def global_usage(now=None):
    """The codes that count toward the global cap: in the last hour and the last 24 hours."""
    now = now or timezone.now()
    rows = counted(PhoneCode.objects.filter(silent=False))
    return {"last_hour": rows.filter(created_at__gt=now - datetime.timedelta(hours=1)).count(),
            "last_24h": rows.filter(created_at__gt=now - datetime.timedelta(days=1)).count(),
            "hourly_cap": settings.SMS_OTP_HOURLY_CAP, "daily_cap": settings.SMS_OTP_DAILY_CAP}


def audit(action, code, ip=None, actor=None, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=actor, action=action, model_name="PhoneCode", object_id=str(code.pk),
                              details={"purpose": code.purpose, **details}, ip_address=ip)


def issue(phone, purpose, ip=None, user=None, send=True, background=False):
    """Make a code (cancelling the older unused ones) and send it. send=False: a silent code, so a reset request for
    a number that gets no SMS looks the same everywhere. background=True: the SMS leaves at once on a thread, so the
    answer's timing does not tell whether one was sent. Raises CodeError."""
    now = timezone.now()
    code = new_code()
    if send and breaker.blocked(now):  # HotSMS keeps failing: «busy» at once, no code row, no call
        raise CodeError("busy")
    try:
        with transaction.atomic():
            _lock()
            check_limits(phone, purpose, ip, now)
            PhoneCode.objects.filter(phone=phone, purpose=purpose, consumed_at__isnull=True,
                                     cancelled_at__isnull=True).update(cancelled_at=now)
            row = PhoneCode.objects.create(phone=phone, purpose=purpose, user=user,
                                           code_hash=code_hash(code, phone, purpose), expires_at=now + TTL,
                                           ip_address=ip, created_at=now, silent=not send)
    except CodeError as exc:
        if exc.code == "busy":  # outside the rolled-back transaction
            from sms import monitor
            monitor.otp_cap_alert(exc.cap, now)
        raise
    if not send:
        return row
    if background:
        _executor.submit(_send_in_thread, row.pk, code, ip)
        return row
    _send(row, code, ip)
    return row


def _send_in_thread(pk, code, ip):
    try:
        _send(PhoneCode.objects.get(pk=pk), code, ip)
    except CodeError:
        pass  # recorded on the SmsMessage and in the audit log; the answer was already the generic one
    except Exception as exc:  # noqa: BLE001
        logger.error("Phone code %s: not sent (%s)", pk, type(exc).__name__)
    finally:
        connection.close()


def _send(row, code, ip):
    message = outbox.send_immediately(row.phone, SmsPurpose.PHONE_CODE, texts.phone_code_masked(row.purpose),
                                      texts.phone_code(code, row.purpose),
                                      f"code:{row.pk}", user=row.user)
    PhoneCode.objects.filter(pk=row.pk).update(sms=message)
    audit("phone_code_sent", row, ip, actor=row.user, sms_state=message.state)
    if message.state == SmsState.SKIPPED_TEST:
        raise CodeError("test_account")
    if message.state != SmsState.SENT:
        # The gap applies whatever the outcome: the next attempt waits the full COOLDOWN from this one.
        raise CodeError("send_failed", retry_after=_seconds(row.created_at + COOLDOWN - timezone.now()))


def clean_code(raw):
    """Arabic-Indic digits and spaces as people type them → six ASCII digits, or ""."""
    digits = "".join(str(unicodedata.decimal(ch, ch)) for ch in str(raw or "") if not ch.isspace())
    return digits if re.fullmatch(r"[0-9]{6}", digits) else ""


def verify(phone, purpose, raw_code, user=None, ip=None):
    """The latest live code for the phone and purpose. Returns the PhoneCode (consumed) or raises CodeError."""
    now = timezone.now()
    code = clean_code(raw_code)
    outcome = None
    with transaction.atomic():
        rows = PhoneCode.objects.select_for_update().filter(phone=phone, purpose=purpose, consumed_at__isnull=True,
                                                             cancelled_at__isnull=True)
        if user is not None:
            rows = rows.filter(user=user)
        row = rows.order_by("-created_at").first()
        if row is None:
            raise CodeError("no_code")
        if row.wrong_attempts >= MAX_WRONG:
            raise CodeError("locked")
        if row.expires_at <= now:
            raise CodeError("expired")
        if code and hmac.compare_digest(row.code_hash, code_hash(code, phone, purpose)):
            row.consumed_at = now
            row.save(update_fields=["consumed_at"])
            outcome = "verified"
        else:
            row.wrong_attempts += 1
            row.save(update_fields=["wrong_attempts"])
            outcome = "locked" if row.wrong_attempts >= MAX_WRONG else "wrong"
    if outcome == "verified":
        audit("phone_code_verified", row, ip, actor=user)
        return row
    audit("phone_code_failed", row, ip, actor=user, wrong_attempts=row.wrong_attempts)
    if outcome == "locked":
        audit("phone_code_locked", row, ip, actor=user)
        raise CodeError("locked")
    raise CodeError("wrong", attempts_left=MAX_WRONG - row.wrong_attempts)


def token_for(row):
    return signing.dumps({"id": row.pk, "phone": row.phone, "purpose": row.purpose}, salt=TOKEN_SALT)


def check_token(token, phone, purpose, consume=False):
    """The PhoneCode behind a phone_token for this phone and purpose (consume=True: used now, once). Raises
    CodeError("token")."""
    try:
        data = signing.loads(str(token or ""), salt=TOKEN_SALT, max_age=TOKEN_AGE)
    except signing.BadSignature:
        raise CodeError("token")
    if not isinstance(data, dict) or data.get("phone") != phone or data.get("purpose") != purpose:
        raise CodeError("token")
    row = PhoneCode.objects.filter(pk=data.get("id"), phone=phone, purpose=purpose, consumed_at__isnull=False,
                                   token_used_at__isnull=True).first()
    if row is None:
        raise CodeError("token")
    if consume and not PhoneCode.objects.filter(pk=row.pk, token_used_at__isnull=True).update(
            token_used_at=timezone.now()):
        raise CodeError("token")
    return row


__all__ = ["CodeError", "CodePurpose", "available", "verification_required", "issue", "verify", "token_for",
           "check_token"]
