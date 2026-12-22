"""«سجل تسليم الرسائل النصية»: what the admin API's SMS screens show (sms.admin_actions, the same functions): the
account summary and the webhook state with «ربط الويب هوك», the messages filtered by purpose, state, delivery status
and date with phones masked, each with its attempts, last error, HotSMS's HTTP status and code and cost; «إعادة
الإرسال» and the test message to the admin's own phone. The webhook URL, HOTSMS_DLR_KEY and HOTSMS_API_TOKEN are
never on the page or in an audit event (the actions never return them).
"""
import datetime

from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from adminweb.confirm import ask as _ask, confirmed as _confirmed, done as _done
from adminweb.views import panel_page
from sms import admin_actions as actions
from sms.models import DeliveryStatus, SmsMessage, SmsPurpose, SmsState
from yawmiyati.request_ip import client_ip

PER_PAGE = 25


def _when(value, fmt):
    if not value:
        return ""
    local = timezone.localtime(value)
    return f"{fmt.date(local.date())} {fmt.n(local.strftime('%H:%M'))}"


def _say(t, exc):
    """An action's refusal in the panel's language: its code, the finer reason (which setting), or HotSMS's answer
    explained in that language."""
    if exc.code == "disabled" and exc.reason:
        return t["sms_problems"][exc.reason]
    if exc.code == "cannot_connect" and exc.reason:
        return t["sms_connect_problems"][exc.reason]
    if exc.answer is not None:
        return actions.hotsms.explain(exc.answer, "en" if t["dir"] == "ltr" else "ar")
    return t["sms_errors"].get(exc.code) or exc.detail


@panel_page("sms")
def page(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    here = reverse("adminweb:sms")
    action = request.POST.get("action") if request.method == "POST" else None
    ctx.update(error=None, ask=None)

    if action == "test":
        try:
            ok, _, message = actions.send_test(admin, ip=client_ip(request))
        except actions.ActionError as exc:
            ctx["error"] = _say(t, exc)
        else:
            return _done(request, here, t["sms_test_states"].get(message.state, t["sms_test_other"]),
                         "ok" if ok else "warn")

    if action == "connect":
        what = "sms:webhook:connect"
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "connect", "token": _ask(request, what), "button": t["sms_connect"],
                          "question": t["sms_ask_connect"]}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        else:
            try:
                test_ok, _, _ = actions.connect_webhook(admin, ip=client_ip(request))
            except actions.ActionError as exc:
                ctx["error"] = _say(t, exc)
            else:
                return _done(request, here, t["sms_connected"] if test_ok else t["sms_connected_no_test"],
                             "ok" if test_ok else "warn")

    if action == "resend":
        message = SmsMessage.objects.filter(pk=request.POST.get("message") or 0).first() \
            if str(request.POST.get("message", "")).isdigit() else None
        if message is None:
            raise Http404
        what = f"sms:{message.pk}:resend"
        unknown = message.state == SmsState.UNKNOWN
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "resend", "token": _ask(request, what), "button": t["sms_resend"],
                          "fields": {"message": message.pk},
                          "question": t["sms_ask_resend_unknown" if unknown else "sms_ask_resend"].format(
                              phone=actions.outbox.mask_phone(message.phone))}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        else:
            try:  # the question above is the confirmation an UNKNOWN message needs
                actions.resend(admin, message, confirm_unknown=True if unknown else None, ip=client_ip(request))
            except actions.ActionError as exc:
                ctx["error"] = _say(t, exc)
            else:
                return _done(request, here, t["sms_resent"])

    summary = actions.summary()
    filters = actions.clean_filters(request.GET)
    paginator = Paginator(actions.messages(filters), PER_PAGE)
    page_obj = paginator.get_page(request.GET.get("page"))
    keep = {k: (v.isoformat() if isinstance(v, datetime.date) else v) for k, v in filters.items()}
    from urllib.parse import urlencode

    def link(n):
        return "?" + urlencode({**keep, "page": n})
    account = summary["account"]
    labels = {"purpose": t["sms_purposes"], "state": t["sms_states"], "delivery": t["sms_deliveries"]}
    ctx.update(
        summary={"enabled": summary["enabled"], "sender": summary["sender"],
                 "problem": t["sms_problems"][problem] if (problem := actions.outbox.problem_code()) else "",
                 "configured": summary["configured"], "credits": account["credits"] or "—",
                 "credits_low": account["credits_low"],
                 "webhook": t["sms_webhook_states"].get(account["webhook_state"], account["webhook_state"])
                 or t["sms_webhook_states"][""],
                 "webhook_stopped": account["webhook_state"] in ("paused", "disabled", ""),
                 "checked": _when(datetime.datetime.fromisoformat(account["checked_at"]), fmt)
                 if account["checked_at"] else "—",
                 "check_error": account["error"], "can_connect": summary["can_connect_webhook"],
                 "codes": t["sms_codes_line"].format(hour=fmt.n(summary["phone_codes"]["last_hour"]),
                                                     hour_cap=fmt.n(summary["phone_codes"]["hourly_cap"]),
                                                     day=fmt.n(summary["phone_codes"]["last_24h"]),
                                                     day_cap=fmt.n(summary["phone_codes"]["daily_cap"])),
                 "states": [(labels["state"][s["state"]], fmt.n(s["count"])) for s in summary["last_7_days"]["states"]
                            if s["count"]],
                 "deliveries": [(labels["delivery"][d["status"]], fmt.n(d["count"]))
                                for d in summary["last_7_days"]["deliveries"] if d["count"]]},
        filters={k: keep.get(k, "") for k in ("purpose", "state", "delivery", "from", "to")},
        purposes=[(v, labels["purpose"][v]) for v in SmsPurpose.values],
        states=[(v, labels["state"][v]) for v in SmsState.values],
        deliveries=[(v, labels["delivery"][v]) for v in DeliveryStatus.values] + [(actions.NO_REPORT,
                                                                                    t["sms_no_report"])],
        page_line=t["people_page"].format(page=fmt.n(page_obj.number), pages=fmt.n(paginator.num_pages),
                                          count=fmt.n(paginator.count)),
        prev_url=link(page_obj.previous_page_number()) if page_obj.has_previous() else None,
        next_url=link(page_obj.next_page_number()) if page_obj.has_next() else None,
        rows=[_row(actions.message_json(m), t, fmt, labels) for m in page_obj.object_list])
    return render(request, "adminweb/sms.html", ctx, status=400 if ctx["error"] else 200)


def _row(m, t, fmt, labels):
    """One message as the API gives it (message_json), in the panel's words."""
    def when(iso):
        return _when(datetime.datetime.fromisoformat(iso), fmt) if iso else ""
    provider = " · ".join(x for x in (f"HTTP {m['provider_http_status']}" if m["provider_http_status"] else "",
                                       f"{t['sms_code']} {m['provider_code']}" if m["provider_code"] else "") if x)
    return {"id": m["id"], "phone": m["phone"], "purpose": labels["purpose"].get(m["purpose"], m["purpose"]),
            "state": m["state"], "state_label": labels["state"].get(m["state"], m["state"]),
            "delivery": labels["delivery"].get(m["delivery_status"], "") if m["delivery_status"] else "",
            "attempts": fmt.n(m["attempts"]), "error": m["last_error"], "provider": provider,
            "cost": m["total_cost"], "created": when(m["created_at"]), "sent": when(m["sent_at"]),
            "reported": when(m["delivery_reported_at"]), "can_resend": m["can_resend"], "resend_of": m["resend_of"]}
