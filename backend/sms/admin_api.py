"""Admin API of the SMS (/api/v1/admin/sms/, IsAdminRole). The saved webhook URL and HOTSMS_DLR_KEY never leave the
server: every HotSMS answer shown here is masked first. Phones are masked."""
import datetime
import re
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.db.models import Count
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from programmes.services import audit
from sms import codes, hotsms, monitor, outbox, texts
from sms.models import DeliveryStatus, SmsAccount, SmsMessage, SmsPurpose, SmsState

DLR_PATH = "/hooks/hotsms/dlr/"
UNREACHABLE = "تعذّر الوصول إلى HotSMS. حاول بعد قليل."
URL = re.compile(r"https?://[^\s\"'<>]+")
PHONE = re.compile(r"^\+?\d{9,15}$")


def mask_url(url):
    """scheme://host/path only: never the query (it carries the key)."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}" + ("?…" if parts.query else "")


def scrub(value):
    """HotSMS's answer without our webhook key, URL queries or full phone numbers."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        if settings.HOTSMS_DLR_KEY:
            value = value.replace(settings.HOTSMS_DLR_KEY, "••••").replace(quote(settings.HOTSMS_DLR_KEY, safe=""),
                                                                          "••••")
        value = URL.sub(lambda m: mask_url(m.group(0)), value)
        if PHONE.match(value):
            value = outbox.mask_phone(value)
    return value


def webhook_url():
    """The delivery-report URL HotSMS calls: each variable as a named query parameter, our key first."""
    base = settings.PUBLIC_BASE_URL.rstrip("/")
    return (f"{base}{DLR_PATH}?key={quote(settings.HOTSMS_DLR_KEY, safe='')}"
            "&rid={request_id}&mid={message_id}&to={mobile}&st={status_code}&s={status}&t={dlr_time}")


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


class SmsAdminView(APIView):
    permission_classes = [IsAdminRole]


class SummaryView(SmsAdminView):
    """GET summary/ — sending on or off (and why), the HotSMS account read now, counts of the last 7 days."""

    def get(self, request):
        account = monitor.refresh() if hotsms.configured() else SmsAccount.get()
        since = timezone.now() - datetime.timedelta(days=7)
        recent = SmsMessage.objects.filter(created_at__gte=since)
        by_state = dict(recent.values_list("state").annotate(n=Count("pk")))
        by_delivery = dict(recent.exclude(delivery_status="").values_list("delivery_status").annotate(n=Count("pk")))
        return Response({
            "enabled": outbox.problem() is None, "problem": outbox.problem() or "",
            "configured": hotsms.configured(), "sender": settings.HOTSMS_SENDER,
            "wage_reminders": settings.SMS_WAGE_REMINDERS_ENABLED,
            "low_credit_threshold": settings.SMS_LOW_CREDIT_THRESHOLD,
            "can_connect_webhook": not _connect_problem(),
            "phone_codes": codes.global_usage(),
            "account": account_json(account),
            "last_7_days": {
                "states": [{"state": s, "display": s.label, "count": by_state.get(s.value, 0)} for s in SmsState],
                "deliveries": [{"status": s, "display": s.label, "count": by_delivery.get(s.value, 0)}
                               for s in DeliveryStatus]},
        })


class MessagesView(SmsAdminView):
    """GET messages/ — the last 50 SMS."""

    def get(self, request):
        return Response([message_json(m) for m in SmsMessage.objects.all()[:50]])


class TestView(SmsAdminView):
    """POST test/ — «رسالة تجريبية لرقمي»: a fixed short text to the signed-in admin's own registered phone, sent
    now. One a minute."""

    def post(self, request):
        reason = outbox.problem()
        if reason:
            return Response({"detail": reason}, status=400)
        minute = timezone.now().strftime("%Y%m%d%H%M")
        message = outbox.queue(request.user.phone, SmsPurpose.TEST, texts.TEST, f"test:{request.user.pk}:{minute}",
                               user=request.user)
        if message.state != SmsState.QUEUED or message.attempts:
            return Response({"detail": "أرسلت رسالة تجريبية قبل أقل من دقيقة."}, status=429)
        message = outbox.send_now(message)
        audit(request.user, "sms_test_sent", "SmsMessage", message.pk, state=message.state)
        sentences = {
            SmsState.SENT: "قبلت HotSMS الرسالة. تصلك خلال دقيقة، ويظهر تقرير التسليم هنا إن كان الويب هوك مربوطًا.",
            SmsState.FILTERED: "حجبت HotSMS الرسالة.",
            SmsState.QUEUED: "تعذّر الوصول إلى HotSMS؛ ستُعاد المحاولة تلقائيًا.",
        }
        return Response({"ok": message.state == SmsState.SENT,
                         "message": sentences.get(message.state, message.last_error or message.get_state_display()),
                         "sms": message_json(message)})


class PreviewView(SmsAdminView):
    """POST preview/ {"text"} — HotSMS's send/summary for the text to the admin's own phone: segments, cost,
    can_send. Nothing is sent or charged."""

    def post(self, request):
        text = str(request.data.get("text") or "").strip()
        if not text:
            return Response({"detail": "اكتب نص الرسالة."}, status=400)
        if len(text) > 1000:
            return Response({"detail": "النص أطول من ١٠٠٠ حرف."}, status=400)
        try:
            answer = hotsms.summary(outbox.provider_mobile(request.user.phone), text)
        except hotsms.NotConfigured:
            return Response({"detail": "HOTSMS_API_TOKEN غير مضبوط."}, status=400)
        except (hotsms.NotReached, hotsms.Unsure):
            return Response({"detail": UNREACHABLE}, status=502)
        if not answer.ok:
            return Response({"detail": hotsms.explain(answer)}, status=400)
        data = scrub(answer.data)
        return Response({"characters": len(text), "segments": data.get("segments"), "cost": data.get("cost"),
                         "can_send": data.get("can_send"), "routing": data.get("routing"), "raw": data})


def _connect_problem():
    if not settings.HOTSMS_API_TOKEN:
        return "HOTSMS_API_TOKEN غير مضبوط."
    if len(settings.HOTSMS_DLR_KEY) < 32:
        return "HOTSMS_DLR_KEY غير مضبوط (٣٢ حرفًا على الأقل)."
    base = urlsplit(settings.PUBLIC_BASE_URL)
    if base.scheme != "https" or not base.netloc:
        return "PUBLIC_BASE_URL يجب أن يبدأ بـ https://."
    return None


class WebhookConnectView(SmsAdminView):
    """POST webhook/connect/ — «ربط الويب هوك»: the server builds the URL (PUBLIC_BASE_URL, HOTSMS_DLR_KEY), saves it
    at HotSMS (which activates delivery) and asks for a test report. The key never passes through the app."""

    def post(self, request):
        reason = _connect_problem()
        if reason:
            return Response({"detail": reason}, status=400)
        try:
            saved = hotsms.save_webhook(webhook_url())
            if not saved.ok:
                return Response({"detail": hotsms.explain(saved)}, status=400)
            tested = hotsms.test_webhook()
        except (hotsms.NotReached, hotsms.Unsure):
            return Response({"detail": UNREACHABLE}, status=502)
        audit(request.user, "sms_webhook_connected", "SmsAccount", 1, test_ok=tested.ok)
        account = monitor.refresh()
        message = ("رُبط الويب هوك، وطلبنا من HotSMS تقريرًا تجريبيًا." if tested.ok
                   else f"رُبط الويب هوك، وتعذّر التقرير التجريبي: {hotsms.explain(tested)}")
        return Response({"ok": True, "test_ok": tested.ok, "message": message, "account": account_json(account)})


class DeliveriesView(SmsAdminView):
    """GET webhook/deliveries/ — HotSMS's last 20 webhook deliveries, URL and key masked."""

    def get(self, request):
        try:
            answer = hotsms.deliveries(20)
        except hotsms.NotConfigured:
            return Response({"detail": "HOTSMS_API_TOKEN غير مضبوط."}, status=400)
        except (hotsms.NotReached, hotsms.Unsure):
            return Response({"detail": UNREACHABLE}, status=502)
        if not answer.ok:
            return Response({"detail": hotsms.explain(answer)}, status=400)
        return Response(scrub(answer.data))


MAY_ARRIVE_TWICE = ("لا نعرف إن وصلت هذه الرسالة: ربما وصلت، فإن أعدت إرسالها قد تصل مرتين. "
                    "أرسل مع confirm_unknown لتأكيد الإعادة.")


class ResendView(SmsAdminView):
    """POST messages/<id>/resend/ {"confirm_unknown"} — «إعادة الإرسال» for a FAILED or UNKNOWN message: a new
    message with the same text, linked to the old one, sent now (never the old request_id). UNKNOWN needs
    confirm_unknown: it may arrive twice."""

    def post(self, request, pk):
        message = SmsMessage.objects.filter(pk=pk).first()
        if message is None:
            return Response({"detail": "غير موجود."}, status=404)
        if not outbox.can_resend(message):
            return Response({"detail": "تُعاد فقط رسالة تعذّر إرسالها أو غير مؤكدة، ولا يُعاد رمز تحقق."}, status=400)
        reason = outbox.problem()
        if reason:
            return Response({"detail": reason}, status=400)
        if message.state == SmsState.UNKNOWN and request.data.get("confirm_unknown") is not True:
            return Response({"error": "may_arrive_twice", "detail": MAY_ARRIVE_TWICE}, status=409)
        new = outbox.resend(message)
        audit(request.user, "sms_resent", "SmsMessage", new.pk, resend_of=message.pk, old_state=message.state,
              state=new.state)
        return Response(message_json(new), status=201)
