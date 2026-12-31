"""«حساب المؤسسة» web pages under /org/ (server-rendered, Arabic RTL by default, English available).

Sign-in, the one-time set-password link, sessions and failed-attempt limits work as on the observer
dashboard. Each page checks the member's role on the server and is written to the audit log with its
filters, as is every download, upload and payment. Phone numbers, wallets, Jawwal Pay transaction numbers,
dispute texts and locations are never shown; workers appear under their programme pseudonym.
"""
import datetime
import io
import mimetypes
import time
from collections import Counter, defaultdict
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.password_validation import (
    MinimumLengthValidator, get_default_password_validators, validate_password,
)
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from django.views.decorators.http import require_POST, require_safe

from accounts.models import Role, User
from audit.models import AuditEvent
from jobs import categories as sectors
from observers.audit import client_ip
from observers.models import ObserverLevel
from programmes.tokens import institution_password_token
from programmes import ledger as L
from programmes import payout, services, wathb_support
from reporting import reconciliation
from programmes.backends import InstitutionEmailBackend
from programmes.i18n import MONTHS, text
from programmes.models import (
    BusinessConfirmation, Eligibility, EligibleWorker, MemberRole, ProgrammeBusiness, SupportPayment,
)
from yawmiyati import csv_safe
from yawmiyati.money import SHEKEL_SIGN, format_amount, to_arabic_indic

LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
PASSWORD_MIN_LENGTH = 12
DAYS_PER_PAGE = 50
ASSETS = Path(__file__).resolve().parent / "assets"

M, ME, F = MemberRole.MANAGER, MemberRole.ME, MemberRole.FINANCE
# Which role may open which page (enforced here, on the server). The sidebar shows only these.
PAGES = [
    ("welcome", {M, ME, F}, "programmes:welcome"),  # «البداية»: every role; the first page while nothing has started
    ("dashboard", {M, ME}, "programmes:dashboard"),
    ("businesses", {M, ME}, "programmes:businesses"),
    ("workers", {M, ME}, "programmes:workers"),
    ("days", {M, ME}, "programmes:days"),
    ("statements", {M, F}, "programmes:statements"),
    ("reports", {M, ME, F}, "programmes:reports"),
    ("settings", {M}, "programmes:settings"),
    ("balance", {M, F}, "programmes:balance"),  # «وَثْب يدفع عنكم» programmes only (_context)
    ("candidates", {M}, "programmes:candidates"),  # placement programmes only, while PLACEMENTS_ENABLED (_context)
    ("placements", {M, ME, F}, "programmes:placements"),  # the same gate; FINANCE too since phase 6 (period pays)
    ("period_statement", {M, ME, F}, "programmes:period-statement"),  # the same gate
    ("requests", {M, ME}, "programmes:termination-requests"),  # the same gate; only MANAGER decides
    ("extensions", {M, ME, F}, "programmes:extension-requests"),  # the same gate; only MANAGER decides
]
ALLOWED = {name: roles for name, roles, _ in PAGES}
LOGGED_FILTERS = ("programme", "week", "business", "filter", "month", "page")


def log(request, action, user=None, **details):
    services.audit(user if user is not None else (request.user if request.user.is_authenticated else None),
                   action, "Institution", getattr(user or request.user, "pk", "") or "", ip=client_ip(request),
                   **details)


# ── formatting (Eastern Arabic digits in Arabic, as in the app) ─────────────────

class Fmt:
    def __init__(self, lang):
        self.lang = lang

    def n(self, value):
        return to_arabic_indic(value) if self.lang == "ar" else str(value)

    def money(self, agorot):
        """«1,234.56 ₪», «١٬٢٣٤٫٥٦ ₪»: thousands separated, whole amounts without decimals."""
        return format_amount(agorot, SHEKEL_SIGN, grouping=True, arabic=self.lang == "ar")

    def date(self, day):
        if day is None:
            return "—"
        return f"{self.n(day.day)} {MONTHS[self.lang][day.month - 1]} {self.n(day.year)}"

    def short(self, day):
        return f"{self.n(day.day)} {MONTHS[self.lang][day.month - 1]}"

    def period(self, start, end):
        return f"{self.date(start)} – {self.date(end)}"

    def percent(self, value):
        return self.n(value)


def worker_label(programme, t, fmt, eligible, worker=None):
    """The programme pseudonym. A real name only with named visibility, a signed data-sharing agreement
    and the worker's consent to it (consent version 3, not active yet), so never today."""
    if programme.worker_visibility == ObserverLevel.NAMED and programme.data_sharing_signed and worker is not None \
            and (worker.consent_version or 0) >= 3:
        try:
            return worker.worker_profile.full_name
        except Exception:
            pass
    if eligible is None:
        return "—"
    return f"{t['worker_word']} {fmt.n(eligible.pseudonym)}"


# ── access ──────────────────────────────────────────────────────────────────────

def _member(request):
    user = request.user
    if user.is_authenticated and user.role == Role.INSTITUTION:
        return getattr(user, "institution_member", None)
    return None


def org_page(page, needs_programme=True):
    """Signed-in members whose role allows the page; every view is audited with its filters. Without a programme the
    page is «حسابكم جاهز» (no_programme.html), unless needs_programme is False (the welcome page)."""
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            member = _member(request)
            if member is None:
                return redirect("programmes:login")
            t, fmt = text(member.language), Fmt(member.language)
            programmes = list(services.programmes_for_member(member))
            programme = _chosen_programme(request, programmes)
            filters = {k: v[:50] for k, v in request.GET.items() if k in LOGGED_FILTERS and v}
            if member.role not in ALLOWED[page]:
                log(request, "org_view_denied", page=page, role=member.role)
                return render(request, "programmes/forbidden.html",
                              _context(request, member, programme, programmes, page, t, fmt), status=403)
            log(request, "org_view", page=page, role=member.role,
                programme_id=programme.pk if programme else None, filters=filters)
            if programme is None and needs_programme:
                return render(request, "programmes/no_programme.html",
                              _context(request, member, None, programmes, page, t, fmt))
            ctx = _context(request, member, programme, programmes, page, t, fmt)
            return view(request, member, programme, ctx, *args, **kwargs)
        return wrapper
    return decorator


def _chosen_programme(request, programmes):
    by_id = {str(p.pk): p for p in programmes}
    wanted = request.GET.get("programme")
    if wanted in by_id:
        request.session["org_programme"] = wanted
    chosen = by_id.get(request.session.get("org_programme", ""))
    return chosen or (programmes[0] if programmes else None)


def payer_text(t, programme, key, otherwise):
    """Who pays the businesses decides some texts: t[key + "_wathb"] when Wathb pays them from the programme balance
    («وَثْب يدفع عنكم», payout.wathb_pays); otherwise the current text (the institution pays: payout.payer_is_institution;
    a fund programme keeps it too)."""
    return t[f"{key}_wathb"] if payout.wathb_pays(programme) else otherwise


def sample_url(lang):
    """ORG_SAMPLE_URL in the member's language, or "" (then nothing mentions the sample)."""
    url = settings.ORG_SAMPLE_URL
    if not url:
        return ""
    return f"{url}{'&' if '?' in url else '?'}lang={lang}"


def _placement_nav(nav, t):
    """A placement programme pays by period: «كشف الفترة» leads, and the weekly ledger follows it, labelled as the
    detail behind it. The ledger page itself is unchanged."""
    by_name = {item["name"]: item for item in nav}
    period, weekly = by_name.get("period_statement"), by_name.get("statements")
    if period is None or weekly is None:
        return nav
    weekly["label"] = t["nav_statements_detail"]
    out = [item for item in nav if item["name"] != "period_statement"]
    out.insert(out.index(weekly), period)
    return out


def in_sample(request):
    """A sample session (/org/sample/, demo only): read-only, no «البداية», a way back to the real account."""
    return bool(request.session.get(SAMPLE_SESSION_KEY))


def _context(request, member, programme, programmes, page, t, fmt):
    if programmes:
        from placements.services import candidates_available
        nav = [{"name": name, "label": t["nav"][name], "url": reverse(url), "current": name == page}
               for name, roles, url in PAGES if member.role in roles
               and (name != "balance" or (programme is not None and payout.wathb_pays(programme)))
               and (name not in ("candidates", "placements", "requests", "extensions", "period_statement") or candidates_available(programme))]
        if candidates_available(programme):
            nav = _placement_nav(nav, t)
    else:  # no programme yet: no page would have anything (/org/ opens «حسابكم جاهز» for every role)
        nav = [{"name": name, "label": t["nav"][name], "url": reverse(url), "current": name == page}
               for name, _, url in PAGES if name in ("welcome", "dashboard")]
    sample = sample_url(member.language)
    if in_sample(request):  # the sample is entered directly: no «البداية», no link to itself
        nav, sample = [item for item in nav if item["name"] != "welcome"], ""
    if sample:
        nav.append({"name": "sample", "label": t["nav"]["sample"], "url": sample, "current": False})
    return {"t": t, "fmt": fmt, "lang": member.language, "dir": t["dir"], "member": member, "page": page,
            "programme": programme, "programmes": programmes, "nav": nav, "sample_url": sample,
            "start_steps": [(fmt.n(i + 1), step) for i, step in enumerate(t["steps"])],
            "role_label": t["roles"][member.role],
            "period": fmt.period(programme.start_date, programme.end_date) if programme else "",
            "now": fmt.date(timezone.localdate()), "now_time": fmt.n(timezone.localtime().strftime("%H:%M"))}


# ── sign-in (as the observer dashboard) ─────────────────────────────────────────

def _recent_failures(email, ip):
    since = timezone.now() - datetime.timedelta(seconds=LOGIN_WINDOW_SECONDS)
    recent = AuditEvent.objects.filter(action="org_login_failed", timestamp__gte=since)
    by_email = recent.filter(details__email=email).count() if email else 0
    by_ip = recent.filter(ip_address=ip).count() if ip else 0
    return max(by_email, by_ip)


def login_view(request):
    lang = request.GET.get("lang") if request.GET.get("lang") in ("ar", "en") else "ar"
    t = text(lang)
    ctx = {"t": t, "lang": lang, "dir": t["dir"], "error": None,
           "notice": t["password_set"] if request.GET.get("done") else None}
    if request.method != "POST":
        return render(request, "programmes/login.html", ctx)
    email = request.POST.get("email", "").strip().lower()
    ip = client_ip(request)
    if _recent_failures(email, ip) >= LOGIN_MAX_FAILURES:
        log(request, "org_login_blocked", email=email)
        ctx["error"] = t["login_locked"]
        return render(request, "programmes/login.html", ctx, status=429)
    user = InstitutionEmailBackend().authenticate(request, email=email, password=request.POST.get("password", ""))
    member = getattr(user, "institution_member", None) if user else None
    if user is None or member is None or not member.is_usable:
        log(request, "org_login_failed", email=email)
        ctx["error"] = t["login_failed"]
        return render(request, "programmes/login.html", ctx, status=401)
    login(request, user, backend="programmes.backends.InstitutionEmailBackend")
    request.session.set_expiry(settings.OBSERVER_SESSION_SECONDS)
    request.session["org_login_at"] = time.time()
    log(request, "org_login", user=user)
    if not has_started(member):  # nothing to follow yet: the welcome page
        return redirect("programmes:welcome")
    return redirect("programmes:dashboard")


SAMPLE_SESSION_KEY = "org_sample"


@require_safe
def sample_entry(request):
    """GET /org/sample/?lang=ar|en, on the demo service only (404 everywhere else): signs the visitor in as the sample
    programme's MANAGER of that language (programmes/sample_seed.py), as login_view does, with the sample flag, and
    opens the dashboard. No password and no secret: the data is fictional, and a sample session only reads
    (InstitutionAccessMiddleware refuses every POST)."""
    from programmes import sample_seed
    if not getattr(settings, "DEMO_MODE", False):
        raise Http404
    lang = request.GET.get("lang") if request.GET.get("lang") in ("ar", "en") else "ar"
    email = {language: address for language, _, address in sample_seed.MEMBERS}[lang]
    user = User.objects.filter(email=email, role=Role.INSTITUTION, is_active=True).first()
    member = getattr(user, "institution_member", None) if user else None
    if member is None:
        raise Http404
    login(request, user, backend="programmes.backends.InstitutionEmailBackend")
    request.session.set_expiry(settings.OBSERVER_SESSION_SECONDS)
    request.session["org_login_at"] = time.time()
    request.session[SAMPLE_SESSION_KEY] = lang
    programme = services.programmes_for_member(member).first()
    if programme is not None:
        request.session["org_programme"] = str(programme.pk)
    log(request, "org_sample_entry", user=user, lang=lang)
    return redirect("programmes:dashboard")


def has_started(member):
    """Whether the member's institution has a programme that has started (and was not cancelled)."""
    return services.programmes_for_member(member).filter(start_date__lte=timezone.localdate(),
                                                         cancelled_on__isnull=True).exists()


@require_POST
def logout_view(request):
    if _member(request) is not None:
        log(request, "org_logout")
    logout(request)
    return redirect("programmes:login")


def set_password_view(request, uidb64, token):
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(uidb64)), role=Role.INSTITUTION)
    except (User.DoesNotExist, ValueError, TypeError, ValidationError):
        user = None
    lang = getattr(getattr(user, "institution_member", None), "language", "ar")
    t = text(lang)
    ctx = {"t": t, "lang": lang, "dir": t["dir"], "errors": []}
    if user is None or not institution_password_token.check_token(user, token):
        ctx["invalid"] = True
        return render(request, "programmes/set_password.html", ctx, status=400)
    if request.method != "POST":
        return render(request, "programmes/set_password.html", ctx)
    password, password2 = request.POST.get("password", ""), request.POST.get("password2", "")
    if password != password2:
        ctx["errors"] = [t["passwords_differ"]]
        return render(request, "programmes/set_password.html", ctx, status=400)
    try:
        validate_password(password, user, password_validators=[
            *get_default_password_validators(), MinimumLengthValidator(min_length=PASSWORD_MIN_LENGTH)])
    except ValidationError as exc:
        ctx["errors"] = list(exc.messages)
        return render(request, "programmes/set_password.html", ctx, status=400)
    user.set_password(password)  # also invalidates the link
    user.save(update_fields=["password"])
    log(request, "org_password_set", user=user)
    return redirect(f"{reverse('programmes:login')}?done=1&lang={lang}")


def asset(request, name):
    """The self-hosted font files and the Wathb mark (no CDN, no outside requests)."""
    path = (ASSETS / name).resolve()
    if path.parent != ASSETS or not path.is_file() or path.suffix not in (".woff2", ".svg", ".css"):
        raise Http404
    response = FileResponse(path.open("rb"), content_type=mimetypes.guess_type(path.name)[0] or "font/woff2")
    response["Cache-Control"] = "public, max-age=604800"
    return response


# ── shared numbers ──────────────────────────────────────────────────────────────

def _eligible_by_worker(programme):
    return {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}


def _support_cell(t, fmt, programme, day, wathb_pays=False):
    if wathb_pays:  # Wathb pays every day fund.daily accepts (wathb_support.day_support)
        share = wathb_support.day_support(programme, day)
        return fmt.money(share) if share is not None else "—"
    if day.kind == L.VERIFIED:
        return fmt.money(programme.support_rate)
    if day.kind == L.OTHER_PROOF:
        return t["by_institution"]
    return "—"


def _badge(t, day):
    if day.kind in (L.VERIFIED, L.OTHER_PROOF):
        return {"cls": "ack" if day.kind == L.VERIFIED else "other", "text": t["proofs"].get(day.proof_level, day.proof_level)}
    if day.pending_reason == L.OPEN_DISPUTE:
        return {"cls": "dispute", "text": t["open_dispute"]}
    if day.pending_reason == L.AWAITING_ACK:
        return {"cls": "wait", "text": t["awaiting_ack"]}
    return {"cls": "wait", "text": t["not_finished"]}


def _attention(t, fmt, ledger, counts, support=None):
    items = []
    if counts.open_dispute:
        items.append((t["att_disputes"].format(n=fmt.n(counts.open_dispute)), reverse("programmes:days") + "?filter=OPEN_DISPUTE"))
    if support is not None:
        return items + _wathb_attention(t, fmt, ledger, counts, support)
    unpaid = [l for l in ledger.lines.values() if l.frozen is None and l.amount_due > 0
              and l.week + datetime.timedelta(days=6) < ledger.today]
    if unpaid:
        items.append((t["att_unpaid"].format(n=fmt.n(len(unpaid))), reverse("programmes:statements")))
    unconfirmed = [l for l in ledger.lines.values() if l.payment and l.payment.business_status == BusinessConfirmation.PENDING]
    if unconfirmed:
        items.append((t["att_unconfirmed"].format(n=fmt.n(len(unconfirmed))), reverse("programmes:statements")))
    not_received = [l for l in ledger.lines.values() if l.payment and l.payment.business_status == BusinessConfirmation.NOT_RECEIVED]
    if not_received:
        items.append((t["att_not_received"].format(n=fmt.n(len(not_received))), reverse("programmes:statements")))
    if counts.awaiting_ack:
        items.append((t["att_awaiting"].format(n=fmt.n(counts.awaiting_ack)), reverse("programmes:days") + "?filter=AWAITING_ACK"))
    items += _budget_attention(t, fmt, ledger.budget_percent)
    return items


def _budget_attention(t, fmt, p):
    if p >= 100:
        return [(t["att_budget_100"].format(p=fmt.n(p)), reverse("programmes:reports"))]
    if p >= 80:
        return [(t["att_budget_80"].format(p=fmt.n(p)), reverse("programmes:reports"))]
    return []


def _wathb_attention(t, fmt, ledger, counts, support):
    """«وَثْب يدفع عنكم»: the institution records no payment, so no statement waits for one. Days awaiting the worker,
    businesses that said a daily payment did not reach them, the transfer still missing, and the budget while the
    programme runs."""
    from programmes import wathb
    programme = ledger.programme
    items = []
    if counts.awaiting_ack:
        items.append((t["att_awaiting"].format(n=fmt.n(counts.awaiting_ack)), reverse("programmes:days") + "?filter=AWAITING_ACK"))
    not_received = wathb_support.not_received(programme)
    if not_received:
        items.append((t["att_not_received"].format(n=fmt.n(not_received)), reverse("programmes:balance")))
    if programme.wathb_funded_on is None and not programme.cancelled_on:
        incoming = wathb.money(programme)["incoming"]
        items.append((t["att_not_funded"].format(missing=fmt.money(max(0, programme.support_budget - incoming)),
                                                 budget=fmt.money(programme.support_budget)),
                      reverse("programmes:balance")))
    if not programme.has_ended:
        items += _budget_attention(t, fmt, support.budget_percent)
    return items


# ── «البداية» ───────────────────────────────────────────────────────────────────

SAMPLE_BUDGET, SAMPLE_DAYS = 1_000_000, 480  # the sample programme's own figures (programmes/sample_seed.py)
ABOUT_PAGES = ("dashboard", "businesses", "workers", "days", "statements", "balance", "reports")


def _account_line(t, fmt, programme):
    """«حسابكم»: where the programme stands."""
    if programme is None:
        return [t["account_none"]]
    today = timezone.localdate()
    if programme.cancelled_on:
        return [t["account_cancelled"].format(name=programme.name, date=fmt.date(programme.cancelled_on))]
    if today < programme.start_date:
        lines = [t["account_upcoming"].format(name=programme.name, date=fmt.date(programme.start_date))]
        if payout.wathb_pays(programme) and programme.wathb_funded_on is None:
            from programmes import wathb
            lines.append(t["account_funding"].format(incoming=fmt.money(wathb.money(programme)["incoming"]),
                                                     budget=fmt.money(programme.support_budget)))
        return lines
    if programme.has_ended:
        return [t["account_ended"].format(name=programme.name, date=fmt.date(programme.end_date))]
    return [t["account_running"].format(name=programme.name,
                                        n=fmt.n(L.week_number(programme, L.current_week(programme, today))),
                                        total=fmt.n(len(L.programme_weeks(programme))))]


@org_page("welcome", needs_programme=False)
def welcome(request, member, programme, ctx):
    if in_sample(request):
        return redirect("programmes:dashboard")
    t, fmt = ctx["t"], ctx["fmt"]
    balance = programme is None or payout.wathb_pays(programme)
    pages = [{"name": name, "label": t["nav"][name], "about": t["pages_about"][name]} for name in ABOUT_PAGES
             if member.role in ALLOWED[name] and (name != "balance" or balance)]
    contact = ""
    if settings.ORG_CONTACT_NAME and settings.ORG_CONTACT_PHONE:
        contact = {"name": settings.ORG_CONTACT_NAME, "phone": settings.ORG_CONTACT_PHONE,
                   "tel": "".join(ch for ch in settings.ORG_CONTACT_PHONE if ch.isdigit() or ch == "+")}
    before, _, after = t["welcome_title"].partition("{institution}")  # the name is set apart in the banner
    ctx.update(
        title=t["welcome_title"].format(institution=member.institution.name), hello={"before": before, "after": after},
        sample_text=t["sample_text"].format(amount=format_amount(SAMPLE_BUDGET, grouping=True, arabic=ctx["lang"] == "ar"),
                                            days=fmt.n(SAMPLE_DAYS)),
        account=_account_line(t, fmt, programme), pages=pages,
        show_steps=not has_started(member), contact=contact)
    return render(request, "programmes/welcome.html", ctx)


# ── 1. لوحة البرنامج ─────────────────────────────────────────────────────────────

def home(request):
    member = _member(request)
    if member is not None and member.role == F:
        return redirect("programmes:statements")
    return dashboard(request)


@org_page("dashboard")
def dashboard(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    ledger = L.Ledger(programme)
    c = L.count(ledger.days)
    stats = L.eligible_stats(programme, ledger.days)
    memberships = ProgrammeBusiness.objects.filter(programme=programme).count()
    active = len({d.business_id for d in ledger.days})
    weeks = ledger.weeks
    now_week = L.current_week(programme, ledger.today)
    per_week = Counter(d.week for d in ledger.days if d.kind == L.VERIFIED)
    peak = max(per_week.values(), default=0) or 1
    chart = [{"label": f"{t['week']} {fmt.n(i + 1)}", "value": fmt.n(per_week.get(w, 0)),
              "height": round(per_week.get(w, 0) * 100 / peak), "title": f"{fmt.period(w, w + datetime.timedelta(days=6))}: {fmt.n(per_week.get(w, 0))}"}
             for i, w in enumerate(weeks)]
    other_detail = " · ".join(f"{t['proofs'].get(k, k)} {fmt.n(v)}" for k, v in sorted(c.other_by_proof.items()))
    support = wathb_support.for_programme(programme)
    due, paid = (support.due(), support.paid()) if support else (ledger.total_due, ledger.total_paid)
    percent = support.budget_percent if support else ledger.budget_percent
    days_range = t["days_range"].format(min=fmt.n(stats["min_days"]), max=fmt.n(stats["max_days"]))
    if programme.cancelled_on:  # cancelled before its start: no current week
        week_line = t["cancelled_on"].format(date=fmt.date(programme.cancelled_on))
    elif support and ledger.today < programme.start_date:
        week_line = t["starts_on"].format(date=fmt.date(programme.start_date))
    else:
        week_line = t["week_of"].format(n=fmt.n(L.week_number(programme, now_week)), total=fmt.n(len(weeks)))
    ctx.update(
        week_line=week_line,
        cards=[
            {"label": t["card_verified"], "value": fmt.n(c.verified), "sub": ""},
            {"label": t["card_other"], "value": fmt.n(c.other_proof), "sub": other_detail},
            {"label": t["card_pending"], "value": fmt.n(c.pending),
             "sub": f"{t['awaiting_ack']} {fmt.n(c.awaiting_ack)} · {t['open_dispute']} {fmt.n(c.open_dispute)}"},
            {"label": t["card_wages"], "value": fmt.money(c.wages_paid), "sub": ""},
            {"label": t["card_workers"], "value": fmt.n(stats["worked"]),  # an open programme has no list
             "sub": days_range if programme.eligibility == Eligibility.OPEN else
             t["worked_of_listed"].format(worked=fmt.n(stats["worked"]), listed=fmt.n(stats["listed"])) + " · " + days_range},
            {"label": t["card_businesses"], "value": fmt.n(active), "sub": t["of_participating"].format(n=fmt.n(memberships))},
            {"label": t["card_support"], "value": fmt.money(due), "sub": t["paid_of"].format(paid=fmt.money(paid))},
            {"label": t["card_budget"], "value": f"{fmt.percent(percent)}٪" if ctx["lang"] == "ar" else f"{percent}%",
             "sub": t["of_budget"].format(budget=fmt.money(programme.support_budget)), "bar": min(percent, 100),
             "warn": percent >= 80 and not (support and programme.has_ended)},
        ],
        chart=chart, attention=_attention(t, fmt, ledger, c, support))
    from placements import portal as placements_portal
    placements_portal.dashboard_extras(ctx, programme)  # placement programmes only, while PLACEMENTS_ENABLED
    return render(request, "programmes/dashboard.html", ctx)


# ── 2. المنشآت ───────────────────────────────────────────────────────────────────

@org_page("businesses")
def businesses(request, member, programme, ctx):
    from assignments.models import Assignment
    from disputes.models import Dispute, DisputeStatus
    t, fmt = ctx["t"], ctx["fmt"]
    ledger = L.Ledger(programme)
    by_business = defaultdict(list)
    for d in ledger.days:
        by_business[d.business_id].append(d)
    due = business_due(programme, ledger)
    disputes = Counter(Dispute.objects.filter(assignment__job__programme=programme,
                                              status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW])
                       .values_list("assignment__job__business_id", flat=True))
    categories = defaultdict(Counter)
    for business_id, category in Assignment.objects.filter(job__programme=programme).values_list("job__business_id", "job__category"):
        categories[business_id][category] += 1
    labels = sectors.labels()
    from accounts.models import BusinessProfile
    from placements.services import enabled as placements_enabled
    show_host_kind = placements_enabled()
    host_kinds = dict(BusinessProfile.objects.filter(pk__in=ledger.business_names).values_list("pk", "host_kind")) \
        if show_host_kind else {}
    rows, total = [], L.Counts()
    total_due = total_disputes = 0
    for business_id, name in sorted(ledger.business_names.items(), key=lambda kv: kv[1]):
        c = L.count(by_business.get(business_id, []))
        for d in by_business.get(business_id, []):
            total.add(d)
        top = categories[business_id].most_common(1)
        rows.append({"name": name, "category": labels.get(top[0][0], "—") if top and ctx["lang"] == "ar" else (top[0][0].title() if top else "—"),
                     "host_kind": t["host_kinds"].get(host_kinds.get(business_id, ""), "") if show_host_kind else "",
                     "verified": fmt.n(c.verified), "other": fmt.n(c.other_proof), "pending": fmt.n(c.pending),
                     "wages": fmt.money(c.wages_paid), "due": fmt.money(due[business_id]),
                     "disputes": fmt.n(disputes.get(business_id, 0))})
        total_due += due[business_id]
        total_disputes += disputes.get(business_id, 0)
    open_programme = programme.eligibility == Eligibility.OPEN
    ctx.update(rows=rows, total={"verified": fmt.n(total.verified), "other": fmt.n(total.other_proof),
                                 "pending": fmt.n(total.pending), "wages": fmt.money(total.wages_paid),
                                 "due": fmt.money(total_due), "disputes": fmt.n(total_disputes)},
               how_approved=t["how_approved_open"] if open_programme else t["how_approved"], show_host_kind=show_host_kind,
               what_counts=t["what_counts_wathb"] if payout.wathb_pays(programme) else t["what_counts"])
    return render(request, "programmes/businesses.html", ctx)


def business_due(programme, ledger):
    """{business_id: support due}: from fund.daily when Wathb pays (wathb_support), else the ledger's weekly lines."""
    support = wathb_support.for_programme(programme)
    if support is not None:
        return support.due_by_business()
    due = defaultdict(int)
    for line in ledger.lines.values():
        due[line.business_id] += line.amount_due
    return due


# ── 3. العمال ────────────────────────────────────────────────────────────────────

@org_page("workers")
def workers(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    if request.method == "POST":
        if member.role != M or programme.eligibility == Eligibility.OPEN:
            log(request, "org_upload_denied", role=member.role)
            return render(request, "programmes/forbidden.html", ctx, status=403)
        ctx["upload"] = _upload(request, member, programme, t, fmt)
    ledger = L.Ledger(programme)
    per_worker = defaultdict(list)
    for d in ledger.days:
        per_worker[d.worker_id].append(d)
    open_programme = programme.eligibility == Eligibility.OPEN
    listed = list(EligibleWorker.objects.filter(programme=programme).select_related("worker__worker_profile").order_by("pseudonym"))
    from placements.services import REVIEWING_ROLES, enabled as placements_enabled
    show_qualification = placements_enabled() and member.role in REVIEWING_ROLES
    rows = []
    for e in listed:
        mine = per_worker.get(e.worker_id, []) if e.worker_id else []
        rows.append({"label": worker_label(programme, t, fmt, e, e.worker), "days": fmt.n(len(mine)),
                     "qualification_url": reverse("programmes:qualification", args=[e.pk])
                     if show_qualification and e.worker_id and not e.via_task else "",
                     "verified": fmt.n(sum(1 for d in mine if d.kind == L.VERIFIED)),
                     "businesses": fmt.n(len({d.business_id for d in mine})),
                     "last": fmt.date(max(d.work_date for d in mine)) if mine else "—",
                     "status": t["via_task"] if e.via_task else t["matched"] if e.worker_id else t["not_registered"],
                     "ref": e.reference or "—",
                     "n": len(mine)})
    worked = [r["n"] for r in rows if r["n"]]
    # An open programme has no list: no upload, no list status, no reference.
    ctx.update(rows=rows, can_upload=member.role == M and not open_programme, show_qualification=show_qualification,
               workers_line=t["workers_line_open"] if open_programme
               else t["workers_line"].format(n=fmt.n(sum(1 for e in listed if not e.via_task))),
               distribution=t["distribution"].format(worked=fmt.n(len(worked)), idle=fmt.n(len(rows) - len(worked)),
                                                     min=fmt.n(min(worked, default=0)), max=fmt.n(max(worked, default=0))))
    return render(request, "programmes/workers.html", ctx)


def _upload(request, member, programme, t, fmt):
    upload = request.FILES.get("file")
    if upload is None or upload.size > 2 * 1024 * 1024:
        return {"error": t["upload_error"].format(error="CSV ≤ 2 MB")}
    try:
        content = upload.read().decode("utf-8-sig")
        result = services.import_workers(programme, content, actor=member.user, ip=client_ip(request))
    except (UnicodeDecodeError, ValueError, ImproperlyConfigured) as exc:
        log(request, "org_upload_failed", programme_id=programme.pk)
        return {"error": t["upload_error"].format(error=str(exc) if isinstance(exc, ValueError) else "UTF-8 CSV")}
    s = result.summary
    return {"result": t["upload_result"].format(matched=fmt.n(s["matched"]), unregistered=fmt.n(s["not_registered_yet"]),
                                                already=fmt.n(s["already_listed"])),
            "invalid": t["upload_invalid"].format(rows=", ".join(fmt.n(r) for r in s["invalid_rows"])) if s["invalid_rows"] else "",
            "cleaned": t["upload_cleaned"].format(n=fmt.n(s["cleaned"])) if s["cleaned"] else ""}


# ── 4. سجل الأيام ────────────────────────────────────────────────────────────────

DAY_FILTERS = ("all", "WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED", "AWAITING_ACK", "OPEN_DISPUTE")


def _filtered_days(request, ledger):
    chosen = request.GET.get("filter") if request.GET.get("filter") in DAY_FILTERS else "all"
    result = ledger.days
    if chosen in ("WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED"):
        result = [d for d in result if d.proof_level == chosen]
    elif chosen in ("AWAITING_ACK", "OPEN_DISPUTE"):
        result = [d for d in result if d.kind == L.PENDING and d.pending_reason == chosen]
    week = _parse_date(request.GET.get("week"))
    if week:
        result = [d for d in result if d.week == week]
    business = request.GET.get("business")
    if business and business.isdigit():
        result = [d for d in result if d.business_id == int(business)]
    return chosen, week, business, result


def _parse_date(value):
    try:
        return datetime.date.fromisoformat(value) if value else None
    except ValueError:
        return None


@org_page("days")
def days(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    ledger = L.Ledger(programme)
    month_start = ledger.today.replace(day=1)
    month = L.count([d for d in ledger.days if d.work_date >= month_start])
    chosen, week, business, result = _filtered_days(request, ledger)
    result = list(reversed(result))  # newest first
    pages = max(1, -(-len(result) // DAYS_PER_PAGE))
    try:
        page = min(max(int(request.GET.get("page", 1)), 1), pages)
    except ValueError:
        page = 1
    eligible = _eligible_by_worker(programme)
    wathb_pays = payout.wathb_pays(programme)
    rows = [{"date": fmt.date(d.work_date), "business": d.business_name,
             "worker": worker_label(programme, t, fmt, eligible.get(d.worker_id)), "wage": fmt.money(d.wage),
             "support": _support_cell(t, fmt, programme, d, wathb_pays), "badge": _badge(t, d), "assignment_id": d.assignment_id}
            for d in result[(page - 1) * DAYS_PER_PAGE: page * DAYS_PER_PAGE]]
    from placements import portal as placements_portal
    placements_portal.day_log_extras(ctx, programme, rows)  # the recorded / verified column, placement programmes only
    query = {k: v for k, v in (("filter", chosen if chosen != "all" else ""), ("week", week.isoformat() if week else ""),
                                ("business", business or "")) if v}
    from urllib.parse import urlencode
    ctx.update(
        month_line=t["month_line"].format(total=fmt.n(month.total), verified=fmt.n(month.verified),
                                          other=fmt.n(month.other_proof), pending=fmt.n(month.pending)),
        filters=[{"key": k, "label": t["filters"][k], "current": k == chosen,
                  "url": "?" + urlencode({**{q: v for q, v in query.items() if q != "filter"}, **({"filter": k} if k != "all" else {})})}
                 for k in DAY_FILTERS],
        weeks=[{"value": w.isoformat(), "label": f"{t['week']} {fmt.n(i + 1)} · {fmt.short(w)}", "selected": w == week}
               for i, w in enumerate(ledger.weeks)],
        businesses=[{"value": str(b), "label": n, "selected": str(b) == business}
                    for b, n in sorted(ledger.business_names.items(), key=lambda kv: kv[1])],
        chosen=chosen, rows=rows,
        page_line=t["page_of"].format(n=fmt.n(page), total=fmt.n(pages)),
        prev_url="?" + urlencode({**query, "page": page - 1}) if page > 1 else None,
        next_url="?" + urlencode({**query, "page": page + 1}) if page < pages else None)
    return render(request, "programmes/days.html", ctx)


# ── 5. الكشوف الأسبوعية ──────────────────────────────────────────────────────────

@org_page("statements")
def statements(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    week = _parse_date(request.GET.get("week") or request.POST.get("week"))
    if request.method == "POST":
        if member.role != F:
            log(request, "org_payment_denied", role=member.role)
            return render(request, "programmes/forbidden.html", ctx, status=403)
        business_id = request.POST.get("business", "")
        try:
            L.record_payment(programme, week, int(business_id), request.POST.get("reference", ""), member.user,
                             ip=client_ip(request))
            ctx["saved"] = t["payment_saved"]
        except (L.PaymentError, ValueError, TypeError) as exc:
            ctx["payment_error"] = t["payment_errors"].get(str(exc), t["payment_errors"]["no_line"])
    ledger = L.Ledger(programme)
    if week not in ledger.weeks:
        week = L.current_week(programme, ledger.today)
    lines = ledger.week_lines(week)
    wathb_pays = payout.wathb_pays(programme)
    support = wathb_support.for_programme(programme)
    line_due = ({l.business_id: support.week(week, l.business_id)[0] for l in lines} if support
                else {l.business_id: l.amount_due for l in lines})
    rows = []
    for line in lines:
        rows.append({
            "business": line.business_name, "business_id": line.business_id,
            "verified": fmt.n(line.verified_days), "other": fmt.n(line.other_proof_days), "pending": fmt.n(line.pending_days),
            "adjustment": t["adjustment_of"].format(days=fmt.n(line.adjustment_days)) if line.adjustment_days else "",
            "due": fmt.money(line_due[line.business_id]), "due_raw": line_due[line.business_id],
            "status": t["wathb_status"] if wathb_pays else t["statuses"][line.status],
            "status_key": "WATHB" if wathb_pays else line.status,
            "reference": line.payment.reference if line.payment else "",
            "can_pay": member.role == F and payout.payer_is_institution(programme) and line.frozen is None
            and line.amount_due > 0,
            "title": t["record_payment_title"].format(business=line.business_name, n=fmt.n(L.week_number(programme, week))),
            "amount_line": t["payment_amount"].format(amount=fmt.money(line.amount_due)),
        })
    due = sum(line_due.values())
    paid = sum(l.payment.amount for l in lines if l.payment)
    if support:  # Wathb pays day by day: what fund.daily owes and paid for the week (wathb_support)
        due, paid = support.week(week)
    adjustments = sum(l.adjustment_amount for l in lines)
    ctx.update(
        week=week.isoformat(),
        weeks=[{"value": w.isoformat(), "label": f"{t['week']} {fmt.n(i + 1)}", "sub": fmt.short(w), "current": w == week}
               for i, w in enumerate(ledger.weeks)],
        week_period=fmt.period(week, week + datetime.timedelta(days=6)),
        totals=t["week_totals"].format(due=fmt.money(due), paid=fmt.money(paid), awaiting=fmt.money(due - paid)),
        rows=rows,
        total={"verified": fmt.n(sum(l.verified_days for l in lines)), "other": fmt.n(sum(l.other_proof_days for l in lines)),
               "pending": fmt.n(sum(l.pending_days for l in lines)), "due": fmt.money(due)},
        adjustments=fmt.money(adjustments) if adjustments else "",
        unplaced=t["unplaced"].format(n=fmt.n(sum(n for _, n in ledger.unplaced))) if ledger.unplaced else "",
        is_finance=member.role == F,
        payments_file=member.role == F and payout.payer_is_institution(programme)
        and any(l.amount_due > 0 and l.payment is None for l in lines),
        unmatched=_unmatched(t, fmt, reconciliation.for_institution(programme, week)),
        wathb_note=t["wathb_statement_note"] if wathb_pays else "",
        statements_note=payer_text(t, programme, "statements_note", t["statements_note"]))
    return render(request, "programmes/statements.html", ctx)


# ── «رصيد البرنامج» («وَثْب يدفع عنكم» only) ─────────────────────────────────────

def _last4(reference):
    return f"••••{reference[-4:]}" if reference else ""


def _balance_rows(programme):
    """(transfers in, payments to businesses, returns and moves): entries newest first, voided ones marked."""
    from fund.models import DailyPayment
    from programmes.models import MoneyKind, ProgrammeMoney
    entries = list(ProgrammeMoney.objects.filter(programme=programme).select_related("counterpart__programme")
                   .order_by("-on_date", "-recorded_at"))
    incoming = [e for e in entries if e.kind in (MoneyKind.INCOMING, MoneyKind.CARRY_IN)]
    out = [e for e in entries if e.kind in (MoneyKind.RETURN, MoneyKind.CARRY_OUT)]
    payments = list(DailyPayment.objects.filter(programme=programme).select_related("business")
                    .order_by("-work_date", "business__legal_name"))
    return incoming, payments, out


@org_page("balance")
def balance(request, member, programme, ctx):
    from programmes import wathb
    t, fmt = ctx["t"], ctx["fmt"]
    b_t = t["balance"]
    if not payout.wathb_pays(programme):
        ctx.update(not_this=b_t["not_this_programme"])
        return render(request, "programmes/balance.html", ctx)
    b = wathb.balance(programme)
    incoming, payments, out = _balance_rows(programme)

    def entry(e):
        label = b_t["kinds"][e.kind]  # in the member's language
        if e.counterpart_id:
            label = f"{label}: {e.counterpart.programme.name}"
        return {"date": fmt.date(e.on_date), "amount": fmt.money(e.amount), "reference": _last4(e.reference),
                "kind": label, "voided": b_t["voided"] if e.voided_at else ""}

    summary = [(b_t["budget"], fmt.money(b["budget"])), (b_t["incoming"], fmt.money(b["incoming"])),
               (b_t["paid"], fmt.money(b["paid"]))]
    if b["held_for_disputes"]:
        summary.append((b_t["held_for_disputes"], fmt.money(b["held_for_disputes"])))
    if b["reserved_weeks"]:
        summary.append((b_t["reserved_weeks"], fmt.money(b["reserved_weeks"])))
    summary.append((b_t["returned"], fmt.money(b["returned"])))
    if b["carried_out"]:
        summary.append((b_t["carried_out"], fmt.money(b["carried_out"])))
    summary.append((b_t["held"], fmt.money(b["held"])))
    if b["kept_for_next"]:
        summary.append((b_t["kept"], fmt.money(b["kept_for_next"])))
    notes = []
    if b["cancelled_on"]:
        notes.append(b_t["cancelled"].format(date=fmt.date(b["cancelled_on"])))
    elif b["funded_on"] is None:
        notes.append(b_t["not_funded"].format(budget=fmt.money(b["budget"]), incoming=fmt.money(b["incoming"])))
    else:
        notes.append(b_t["funded_on"].format(date=fmt.date(b["funded_on"])))
    if not b["kept_for_next"] and b["returnable"] > 0 and (b["cancelled_on"] or ctx["programme"].has_ended):
        notes.append(b_t["deadline"].format(date=fmt.date(b["return_deadline"])))
    ctx.update(summary=summary, notes=notes, fee=b_t["fee"],
               transfers=[entry(e) for e in incoming], returns=[entry(e) for e in out],
               payments=[{"date": fmt.date(p.work_date), "business": p.business.legal_name,
                          "workers": fmt.n(p.confirmed_workers), "amount": fmt.money(p.amount),
                          "reference": _last4(p.reference), "status": b_t["statuses"][p.business_status]}
                         for p in payments])
    return render(request, "programmes/balance.html", ctx)


@org_page("balance")
def balance_csv(request, member, programme, ctx):
    """The same as CSV (csv_safe): transfers in, payments (references' last 4 only, no wallets, no workers), returns
    and moves."""
    if not payout.wathb_pays(programme):
        return render(request, "programmes/forbidden.html", ctx, status=404)
    incoming, payments, out = _balance_rows(programme)
    rows = [[e.kind.lower(), e.on_date.isoformat(), "", "", payout.shekels(e.amount), _last4(e.reference),
             "voided" if e.voided_at else "", e.counterpart.programme.name if e.counterpart_id else ""]
            for e in incoming]
    rows += [["payment", p.work_date.isoformat(), p.business.legal_name, p.confirmed_workers, payout.shekels(p.amount),
              _last4(p.reference), p.business_status.lower(), ""] for p in payments]
    rows += [[e.kind.lower(), e.on_date.isoformat(), "", "", payout.shekels(e.amount), _last4(e.reference),
              "voided" if e.voided_at else "", e.counterpart.programme.name if e.counterpart_id else ""] for e in out]
    return _csv_response(request, member, programme, "balance",
                         ["kind", "date", "business", "workers", "amount_ils", "reference", "status", "programme"],
                         rows)


def _unmatched(t, fmt, rec):
    """«ما لم يتطابق» for this programme's week (reporting.reconciliation.for_institution)."""
    days = fmt.n(rec["support_days"])
    rows = [t["unmatched_unconfirmed"].format(business=i["business"]["name"], amount=fmt.money(i["amount"]), days=days)
            for i in rec["unconfirmed"]]
    rows += [t["unmatched_not_received"].format(business=i["business"]["name"], amount=fmt.money(i["amount"]))
             for i in rec["not_received"]]
    if rec["days_held_by_dispute"]:
        rows.append(t["unmatched_held"].format(n=fmt.n(rec["days_held_by_dispute"])))
    return rows


@org_page("statements")
def statement_reconciliation_csv(request, member, programme, ctx):
    """The same «ما لم يتطابق» as CSV: this programme only, no worker data."""
    ledger = L.Ledger(programme)
    week = _parse_date(request.GET.get("week"))
    if week not in ledger.weeks:
        week = L.current_week(programme, ledger.today)
    rec = reconciliation.for_institution(programme, week)
    rows = [[section, i["business"]["id"], i["business"]["name"], i["date"], payout.shekels(i["amount"]), i["status"],
             i["waiting_hours"], i["reference"], ""]
            for section, key in (("unconfirmed", "unconfirmed"), ("not_received", "not_received")) for i in rec[key]]
    if rec["days_held_by_dispute"]:
        rows.append(["days_held_by_dispute", "", "", rec["week_start"], "", "", "", "", rec["days_held_by_dispute"]])
    return _csv_response(request, member, programme, f"unmatched-{rec['week_start']}",
                         ["section", "business_id", "business", "week_start", "amount_ils", "status", "waiting_hours",
                          "reference", "count"], rows)


@org_page("statements")
def statement_payments_csv(request, member, programme, ctx):
    """FINANCE only: the week's unpaid lines for a bulk transfer (programmes.payout). A business's support wallet
    appears only where it consented for this programme."""
    if member.role != F or not payout.payer_is_institution(programme):
        log(request, "org_payments_file_denied", role=member.role)
        return render(request, "programmes/forbidden.html", ctx, status=403)
    ledger = L.Ledger(programme)
    week = _parse_date(request.GET.get("week"))
    if week not in ledger.weeks:
        week = L.current_week(programme, ledger.today)
    rows = payout.statement_rows(programme, week)
    return _csv_response(request, member, programme, f"payments-{week.isoformat()}", payout.STATEMENT_HEADER, rows)


# ── 6. التقارير ──────────────────────────────────────────────────────────────────

def _months(programme, today):
    months, current = [], programme.start_date.replace(day=1)
    last = min(programme.end_date, max(today, programme.start_date)).replace(day=1)
    while current <= last:
        months.append(current)
        current = (current + datetime.timedelta(days=32)).replace(day=1)
    return months


def _report(programme, ledger, month=None, support=None):
    """Numbers for one month (by work date) or, with month=None, the whole programme. When Wathb pays, the support
    money comes from fund.daily by the month of the work date (wathb_support); pass `support` to reuse one."""
    from disputes.models import Dispute, DisputeStatus
    if month is not None:
        nxt = (month + datetime.timedelta(days=32)).replace(day=1)
        chosen = [d for d in ledger.days if month <= d.work_date < nxt]
        lines = [l for l in ledger.lines.values() if month <= l.week < nxt]  # a week counts in the month it starts
    else:
        chosen, lines = ledger.days, list(ledger.lines.values())
    c = L.count(chosen)
    disputes = Dispute.objects.filter(assignment_id__in=[d.assignment_id for d in chosen],
                                      status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW]).count()
    support_due = sum(l.amount_due for l in lines)
    support_paid = sum(l.payment.amount for l in lines if l.payment)
    budget_used, budget_percent = ledger.budget_used, ledger.budget_percent
    support = support or wathb_support.for_programme(programme)
    if support is not None:
        support_due, support_paid = support.month(month) if month is not None else (support.due(), support.paid())
        budget_used, budget_percent = support.due(), support.budget_percent
    return {"recorded": c.total, "verified": c.verified, "other": c.other_proof, "pending": c.pending,
            "workers": len({d.worker_id for d in chosen}), "businesses": len({d.business_id for d in chosen}),
            "wages": c.wages_paid, "support_due": support_due, "support_paid": support_paid, "disputes": disputes,
            "budget_used": budget_used, "budget_percent": budget_percent}


def _report_rows(t, fmt, r, lang):
    pct = f"{fmt.n(r['budget_percent'])}٪" if lang == "ar" else f"{r['budget_percent']}%"
    return [(t["r_recorded"], fmt.n(r["recorded"])), (t["r_verified"], fmt.n(r["verified"])),
            (t["r_other"], fmt.n(r["other"])), (t["r_pending"], fmt.n(r["pending"])),
            (t["r_workers"], fmt.n(r["workers"])), (t["r_businesses"], fmt.n(r["businesses"])),
            (t["r_wages"], fmt.money(r["wages"])), (t["r_support_due"], fmt.money(r["support_due"])),
            (t["r_support_paid"], fmt.money(r["support_paid"])), (t["r_disputes"], fmt.n(r["disputes"])),
            (t["r_budget"], f"{fmt.money(r['budget_used'])} ({pct})")]


def _latest_month_with_days(ledger, months):
    latest = max((d.work_date for d in ledger.days), default=None)
    latest = latest.replace(day=1) if latest else None
    return latest if latest in months else (months[-1] if months else None)


def _chosen_month(request, months, ledger):
    """The month asked for, else the latest month that has days in the programme (not the current month)."""
    wanted = _parse_date(request.GET.get("month"))
    return wanted if wanted in months else _latest_month_with_days(ledger, months)


@org_page("reports")
def reports(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    ledger = L.Ledger(programme)
    months = _months(programme, ledger.today)
    month = _chosen_month(request, months, ledger)
    support = wathb_support.for_programme(programme)
    ctx.update(
        months=[{"value": m.isoformat(), "label": f"{MONTHS[ctx['lang']][m.month - 1]} {fmt.n(m.year)}", "current": m == month}
                for m in months],
        month=month.isoformat() if month else "",
        month_rows=_report_rows(t, fmt, _report(programme, ledger, month, support), ctx["lang"]) + _placement_report_rows(t, fmt, programme, month) if month else [],
        final_rows=_report_rows(t, fmt, _report(programme, ledger, None, support), ctx["lang"]) + _placement_report_rows(t, fmt, programme, None) if programme.has_ended else None)
    return render(request, "programmes/reports.html", ctx)


def _placement_report_rows(t, fmt, programme, month):
    """Section 12: the placement rows of a report; nothing for an ordinary programme or while PLACEMENTS_ENABLED is off."""
    from placements import reporting
    return reporting.report_rows(t, fmt, programme, month) if reporting.portal_on(programme) else []


def _csv_response(request, member, programme, kind, header, rows):
    out = io.StringIO()
    csv_safe.write(out, header, rows)  # names and notes never run as formulas; wallets keep their digits
    log(request, "org_download", kind=kind, programme_id=programme.pk,
        filters={k: v[:50] for k, v in request.GET.items() if k in LOGGED_FILTERS and v})
    response = HttpResponse("﻿" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="wathb-programme-{programme.pk}-{kind}.csv"'
    return response


@org_page("reports")
def report_summary_csv(request, member, programme, ctx):
    ledger = L.Ledger(programme)
    months = _months(programme, ledger.today)
    month = _chosen_month(request, months, ledger) if request.GET.get("month") else None
    r = _report(programme, ledger, month)
    rows = [("programme", programme.name), ("institution", programme.institution.name),
            ("period", f"{programme.start_date}..{programme.end_date}"), ("month", month.isoformat() if month else "all"),
            ("work_days_recorded", r["recorded"]), ("verified_days", r["verified"]), ("other_proof_days", r["other"]),
            ("pending_days", r["pending"]), ("workers_worked", r["workers"]), ("businesses_with_work", r["businesses"]),
            ("wages_paid_agorot", r["wages"]), ("support_due_agorot", r["support_due"]),
            ("support_paid_agorot", r["support_paid"]), ("open_disputes", r["disputes"]),
            ("budget_agorot", programme.support_budget), ("budget_used_agorot", r["budget_used"]),
            ("budget_used_percent", r["budget_percent"])]
    from placements import reporting
    if reporting.portal_on(programme):
        rows += reporting.report_csv_rows(programme, month)
    return _csv_response(request, member, programme, "summary", ["metric", "value"], rows)


@org_page("reports")
def report_days_csv(request, member, programme, ctx):
    t = text("en")
    ledger = L.Ledger(programme)
    eligible = _eligible_by_worker(programme)
    fmt = Fmt("en")
    rows = []
    wathb_pays = payout.wathb_pays(programme)
    for d in ledger.days:
        if wathb_pays:  # every day fund.daily accepts carries the share Wathb paid
            support = wathb_support.day_support(programme, d) or ""
        else:
            support = programme.support_rate if d.kind == L.VERIFIED else ("institution_decision" if d.kind == L.OTHER_PROOF else "")
        rows.append((d.work_date.isoformat(), L.week_number(programme, d.week), d.business_name,
                     worker_label(programme, t, fmt, eligible.get(d.worker_id)), d.wage, support, d.kind,
                     d.proof_level or d.pending_reason))
    return _csv_response(request, member, programme, "days",
                         ["work_date", "week", "business", "worker", "wage_agorot", "support_agorot", "day_type", "proof"], rows)


@org_page("reports")
def report_print(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    ledger = L.Ledger(programme)
    months = _months(programme, ledger.today)
    month = _chosen_month(request, months, ledger)
    final = programme.has_ended and request.GET.get("final")
    log(request, "org_download", kind="print", programme_id=programme.pk, month=month.isoformat() if month else None)
    ctx.update(title=t["final_report"] if final else f"{t['monthly_report']} · {MONTHS[ctx['lang']][month.month - 1]} {fmt.n(month.year)}" if month else t["monthly_report"],
               rows=_report_rows(t, fmt, _report(programme, ledger, None if final else month), ctx["lang"])
               + _placement_report_rows(t, fmt, programme, None if final else month))
    return render(request, "programmes/print.html", ctx)


# ── 7. إعدادات البرنامج ──────────────────────────────────────────────────────────

def _placement_rows(t, fmt, p):
    """The kind, and a placement programme's settings, read-only (docs/PLACEMENTS.md, section 5). Nothing while
    PLACEMENTS_ENABLED is off and the programme is an ordinary one."""
    from placements.services import enabled as placements_enabled
    if not (placements_enabled() or p.is_placement):
        return []
    rows = [(t["f_kind"], t["kinds"][p.kind])]
    if p.is_placement:
        rows += [(t["f_pay_period"], t["pay_periods"][p.pay_period]),
                 (t["f_pay_grace_days"], fmt.n(p.pay_grace_days)),
                 (t["f_absence_threshold_days"], fmt.n(p.absence_threshold_days)),
                 (t["f_daily_hours_cap"], fmt.n(p.daily_hours_cap) if p.daily_hours_cap else t["no_cap"]),
                 (t["f_weekly_hours_cap"], fmt.n(p.weekly_hours_cap) if p.weekly_hours_cap else t["no_cap"]),
                 (t["f_retention_months"], fmt.n(p.retention_months))]
    return rows


@org_page("settings")
def settings_page(request, member, programme, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    p = programme
    sees, does = payer_text(t, p, "role_sees", {}), payer_text(t, p, "role_does", {})
    ctx.update(
        fields=[(t["f_institution"], p.institution.name), (t["f_name"], p.name), (t["f_donor"], p.donor or "—"),
                (t["f_region"], p.region or "—"), (t["f_period"], ctx["period"]),
                (t["f_reference_wage"], fmt.money(p.reference_daily_wage)), (t["f_share"], fmt.money(p.support_per_day)),
                (t["f_cap"], fmt.money(p.support_cap_per_day)), (t["f_budget"], fmt.money(p.support_budget)),
                (t["f_weekly_cap"], fmt.n(p.weekly_days_cap_per_business) if p.weekly_days_cap_per_business else t["no_cap"]),
                (t["f_method"], p.share_payment_method), (t["f_visibility"], t["visibility"][p.worker_visibility])]
               + _placement_rows(t, fmt, p),
        users=[{"name": m.display_name, "email": m.user.email, "role": t["roles"][m.role],
                "sees": sees.get(m.role, t["role_sees"][m.role]), "does": does.get(m.role, t["role_does"][m.role])}
               for m in p.institution.members.select_related("user").filter(user__is_active=True).order_by("role", "display_name")],
        agreements=[(t["mou"], p.mou_signed), (t["dsa"], p.data_sharing_signed)],
        cannot=t["cannot"][:-1] + [payer_text(t, p, "cannot", t["cannot"][-1])])
    return render(request, "programmes/settings.html", ctx)
