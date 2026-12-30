"""«البرامج» in the admin web panel: the programmes, one programme's page (its businesses, its weeks, cancelling it
before its start) and the daily support payments (paying, «تم الحل», marking a worker absent, the ready list as a
file). Windows onto the admin API through the same functions (programmes.services, fund.daily, fund.admin_actions),
so every action writes the same audit event; shown as the apps show it, with the same rules and the same words.

- Cancelling, paying a day and marking a worker absent ask first, with the name and the amount, through the one-time
  token (adminweb.confirm).
- «تسوية الآن» is not here: the server allows it on the demo service only (fund.admin_api.SettleNowView), and the
  panel does not run there. A fund week settles by itself seven days after it ends (fund.weekly.settle_due); its page
  says when.
- Workers' phones appear only where the app shows them: «اتصل بالعامل», once that call is due.
"""
import datetime
import uuid

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from adminweb.confirm import ask, confirmed, done
from adminweb.i18n import choice, provider
from adminweb.views import panel_page
from fund import admin_actions, daily
from fund.admin_api import business_day_json, week_json
from fund.models import ProgrammeWeek, WeekStatus
from jobs import categories
from programmes import ledger as L
from programmes import payout, services
from programmes.models import BusinessConfirmation, Eligibility, FundingPath, Institution, Payer, Programme, Stage
from programmes.summary import summary
from yawmiyati.app_rules import texts as app_texts
from yawmiyati.request_ip import client_ip

TABS = [("programmes", "adminweb:programmes"), ("daily", "adminweb:daily"),
        ("reconciliation", "adminweb:reconciliation")]
DAILY_DAYS = 21


def _tabs(ctx, current):
    ctx["tabs"] = [{"name": n, "label": ctx["t"]["programme_tabs"][n], "url": reverse(u), "current": n == current}
                   for n, u in TABS]
    return ctx


def payer_label(t, p):
    """«من يدفع», only where it decides something: never for a FUND programme (the fund pays it; its payer is always
    INSTITUTION and is never read), as both phone apps hide it. In the panel's language."""
    if p.funding_path == FundingPath.FUND:
        return ""
    return choice(t, Payer, p.payer)


def stage_label(t, p):
    return t["stages"].get(p.status, Stage(p.status).label)


def cancel_text(t, p):
    """The apps' words: the server's app texts in Arabic (yawmiyati.app_rules), «وَثْب يدفع عنكم» its own."""
    key = "wathb_cancel_admin" if payout.wathb_pays(p) else "programme_cancel_admin"
    return app_texts()[key] if t["dir"] == "rtl" else t["cancel_text_en"][key]


# ── programmes ──────────────────────────────────────────────────────────────────

@panel_page("programmes", section="programmes")
def programmes(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    institution = request.GET.get("institution", "")
    rows = Programme.objects.select_related("institution").order_by("-start_date", "name")
    if institution.isdigit():
        rows = rows.filter(institution_id=institution)
    names = categories.labels(ctx["lang"])
    ctx.update(institution=institution, institutions=list(Institution.objects.order_by("name").values_list("pk", "name")),
               rows=[{"url": reverse("adminweb:programme", args=[p.pk]), "name": p.name,
                      "institution": p.institution.name, "path": choice(t, FundingPath, p.funding_path),
                      "payer": payer_label(t, p), "category": names.get(p.category, p.category) or "—",
                      "dates": fmt.period(p.start_date, p.end_date), "stage": p.status, "stage_label": stage_label(t, p),
                      "support": fmt.money(p.support_per_day)} for p in rows])
    return render(request, "adminweb/programmes.html", _tabs(ctx, "programmes"))


def _fund_state(t, fmt, programme, weeks):
    """As the app (fund.admin_api.FundProgrammeView): تجميع, مفعّل للأسبوع …, or تسوية."""
    today = timezone.localdate()
    current = next((w for w in weeks if w.status == WeekStatus.ACTIVE), None)
    if current and today <= current.week_start + datetime.timedelta(days=6):
        return t["fund_state_active"].format(week=fmt.date(current.week_start))
    return t["fund_state_settling"] if current else t["fund_state_collecting"]


def _placement_fields(t, fmt, p):
    """The kind and, for a placement programme, its settings, read-only (docs/PLACEMENTS.md, section 5). Nothing
    while PLACEMENTS_ENABLED is off and the programme is an ordinary one."""
    from django.conf import settings
    from programmes.models import PayPeriod, ProgrammeKind
    if not (settings.PLACEMENTS_ENABLED or p.is_placement):
        return []
    labels = t["programme_labels"]
    rows = [(labels["kind"], choice(t, ProgrammeKind, p.kind))]
    if p.is_placement:
        rows += [(labels["pay_period"], choice(t, PayPeriod, p.pay_period)),
                 (labels["pay_grace_days"], fmt.n(p.pay_grace_days)),
                 (labels["absence_threshold_days"], fmt.n(p.absence_threshold_days)),
                 (labels["daily_hours_cap"], fmt.n(p.daily_hours_cap) if p.daily_hours_cap else t["no_cap"]),
                 (labels["weekly_hours_cap"], fmt.n(p.weekly_hours_cap) if p.weekly_hours_cap else t["no_cap"]),
                 (labels["retention_months"], fmt.n(p.retention_months))]
    return rows


@panel_page("programme", section="programmes")
def programme(request, admin, ctx, pk):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    p = Programme.objects.select_related("institution").filter(pk=pk).first()
    if p is None:
        raise Http404
    here = reverse("adminweb:programme", args=[pk])
    ctx.update(error=None, ask=None)
    if request.method == "POST" and request.POST.get("action") == "cancel":
        note = request.POST.get("note", "").strip()[:500]
        what = f"programme:{pk}:cancel:{note}"
        if not services.can_cancel(p):
            return done(request, here, services.CANCEL_ERRORS["already_cancelled" if p.cancelled_on else "started"]
                        if lang == "ar" else t["cancel_refused"], "warn")
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "cancel", "token": ask(request, what), "button": t["do_cancel_programme"],
                          "fields": {"note": note},
                          "question": t["ask_cancel_programme"].format(name=p.name, text=cancel_text(t, p))}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                services.cancel_programme(p, admin, note=note, ip=client_ip(request))
            except services.CancelError as exc:
                ctx["error"] = services.CANCEL_ERRORS[str(exc)] if lang == "ar" else t["cancel_refused"]
            else:
                return done(request, here, t["programme_cancelled"].format(name=p.name))
        p = Programme.objects.select_related("institution").get(pk=pk)

    names = categories.labels(lang)
    s = summary(p)
    labels = t["programme_fields"]
    fields = [(labels["institution"], p.institution.name), (labels["path"], choice(t, FundingPath, p.funding_path)),
              (labels["payer"], payer_label(t, p)), (labels["category"], names.get(p.category, p.category)),
              (labels["dates"], fmt.period(p.start_date, p.end_date)), (labels["stage"], stage_label(t, p)),
              (labels["wage"], fmt.money(p.reference_daily_wage)), (labels["support"], fmt.money(p.support_per_day)),
              (labels["days"], fmt.n(p.operating_days_per_week)), (labels["budget"], fmt.money(p.support_budget)),
              (labels["eligibility"], choice(t, Eligibility, p.eligibility)), (labels["share"], p.share_payment_method),
              (labels["cancelled"], fmt.date(p.cancelled_on) if p.cancelled_on else "")] + _placement_fields(t, fmt, p)
    ctx.update(
        programme={"pk": p.pk, "name": p.name, "can_cancel": services.can_cancel(p), "cancel_title": t["cancel_programme"]},
        fields=[(k, v) for k, v in fields if v],
        numbers=[(t["summary_labels"]["verified"], fmt.n(s["days"]["verified"])),
                 (t["summary_labels"]["pending"], fmt.n(s["days"]["pending"])),
                 (t["summary_labels"]["wages_paid"], fmt.money(s["wages_paid"]["amount"])),
                 (t["summary_labels"]["support_due"], fmt.money(s["support_due"]["amount"])),
                 (t["summary_labels"]["support_paid"], fmt.money(s["support_paid"]["amount"])),
                 (t["summary_labels"]["budget_used"], t["percent"].format(n=fmt.n(s['budget']['percent'])))],
        weeks=[{"number": fmt.n(w["number"]), "dates": fmt.period(datetime.date.fromisoformat(w["start"]),
                                                                   datetime.date.fromisoformat(w["end"])),
                "verified": fmt.n(w["verified_days"])} for w in s["weeks"]],
        businesses=[{"name": m.business.legal_name, "joined": fmt.date(m.joined_on),
                     "left": fmt.date(m.left_on) if m.left_on else "", "capacity": fmt.n(m.business.capacity or 0)}
                    for m in p.memberships.select_related("business").order_by("business__legal_name")])
    if p.funding_path == FundingPath.FUND:
        weeks = list(ProgrammeWeek.objects.filter(programme=p))
        ledger = L.Ledger(p)
        ctx["fund"] = {"state": _fund_state(t, fmt, p, weeks), "weeks": [
            {"dates": fmt.period(w.week_start, w.week_start + datetime.timedelta(days=6)),
             "status": choice(t, WeekStatus, w.status), "reserved": fmt.money(j["reserved"]["amount"]),
             "held": fmt.money(j["held"]["amount"]), "due": fmt.money(j["due"]["amount"]),
             "paid": fmt.money(j["paid"]["amount"]), "released": fmt.money(j["released"]["amount"]),
             "settles": fmt.date(datetime.date.fromisoformat(j["settles_on"]))}
            for w, j in ((w, week_json(w, ledger)) for w in weeks)]}
    return render(request, "adminweb/programme.html", _tabs(ctx, "programmes"), status=400 if ctx["error"] else 200)


# ── daily support payments ──────────────────────────────────────────────────────

def _range(request):
    today = timezone.localdate()
    try:
        start = datetime.date.fromisoformat(request.GET["from"]) if request.GET.get("from") \
            else today - datetime.timedelta(days=DAILY_DAYS)
        end = datetime.date.fromisoformat(request.GET["to"]) if request.GET.get("to") else today
    except ValueError:
        return None, None
    return start, end


PAY_ERRORS = ("reference_required", "no_day", "already_paid", "not_ready", "over_reserve")


@panel_page("daily", section="programmes")
def daily_payments(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    here = request.get_full_path()
    ctx.update(error=None, ask=None)
    action = request.POST.get("action") if request.method == "POST" else None

    if action == "pay":
        programme = admin_actions.daily_programmes().filter(pk=request.POST.get("programme") or 0).first()
        from accounts.models import BusinessProfile
        business = BusinessProfile.objects.filter(pk=request.POST.get("business") or 0).first()
        try:
            date = datetime.date.fromisoformat(request.POST.get("date", ""))
        except ValueError:
            date = None
        day = daily.business_day(programme, business, date) if programme and business and date else None
        if day is None:
            raise Http404
        reference = request.POST.get("reference", "").strip()[:100]
        what = f"daily:{programme.pk}:{business.pk}:{date}:pay:{reference}:{day.amount}"
        if not reference:
            ctx["error"] = t["pay_errors"]["reference_required"]
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "pay", "token": ask(request, what), "button": t["do_pay"],
                          "fields": {"programme": programme.pk, "business": business.pk, "date": date.isoformat(),
                                     "reference": reference},
                          "question": t["ask_pay"].format(amount=fmt.money(day.amount), business=business.legal_name,
                                                          date=fmt.date(date), programme=programme.name,
                                                          reference=reference)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                daily.record_payment(programme, business, date, reference, admin)
            except daily.DailyError as exc:
                ctx["error"] = t["pay_errors"].get(str(exc), str(exc))
            else:
                return done(request, here, t["paid_done"].format(amount=fmt.money(day.amount),
                                                                 business=business.legal_name))

    if action == "absent":
        from assignments.models import Assignment
        try:
            assignment_id = uuid.UUID(request.POST.get("assignment", ""))
        except ValueError:
            raise Http404
        task = Assignment.objects.select_related("job__programme", "job__business", "worker").filter(
            pk=assignment_id).first()
        if task is None:
            raise Http404
        day = daily.business_day(task.job.programme, task.job.business, task.job.work_date) \
            if getattr(task.job, "programme", None) else None
        worker = next((w for w in day.workers if str(w.assignment_id) == str(task.pk)), None) if day else None
        if worker is None or day.payment is not None or worker.status not in (daily.AWAITING_WORKER, daily.NOT_DECLARED):
            return done(request, here, t["status_changed"], "warn")
        name = worker.name or t["a_worker"]
        what = f"daily:absent:{task.pk}"
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "absent", "token": ask(request, what), "button": t["do_absent"],
                          "fields": {"assignment": str(task.pk)},
                          "question": t["ask_absent"].format(name=name, business=task.job.business.legal_name,
                                                             date=fmt.date(task.job.work_date))}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                daily.mark_absent(task, admin)
            except daily.DailyError as exc:
                ctx["error"] = t["absent_errors"].get(str(exc), str(exc))
            else:
                return done(request, here, t["absent_done"].format(name=name))

    if action == "resolve":
        try:
            payment = request.POST.get("payment", "")
            admin_actions.resolve_daily_issue(int(payment) if payment.isdigit() else 0, request.POST.get("notes"),
                                              admin, ip=client_ip(request))
        except admin_actions.ResolveError as exc:
            ctx["error"] = t["resolve_errors"][str(exc)]
        else:
            return done(request, here, t["resolved_done"])

    start, end = _range(request)
    if start is None:
        ctx["error"] = t["bad_date"]
        start, end = _range_default()
    wanted = request.GET.get("programme", "")
    programmes_qs = admin_actions.daily_programmes(wanted if wanted.isdigit() else None)
    days = daily.business_days(programmes_qs, start, end)
    reminders = daily.worker_sms(days)
    groups = {}
    for d in days:
        j = business_day_json(d, reminders)
        if j["payment"]:  # the business's answer, in the panel's language
            j["payment"] = {**j["payment"], "business_status_display": choice(t, BusinessConfirmation,
                                                                              j["payment"]["business_status"])}
        groups.setdefault(d.date, []).append({
            **j, "programme_id": d.programme.pk, "business_id": d.business.pk,
            "amount_text": fmt.money(d.amount), "rate_text": fmt.money(d.rate),
            "state_text": t["day_state"].get(d.state, j["state_display"]) if lang == "en" else j["state_display"],
            "can_pay": d.state == daily.READY and j["wallet"] is not None and j["blocked_reason"] is None,
            "wallet_text": f"{provider(t, j['wallet']['provider'])} {j['wallet']['number']}" if j["wallet"] else "",
            "confirmed_text": f"{fmt.n(d.confirmed)} / {fmt.n(len(d.workers))}", "counted_text": fmt.n(d.counted),
            "workers": [{**w, "status_text": t["worker_status"].get(w["status"], w["status_display"])
                         if lang == "en" else w["status_display"], "can_absent": d.payment is None and w["status"] in (daily.AWAITING_WORKER,
                                                                                  daily.NOT_DECLARED)}
                        for w in j["workers"]]})
    from urllib.parse import urlencode
    keep = {k: v for k, v in {"from": start.isoformat(), "to": end.isoformat(), "programme": wanted}.items() if v}
    ctx.update(start=start.isoformat(), end=end.isoformat(), programme=wanted,
               programmes=list(admin_actions.daily_programmes().order_by("name").values_list("pk", "name")),
               file_url=reverse("adminweb:daily-ready-file") + "?" + urlencode(keep),
               groups=[{"date": fmt.date(day), "days": rows} for day, rows in sorted(groups.items(), reverse=True)])
    return render(request, "adminweb/daily.html", _tabs(ctx, "daily"), status=400 if ctx["error"] else 200)


def _range_default():
    today = timezone.localdate()
    return today - datetime.timedelta(days=DAILY_DAYS), today


@panel_page("daily_file", section="programmes")
def daily_ready_file(request, admin, ctx):
    """The ready list as the app's file (fund.admin_actions.daily_ready_file, audited the same)."""
    start, end = _range(request)
    if start is None:
        start, end = _range_default()
    wanted = request.GET.get("programme", "")
    name, body = admin_actions.daily_ready_file(admin_actions.daily_programmes(wanted if wanted.isdigit() else None),
                                                start, end, admin)
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response
