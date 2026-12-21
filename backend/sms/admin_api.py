"""Admin API of the SMS (/api/v1/admin/sms/, IsAdminRole). The saved webhook URL and HOTSMS_DLR_KEY never leave the
server: every HotSMS answer shown here is masked first. Phones are masked."""
import re
from urllib.parse import quote, urlsplit

from django.conf import settings
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from sms import admin_actions as actions
from sms import hotsms, outbox
from sms.admin_actions import UNREACHABLE, account_json, message_json
from sms.models import SmsMessage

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


class SmsAdminView(APIView):
    permission_classes = [IsAdminRole]


class SummaryView(SmsAdminView):
    """GET summary/ — sending on or off (and why), the HotSMS account read now, counts of the last 7 days."""

    def get(self, request):
        return Response(actions.summary())


class MessagesView(SmsAdminView):
    """GET messages/ — the last 50 SMS, optionally narrowed (?purpose=, ?state=, ?delivery= a status or NONE,
    ?from=, ?to= as YYYY-MM-DD, Gaza days): the same filters as the admin web panel (sms.admin_actions)."""

    def get(self, request):
        rows = actions.messages(actions.clean_filters(request.query_params))
        return Response([message_json(m) for m in rows[:50]])


class TestView(SmsAdminView):
    """POST test/ — «رسالة تجريبية لرقمي»: a fixed short text to the signed-in admin's own registered phone, sent
    now. One a minute."""

    def post(self, request):
        try:
            ok, sentence, message = actions.send_test(request.user)
        except actions.ActionError as exc:
            return Response({"detail": exc.detail}, status=exc.status)
        return Response({"ok": ok, "message": sentence, "sms": message_json(message)})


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


class WebhookConnectView(SmsAdminView):
    """POST webhook/connect/ — «ربط الويب هوك»: the server builds the URL (PUBLIC_BASE_URL, HOTSMS_DLR_KEY), saves it
    at HotSMS (which activates delivery) and asks for a test report. The key never passes through the app."""

    def post(self, request):
        try:
            test_ok, sentence, account = actions.connect_webhook(request.user)
        except actions.ActionError as exc:
            return Response({"detail": exc.detail}, status=exc.status)
        return Response({"ok": True, "test_ok": test_ok, "message": sentence, "account": account_json(account)})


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


class ResendView(SmsAdminView):
    """POST messages/<id>/resend/ {"confirm_unknown"} — «إعادة الإرسال» for a FAILED or UNKNOWN message: a new
    message with the same text, linked to the old one, sent now (never the old request_id). UNKNOWN needs
    confirm_unknown: it may arrive twice."""

    def post(self, request, pk):
        message = SmsMessage.objects.filter(pk=pk).first()
        if message is None:
            return Response({"detail": "غير موجود."}, status=404)
        try:
            new = actions.resend(request.user, message, request.data.get("confirm_unknown"))
        except actions.ActionError as exc:
            if exc.code == "may_arrive_twice":
                return Response({"error": "may_arrive_twice", "detail": exc.detail}, status=exc.status)
            return Response({"detail": exc.detail}, status=exc.status)
        return Response(message_json(new), status=201)
