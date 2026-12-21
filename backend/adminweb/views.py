"""The admin web panel (/ops/): server-rendered pages onto features the server already has, Arabic RTL by default and
English available, in the look of the institution portal (programmes/views.py).

Sign-in is in adminweb/auth.py. Every request to a panel page, a view or a download, is written to the audit log
(admin_web_view) with its page and filters, besides the events the feature itself writes.
"""
import datetime
import hashlib
import json
import time
from functools import wraps

from django.conf import settings
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import BusinessProfile, VerificationStatus
from adminweb import auth
from adminweb.i18n import text
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from fund import chuffed, services as fund_services
from fund.models import Campaign, CampaignStatus, Donation
from programmes.views import Fmt
from sms import codes
from sms.models import CodePurpose
from yawmiyati import csv_safe
from yawmiyati.request_ip import client_ip

PAGES = [
    ("overview", "adminweb:overview"),
    ("people", "adminweb:workers"),
    ("fund", "adminweb:fund-campaigns"),
    ("programmes", "adminweb:programmes"),
    ("institutions", "adminweb:institutions"),
    ("pilot", "adminweb:pilot-summary"),
    ("audit", "adminweb:audit-log"),
]
IMPORT_MAX_BYTES = 5 * 1024 * 1024
IMPORT_HELD = "adminweb_import"
IMPORT_HELD_SECONDS = 30 * 60
AUDIT_PER_PAGE = 50
AUDIT_FILTERS = ("action", "model", "object", "actor", "from", "to", "hide_views")
VIEW = "admin_web_view"
FLASH = "adminweb_flash"  # one message for the next page, after an action (post, redirect, get)


def _lang(request):
    wanted = request.GET.get("lang")
    if wanted in ("ar", "en"):
        request.session["adminweb_lang"] = wanted
    return request.session.get("adminweb_lang", "ar")


def _base(request):
    lang = _lang(request)
    t = text(lang)
    return {"t": t, "lang": lang, "dir": t["dir"], "fmt": Fmt(lang)}


def panel_page(page, section=None):
    """Signed-in admins only (adminweb.auth); every request is audited with the page and its filters. section: the
    nav entry the page belongs to (the page itself by default)."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            admin = auth.current_admin(request)
            if admin is None:
                return redirect("adminweb:login")
            ctx = _base(request)
            filters = {k: v[:100] for k, v in request.GET.items() if v and k != "lang"}
            auth.audit(request, VIEW, actor=admin, object_id=page, page=page, method=request.method, filters=filters)
            ctx.update(admin=admin, page=page, flash=request.session.pop(FLASH, None),
                       nav=[{"name": name, "label": ctx["t"]["nav"][name], "url": reverse(url),
                             "current": name == (section or page)} for name, url in PAGES])
            return view(request, admin, ctx, *args, **kwargs)
        return wrapper
    return decorator


# ── sign-in ─────────────────────────────────────────────────────────────────────

def _refused(request, ctx, state, phone):
    auth.audit(request, "admin_web_login_blocked", phone=phone, state=state)
    ctx["error"] = ctx["t"]["login_locked" if state == "locked" else "login_busy"]
    return render(request, "adminweb/login.html", ctx, status=429)


def login_view(request):
    ctx = _base(request)
    ctx["error"] = None
    if auth.current_admin(request) is not None:
        return redirect("adminweb:overview")
    if request.method != "POST":
        return render(request, "adminweb/login.html", ctx)
    t, ip = ctx["t"], client_ip(request)
    phone = auth.phone_key(request.POST.get("phone"))
    state = auth.blocked(phone, ip)
    if state:
        return _refused(request, ctx, state, phone)
    user = auth.check_password(phone, request.POST.get("password", ""))
    if user is None:
        auth.audit(request, auth.FAILED, phone=phone, stage="password")
        ctx["error"] = t["login_failed"]
        return render(request, "adminweb/login.html", ctx, status=401)
    if not codes.available():
        if settings.IS_PRODUCTION:
            auth.audit(request, "admin_web_login_refused", actor=user, object_id=user.pk, reason="sms_unavailable")
            ctx["error"] = t["no_sms"]
            return render(request, "adminweb/login.html", ctx, status=503)
        auth.sign_in(request, user)  # off production only (a developer's machine, the tests)
        auth.audit(request, "admin_web_login", actor=user, object_id=user.pk, sms=False)
        return redirect("adminweb:overview")
    try:
        codes.issue(user.phone, CodePurpose.ADMIN_WEB, ip=ip, user=user)
    except codes.CodeError as exc:
        auth.audit(request, "admin_web_code_not_sent", actor=user, object_id=user.pk, error=exc.code)
        ctx["error"] = t["code_errors"].get(exc.code, t["code_errors"]["send_failed"])
        return render(request, "adminweb/login.html", ctx, status=exc.status)
    auth.start_pending(request, user)
    return redirect("adminweb:code")


def code_view(request):
    user = auth.pending_user(request)
    if user is None:
        return redirect("adminweb:login")
    ctx = _base(request)
    t, ip = ctx["t"], client_ip(request)
    ctx.update(error=None, notice=None, code_sent=t["code_sent"].format(tail=ctx["fmt"].n(user.phone[-3:])))
    if request.method != "POST":
        return render(request, "adminweb/code.html", ctx)
    state = auth.blocked(user.phone, ip)
    if state:
        auth.sign_out(request)
        return _refused(request, ctx, state, user.phone)
    if request.POST.get("resend"):
        try:
            codes.issue(user.phone, CodePurpose.ADMIN_WEB, ip=ip, user=user)
            ctx["notice"] = t["resent"]
        except codes.CodeError as exc:
            auth.audit(request, "admin_web_code_not_sent", actor=user, object_id=user.pk, error=exc.code)
            ctx["error"] = t["code_errors"].get(exc.code, t["code_errors"]["send_failed"])
        return render(request, "adminweb/code.html", ctx)
    try:
        codes.verify(user.phone, CodePurpose.ADMIN_WEB, request.POST.get("code"), user=user, ip=ip)
    except codes.CodeError as exc:
        auth.audit(request, auth.FAILED, actor=user, phone=user.phone, stage="code", error=exc.code)
        ctx["error"] = t["code_errors"].get(exc.code, t["code_errors"]["wrong"])
        return render(request, "adminweb/code.html", ctx, status=400)
    auth.sign_in(request, user)
    auth.audit(request, "admin_web_login", actor=user, object_id=user.pk, sms=True)
    return redirect("adminweb:overview")


@require_POST
def logout_view(request):
    admin = auth.current_admin(request)
    if admin is not None:
        auth.audit(request, "admin_web_logout", actor=admin, object_id=admin.pk)
    auth.sign_out(request)
    return redirect("adminweb:login")


# ── overview ────────────────────────────────────────────────────────────────────

SCHEDULER_GRACE = datetime.timedelta(minutes=30)  # the scheduler runs every 15 minutes: two intervals


def scheduler_status(t, fmt):
    """Whether the cycle (yawmiyati.cycle) runs, from its heartbeats, one per trigger: the newest run of any kind, when
    and how (scheduled by manage.py run_cycle, or on demand from app/config), and whether anything ran in the last
    SCHEDULER_GRACE. The panel never runs that work itself, so this is where a stopped cycle shows: no run of any kind
    for longer, a run that started and never finished, or none yet. The last scheduled run is shown apart, so scheduled
    runs stay distinct from on-demand ones. Also an alarm when the fund's check now due has not run past the grace.
    Reads only."""
    from fund import weekly
    from fund.models import CheckTrigger, WeeklyCheck
    from yawmiyati import cycle
    now = timezone.now()

    def when(dt):
        local = timezone.localtime(dt)
        return f"{fmt.date(local.date())} {fmt.n(local.strftime('%H:%M'))}"

    beats = cycle.heartbeats()
    beat = max(beats.values(), key=lambda b: b.started_at, default=None)
    if beat is None:
        state, beat_line = "alarm", t["hb_never"]
    else:
        how = t["hb_how"][beat.name]
        if beat.finished_at is None and now - beat.started_at > SCHEDULER_GRACE:
            state, beat_line = "alarm", t["hb_stuck"].format(when=when(beat.started_at), how=how)
        elif now - (beat.finished_at or beat.started_at) > SCHEDULER_GRACE:
            state, beat_line = "alarm", t["hb_stale"].format(when=when(beat.finished_at or beat.started_at), how=how)
        elif beat.steps_failed:
            state, beat_line = "warn", t["hb_failed_steps"].format(when=when(beat.finished_at or beat.started_at),
                                                                   how=how, n=fmt.n(beat.steps_failed))
        else:
            state, beat_line = "ok", t["hb_ok"].format(when=when(beat.finished_at or beat.started_at), how=how)
    scheduled = beats.get(cycle.SCHEDULED)
    scheduled_line = t["hb_scheduled_last"].format(when=when(scheduled.started_at)) if scheduled \
        else t["hb_scheduled_never"]

    moment, target = weekly.check_moment(now)
    current = WeeklyCheck.objects.filter(target_week=target).first()
    if current:
        check_line = t["check_ran"].format(trigger=current.get_trigger_display())
    elif now - moment > SCHEDULER_GRACE:
        state, check_line = "alarm", t["scheduler_missed"].format(moment=when(moment))
    else:
        check_line = t["scheduler_soon"].format(moment=when(moment))
    last = WeeklyCheck.objects.order_by("-run_at").first()
    return {"state": state, "lines": [beat_line, check_line, scheduled_line],
            "last": t["check_last"].format(when=when(last.run_at), trigger=last.get_trigger_display()) if last
            else t["scheduler_never"]}


@panel_page("overview")
def overview(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    latest = Donation.objects.order_by("-donated_at").values_list("donated_at", flat=True).first()
    counts = [
        ("pending_businesses", BusinessProfile.objects.filter(verification_status=VerificationStatus.PENDING).count()),
        ("open_disputes", Dispute.objects.filter(status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW]).count()),
        ("donations", Donation.objects.count()),
        ("live_campaigns", Campaign.objects.filter(status=CampaignStatus.LIVE).count()),
        ("audit_day", AuditEvent.objects.filter(timestamp__gte=timezone.now() - datetime.timedelta(days=1)).count()),
    ]
    ctx.update(
        scheduler=scheduler_status(t, fmt),
        counts=[{"label": t["counts"][key], "value": fmt.n(value)} for key, value in counts],
        last_donation=t["last_donation"].format(when=fmt.date(timezone.localtime(latest).date())) if latest else "",
        sections=[{"name": name, "label": t["nav"][name], "about": t["sections"][name], "url": reverse(url)}
                  for name, url in PAGES if name != "overview"])
    return render(request, "adminweb/overview.html", ctx)


# ── donations import (fund.chuffed.plan_csv / import_csv) ─────────────────────

def _amount(minor, currency):
    if minor is None:
        return "—"
    if currency in fund_services.ZERO_DECIMAL:
        return f"{minor:,} {currency}"
    major, cents = divmod(int(minor), 100)
    return f"{major:,}.{cents:02d} {currency}"


def _masked(email):
    name, _, domain = email.partition("@")
    return f"{name[:1]}…@{domain}" if domain else "—"


def _reason(t, fmt, planned, campaign, lang):
    if planned.outcome == chuffed.INVALID:
        return t["reasons"][planned.reason]
    if planned.outcome == chuffed.REPEAT:
        return t["reasons"]["repeat"].format(line=fmt.n(planned.first_line))
    if planned.existing is not None and planned.existing.campaign_id != campaign.pk:
        return t["reasons"]["other_campaign"].format(campaign=_title(planned.existing.campaign, lang))
    if planned.outcome == chuffed.EXISTING:
        return t["reasons"]["existing"]
    return ""


def _preview_rows(t, fmt, lang, rows, campaign):
    from jobs import categories
    names = categories.labels(lang)  # one query, not one per row
    out = []
    for r in rows:
        p = r.parsed
        out.append({"line": fmt.n(r.line), "id": r.donation_id or "—", "outcome": r.outcome,
                    "result": t["outcome"][r.outcome], "why": _reason(t, fmt, r, campaign, lang),
                    "amount": _amount(p.amount, p.currency) if p else "—",
                    "date": fmt.date(timezone.localtime(p.donated_at).date()) if p else "—",
                    "email": _masked(p.email) if p else "—",
                    "category": names.get(p.category, p.category) if p and p.category else "—"})
    return out


def _title(campaign, lang):
    return campaign.title_ar if lang == "ar" else campaign.title_en


def _digest(text_body, campaign_pk):
    return hashlib.sha256(f"{campaign_pk}:{text_body}".encode()).hexdigest()


@panel_page("import", section="fund")
def donations_import(request, admin, ctx):
    from adminweb.fund import fund_tabs
    t, fmt = ctx["t"], ctx["fmt"]
    ctx["tabs"] = fund_tabs(t, "import")
    campaigns = list(Campaign.objects.order_by("-created_at"))
    live = [c for c in campaigns if c.status == CampaignStatus.LIVE]
    ctx.update(campaigns=campaigns, chosen=str(live[0].pk) if len(live) == 1 else "", error=None,
               example="ID,First Name,Email,Donation,Currency,Converted amount,Date (UTC),Perk answer\n"
                       "501,Mary,mary@example.com,40.00,AUD,26.40,2026-12-01 23:00:00,Cleaning")
    step = request.POST.get("step") if request.method == "POST" else None
    if step == "cancel":
        request.session.pop(IMPORT_HELD, None)
        return redirect("adminweb:donations-import")
    if step == "commit":
        return _commit(request, admin, ctx)
    if step != "preview":
        return render(request, "adminweb/import.html", ctx)

    errors = t["import_errors"]
    campaign = next((c for c in campaigns if str(c.pk) == request.POST.get("campaign", "")), None)
    upload = request.FILES.get("file")
    ctx["chosen"] = str(campaign.pk) if campaign else ""
    problem = "campaign" if campaign is None else "file" if upload is None else \
        "size" if upload.size > IMPORT_MAX_BYTES else None
    body = None
    if problem is None:
        try:
            body = upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            problem = "encoding"
    if problem is None and chuffed.missing_columns(body):
        ctx["error"] = errors["columns"].format(columns="، ".join(chuffed.missing_columns(body))
                                                if ctx["lang"] == "ar" else ", ".join(chuffed.missing_columns(body)))
        return render(request, "adminweb/import.html", ctx, status=400)
    rows = chuffed.plan_csv(body, campaign) if problem is None else []
    if problem is None and not rows:
        problem = "empty"
    if problem:
        ctx["error"] = errors[problem]
        return render(request, "adminweb/import.html", ctx, status=400)
    name = upload.name[:100]
    digest = _digest(body, campaign.pk)
    request.session[IMPORT_HELD] = {"text": body, "campaign": campaign.pk, "digest": digest, "at": time.time(),
                                    "name": name}
    tally = {key: sum(1 for r in rows if r.outcome == key) for key in
             (chuffed.NEW, chuffed.FILL, chuffed.EXISTING, chuffed.REPEAT, chuffed.INVALID)}
    auth.audit(request, "admin_web_import_previewed", actor=admin, object_id=campaign.pk, file=name, **tally)
    ctx.update(preview=True, campaign=campaign, file_name=name, digest=digest,
               result_meta=t["preview_meta"].format(name=name, campaign=_title(campaign, ctx["lang"])),
               rows=_preview_rows(t, fmt, ctx["lang"], rows, campaign),
               tally=[{"key": k, "label": t["summary"][k], "value": fmt.n(v)} for k, v in tally.items()],
               writes=tally[chuffed.NEW] + tally[chuffed.FILL])
    return render(request, "adminweb/import.html", ctx)


def _commit(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    held = request.session.get(IMPORT_HELD)
    if not isinstance(held, dict) or held.get("digest") != request.POST.get("digest") \
            or time.time() - held.get("at", 0) > IMPORT_HELD_SECONDS \
            or _digest(held.get("text", ""), held.get("campaign")) != held.get("digest"):
        request.session.pop(IMPORT_HELD, None)
        ctx["error"] = t["import_errors"]["expired"]
        return render(request, "adminweb/import.html", ctx, status=400)
    campaign = Campaign.objects.get(pk=held["campaign"])
    request.session.pop(IMPORT_HELD, None)  # one import per preview
    try:
        summary = chuffed.import_csv(held["text"], campaign, admin)
    except fund_services.FundError:
        ctx["error"] = t["import_errors"]["columns"].format(columns=", ".join(chuffed.REQUIRED_COLUMNS))
        return render(request, "adminweb/import.html", ctx, status=400)
    rows = []
    for r in summary["rows"]:
        outcome = r["outcome"]
        why = t["reasons"][r["reason"]] if outcome == chuffed.INVALID else \
            t["reasons"]["repeat"].format(line=fmt.n(r["first_line"])) if outcome == chuffed.REPEAT else \
            t["reasons"]["existing"] if outcome == chuffed.EXISTING else ""
        rows.append({"line": fmt.n(r["line"]), "id": r["id"] or "—", "outcome": outcome,
                     "result": t["outcome"][outcome], "why": why})
    counts = {"created": summary["created"], "updated": summary["updated"],
              "existing": sum(1 for r in summary["rows"] if r["outcome"] == chuffed.EXISTING),
              "repeat": sum(1 for r in summary["rows"] if r["outcome"] == chuffed.REPEAT),
              "invalid": len(summary["invalid_rows"])}
    ctx.update(report=True, campaign=campaign, rows=rows,
               result_meta=t["report_meta"].format(name=held.get("name", ""), campaign=_title(campaign, ctx["lang"])),
               tally=[{"key": k, "label": t["summary"][k], "value": fmt.n(v)} for k, v in counts.items()])
    return render(request, "adminweb/import.html", ctx)


# ── pilot summary (reporting.views, as the app's) ───────────────────────────────

@panel_page("pilot")
def pilot_summary(request, admin, ctx):
    """Reads only: opening or refreshing it confirms nothing. The 24-hour auto-confirm of work days runs in the
    scheduled cycle (yawmiyati.cycle) and when the apps load, not here."""
    from reporting.views import _compute_pilot_summary
    t, fmt = ctx["t"], ctx["fmt"]
    data = _compute_pilot_summary()
    ctx["rows"] = [(t["metrics"].get(key, key),
                    fmt.money(value) if key == "total_verified_paid_minor_units" else fmt.n(value))
                   for key, value in data.items()]
    return render(request, "adminweb/pilot.html", ctx)


@panel_page("pilot_export")
def pilot_summary_export(request, admin, ctx):
    """The same CSV as the app's export (reporting.views.PilotSummaryExportView)."""
    from reporting.views import _compute_pilot_summary
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="pilot_summary.csv"'
    csv_safe.write(response, ["Metric", "Value"], _compute_pilot_summary().items())
    return response


# ── audit log ───────────────────────────────────────────────────────────────────

def _local_day(raw, end=False):
    day = datetime.date.fromisoformat(raw)
    moment = datetime.datetime.combine(day + datetime.timedelta(days=1) if end else day, datetime.time.min)
    return timezone.make_aware(moment)


@panel_page("audit")
def audit_log(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    f = {k: request.GET.get(k, "").strip()[:100] for k in AUDIT_FILTERS}
    events = AuditEvent.objects.select_related("actor").order_by("-timestamp")
    if f["action"]:
        events = events.filter(action__startswith=f["action"])
    if f["model"]:
        events = events.filter(model_name__iexact=f["model"])
    if f["object"]:
        events = events.filter(object_id=f["object"])
    if f["actor"]:
        events = events.filter(actor__phone=auth.phone_key(f["actor"]))
    if f["hide_views"]:
        events = events.exclude(action=VIEW)
    ctx["error"] = None
    try:
        if f["from"]:
            events = events.filter(timestamp__gte=_local_day(f["from"]))
        if f["to"]:
            events = events.filter(timestamp__lt=_local_day(f["to"], end=True))
    except ValueError:
        ctx["error"] = t["bad_date"]
        events = events.none()
    paginator = Paginator(events, AUDIT_PER_PAGE)
    page = paginator.get_page(request.GET.get("page"))
    keep = {k: v for k, v in f.items() if v}

    def link(number):
        from urllib.parse import urlencode
        return "?" + urlencode({**keep, "page": number})

    ctx.update(
        f=f,
        events=[{"time": f"{fmt.date(timezone.localtime(e.timestamp).date())} "
                         f"{fmt.n(timezone.localtime(e.timestamp).strftime('%H:%M:%S'))}",
                 "actor": f"{e.actor.phone} · {e.actor.get_role_display() if ctx['lang'] == 'ar' else e.actor.role}"
                 if e.actor else t["system"],
                 "action": e.action, "object": f"{e.model_name} {e.object_id}".strip(), "ip": e.ip_address or "—",
                 "details": json.dumps(e.details, ensure_ascii=False, default=str)[:400] if e.details else ""}
                for e in page.object_list],
        page_line=t["page_of"].format(page=fmt.n(page.number), pages=fmt.n(paginator.num_pages),
                                      count=fmt.n(paginator.count)),
        prev_url=link(page.previous_page_number()) if page.has_previous() else None,
        next_url=link(page.next_page_number()) if page.has_next() else None)
    return render(request, "adminweb/audit.html", ctx)
