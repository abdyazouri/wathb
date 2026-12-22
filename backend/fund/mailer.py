"""The fund's emails leave the server (any SMTP provider: settings.EMAIL_*; nothing is sent unless
EMAIL_SENDING_ENABLED).

- queue(): send on commit, right after the email is created.
- send_due(): the lazy run (admin fund calls, app config, the 15-minute cron) retries pending ones, spaced out,
  five attempts at most; then the email is FAILED and the admin can send it again.
- Once sent, the reference code in the stored body becomes WTHB-••••-last4: the code is nowhere in plain text.
- Logs carry the outbox id and status only, never the address, the body or the code. last_error is a short Arabic
  sentence from the exception's type and SMTP code, never its text (which can carry the address).
"""
import datetime
import html
import logging
import re
import smtplib
import socket
import ssl
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone

from fund.models import OutboxEmail, OutboxStatus

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
# After attempt n fails, attempt n + 1 waits RETRY_DELAYS[n - 1] (the cron runs every 15 minutes).
RETRY_DELAYS = [datetime.timedelta(minutes=m) for m in (5, 30, 120, 360)]
REFERENCE_KINDS = ("donation_thanks", "reference_renewed")
CODE = re.compile(r"WTHB-[0-9A-Z]{4}-([0-9A-Z]{4})")
DIVIDER = "────────"
SUPERSEDED = "حلّ محلها رقم مرجعي أحدث."
URL = re.compile(r"(https?://[^\s<]+)")


class NotConfigured(Exception):
    pass


def mask(text):
    return CODE.sub(lambda m: f"WTHB-••••-{m.group(1)}", text)


def problem_code():
    """Why nothing can leave now: (code, the missing settings) or (None, [])."""
    if not settings.EMAIL_SENDING_ENABLED:
        return "sending_off", []
    missing = [name for name in ("EMAIL_HOST", "DEFAULT_FROM_EMAIL") if not getattr(settings, name, "")]
    if missing:
        return "missing", missing
    if settings.EMAIL_USE_SSL and settings.EMAIL_USE_TLS:
        return "ssl_and_tls", []
    return None, []


def problem():
    """Why nothing can leave now (an Arabic sentence naming the variables), or None."""
    code, missing = problem_code()
    return {"sending_off": "الإرسال متوقف: EMAIL_SENDING_ENABLED ليس true.",
            "missing": f"إعداد البريد ناقص: {' و'.join(missing)}.",
            "ssl_and_tls": "اختر واحدًا فقط: EMAIL_USE_SSL (المنفذ 465) أو EMAIL_USE_TLS (المنفذ 587)."}.get(code)


def explain(exc):
    """(short Arabic sentence, provider's answer or "") for a failed send. The sentence names the variables to check;
    the provider's answer is its SMTP code and text (only for the admin's test email: it can carry the address)."""
    answer = ""
    if isinstance(exc, smtplib.SMTPResponseException):
        text = exc.smtp_error.decode(errors="replace") if isinstance(exc.smtp_error, bytes) else str(exc.smtp_error)
        answer = f"{exc.smtp_code} {text}".strip()
    elif isinstance(exc, smtplib.SMTPRecipientsRefused) and exc.recipients:
        code, text = next(iter(exc.recipients.values()))
        answer = f"{code} {text.decode(errors='replace') if isinstance(text, bytes) else text}".strip()
    code = getattr(exc, "smtp_code", None)
    suffix = f" ({code})" if code else ""
    if isinstance(exc, NotConfigured):
        return str(exc), ""
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return f"رفض مزوّد البريد اسم المستخدم أو كلمة المرور: راجع EMAIL_HOST_USER وEMAIL_HOST_PASSWORD{suffix}.", answer
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return f"رفض المزوّد عنوان المرسل: تأكد أن نطاق DEFAULT_FROM_EMAIL موثّق عنده{suffix}.", answer
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "رفض المزوّد عنوان المستلم.", answer
    if isinstance(exc, smtplib.SMTPDataError):
        return f"رفض المزوّد الرسالة{suffix}.", answer
    if isinstance(exc, ssl.SSLError):
        return "فشل الاتصال الآمن: 465 مع EMAIL_USE_SSL، أو 587 مع EMAIL_USE_TLS.", answer
    if isinstance(exc, (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError,
                        ConnectionError, socket.gaierror)):
        return "تعذّر الاتصال بخادم البريد: راجع EMAIL_HOST وEMAIL_PORT.", answer
    if isinstance(exc, smtplib.SMTPException):
        return f"ردّ مزوّد البريد بخطأ{suffix}.", answer
    return f"خطأ غير متوقع في الإرسال ({type(exc).__name__}).", ""


def _html(text, lang=""):
    """The plain text as simple HTML: English left to right, then Arabic right to left; links and the code stand
    out. A one-language email (lang "ar" or "en") is one block in that direction."""
    def block(part, lang):
        paras = []
        for para in part.strip().split("\n\n"):
            escaped = html.escape(para)
            escaped = URL.sub(r'<a href="\1">\1</a>', escaped)
            escaped = CODE.sub(lambda m: f'<strong style="font-size:18px;letter-spacing:1px">{m.group(0)}</strong>',
                               escaped)
            paras.append(f'<p style="margin:0 0 14px">{escaped.replace(chr(10), "<br>")}</p>')
        direction = "rtl" if lang == "ar" else "ltr"
        return (f'<div dir="{direction}" lang="{lang}" style="text-align:{"right" if lang == "ar" else "left"}">'
                f'{"".join(paras)}</div>')
    parts = text.split(DIVIDER, 1)
    body = block(parts[0], lang or "en") + (
        '<hr style="border:none;border-top:1px solid #E6E0E9;margin:20px 0">' + block(parts[1], "ar")
        if len(parts) == 2 else "")
    return ('<!doctype html><html><body style="margin:0;padding:24px;background:#FEFAF5;'
            'font-family:-apple-system,Segoe UI,Tahoma,Arial,sans-serif;font-size:15px;line-height:1.6;color:#1C1B1F">'
            f'<div style="max-width:560px;margin:0 auto">{body}</div></body></html>')


def sender(from_name=""):
    """DEFAULT_FROM_EMAIL, or the same address under another display name."""
    if not from_name:
        return settings.DEFAULT_FROM_EMAIL
    _, address = parseaddr(settings.DEFAULT_FROM_EMAIL)
    return formataddr((from_name, address)) if address else settings.DEFAULT_FROM_EMAIL


def _message(to, subject, text, from_name="", lang=""):
    reply_to = [settings.FUND_REPLY_TO] if settings.FUND_REPLY_TO else None
    message = EmailMultiAlternatives(subject, text, sender(from_name), [to], reply_to=reply_to)
    message.attach_alternative(_html(text, lang), "text/html")
    return message


def _deliver(to, subject, text, from_name="", lang=""):
    reason = problem()
    if reason:
        raise NotConfigured(reason)
    _message(to, subject, text, from_name, lang).send(fail_silently=False)


def queue(email):
    """Send on commit (nothing when sending is off: the email waits in the outbox)."""
    if settings.EMAIL_SENDING_ENABLED:
        transaction.on_commit(lambda: send(email.pk))


def _superseded(email):
    return (email.kind in REFERENCE_KINDS and email.donation_id and OutboxEmail.objects.filter(
        donation_id=email.donation_id, kind__in=REFERENCE_KINDS, pk__gt=email.pk).exists())


def send(pk):
    """One attempt for one pending email. Never raises; returns the email (None when it was not pending or another
    worker holds it)."""
    try:
        with transaction.atomic():
            email = (OutboxEmail.objects.select_for_update(skip_locked=True)
                     .filter(pk=pk, status=OutboxStatus.PENDING).first())
            if email is None:
                return None
            if _superseded(email):  # a newer code was issued: this one no longer works
                email.status, email.last_error, email.body = OutboxStatus.FAILED, SUPERSEDED, mask(email.body)
                email.save(update_fields=["status", "last_error", "body"])
                logger.info("Fund email %s: %s (superseded)", email.pk, email.status)
                return email
            email.attempts += 1
            try:
                _deliver(email.to_email, email.subject, email.body, email.from_name, email.language)
            except Exception as exc:  # noqa: BLE001: whatever the provider says, the email waits for the next try
                email.last_error = explain(exc)[0][:200]
                if email.attempts >= MAX_ATTEMPTS:
                    email.status, email.next_attempt_at = OutboxStatus.FAILED, None
                else:
                    email.next_attempt_at = timezone.now() + RETRY_DELAYS[email.attempts - 1]
            else:
                email.status, email.sent_at, email.last_error = OutboxStatus.SENT, timezone.now(), ""
                email.next_attempt_at, email.body = None, mask(email.body)
            email.save(update_fields=["status", "attempts", "next_attempt_at", "sent_at", "last_error", "body"])
        logger.info("Fund email %s: %s (attempt %s)", email.pk, email.status, email.attempts)
        return email
    except Exception as exc:  # noqa: BLE001: never break the request or the cron; no exception text (addresses)
        logger.error("Fund email %s: not attempted (%s)", pk, type(exc).__name__)
        return None


def send_due(now=None):
    """Pending emails whose time has come (the lazy run and the cron). Returns how many were sent."""
    if not settings.EMAIL_SENDING_ENABLED:
        return 0
    now = now or timezone.now()
    due = (OutboxEmail.objects.filter(status=OutboxStatus.PENDING, attempts__lt=MAX_ATTEMPTS)
           .exclude(next_attempt_at__gt=now).order_by("pk").values_list("pk", flat=True)[:50])
    sent = 0
    for pk in list(due):
        email = send(pk)
        sent += bool(email and email.status == OutboxStatus.SENT)
    return sent


def resend(email):
    """«إرسال مرة أخرى» for a failed email: five new attempts, the first one now."""
    reason = problem()
    if reason:
        raise NotConfigured(reason)
    OutboxEmail.objects.filter(pk=email.pk, status=OutboxStatus.FAILED).update(
        status=OutboxStatus.PENDING, attempts=0, next_attempt_at=None, last_error="")
    return send(email.pk) or OutboxEmail.objects.get(pk=email.pk)


TEST_SUBJECT = "Wathb Fund test email / رسالة تجريبية من صندوق وَثْب"
TEST_BODY = ("This is a test email from the Wathb Fund. If you can read it, donors will receive their emails.\n\n"
             f"— The Wathb Fund\n\n{DIVIDER}\n\n"
             "هذه رسالة تجريبية من صندوق وَثْب. إن وصلتك فرسائل المتبرعين ستصلهم.\n\n— صندوق وَثْب")


def send_test(to):
    """The admin's «رسالة تجريبية»: (ok, Arabic sentence, provider's answer). Nothing is stored or logged but the
    outcome."""
    try:
        _deliver(to, TEST_SUBJECT, TEST_BODY)
    except Exception as exc:  # noqa: BLE001
        sentence, answer = explain(exc)
        logger.info("Fund test email: failed (%s)", type(exc).__name__)
        return False, sentence, answer
    logger.info("Fund test email: sent")
    return True, (f"قبِل مزوّد البريد ({settings.EMAIL_HOST}) الرسالة. إن لم تصل خلال دقائق فانظر في "
                  "البريد غير المرغوب فيه، وتأكد أن نطاق المرسل موثّق عند المزوّد."), ""
