"""The donor portal (/donor/) and the public fund page (/fund/, /fund/thanks/): plain Django templates, English by
default with an Arabic (RTL) toggle, local fonts, no CDN, minimal JS. The portal installs on an iPhone home screen
(manifest + apple-touch-icon, display standalone, no service worker) and is never indexed."""
import json
import time
from functools import wraps
from pathlib import Path

from django.db.models import Sum
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from fund import donor as D
from fund import services
from fund.i18n import text
from fund.models import Campaign, CampaignStatus, Donation, Donor, TransferBatch
from observers.audit import client_ip
from yawmiyati.money import format_money, to_arabic_indic

ASSETS = Path(__file__).resolve().parent / "assets"
MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def lang_of(request):
    wanted = request.GET.get("lang")
    if wanted in ("en", "ar"):
        request.session["fund_lang"] = wanted
        return wanted
    return request.session.get("fund_lang", "en")


class Fmt:
    def __init__(self, lang):
        self.lang = lang

    def money(self, agorot):
        if self.lang == "ar":
            return format_money(agorot)
        major, minor = divmod(int(agorot), 100)
        return f"₪{major:,}" if minor == 0 else f"₪{major:,}.{minor:02d}"

    def n(self, value):
        return to_arabic_indic(value) if self.lang == "ar" else f"{value:,}" if isinstance(value, int) else str(value)

    def date(self, day):
        if day is None:
            return ""
        if self.lang == "ar":
            from programmes.views import Fmt as OrgFmt
            return OrgFmt("ar").date(day)
        return f"{day.day} {MONTHS_EN[day.month - 1]} {day.year}"


def _ctx(request, lang, **extra):
    t = text(lang)
    return {"t": t, "lang": lang, "dir": t["dir"], "fmt": Fmt(lang), "path": request.path, **extra}


def _audit(request, action, **details):
    services.audit(None, action, "Donor", details.pop("donor_id", ""), ip=client_ip(request), **details)


def _noindex(response):
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def signed_in_donor(request):
    donor_id = request.session.get("donor_id")
    started = request.session.get("donor_login_at", 0)
    if not donor_id or time.time() - started > D.SESSION_SECONDS:
        return None
    return Donor.objects.filter(pk=donor_id).first()


def donor_page(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        donor = signed_in_donor(request)
        if donor is None:
            return redirect("fund-donor:login")
        return _noindex(view(request, donor, lang_of(request), *args, **kwargs))
    return wrapper


def display_card(card, fmt, t):
    """The donation card with every number and date as text for the language."""
    labels = {"chuffed": t["tl_chuffed"], "transit": t["tl_transit"], "fund": t["tl_fund"], "wages": t["tl_wages"],
              "used": t["tl_used"]}
    steps = []
    for key, done, day in card["timeline"]:
        detail = ""
        if key == "chuffed":
            detail = fmt.date(day)
        elif key == "fund" and done:
            detail = f"{fmt.date(day)}{t['sep']}{fmt.money(card['ils_received'] or 0)}"
        elif key == "wages" and done:
            detail = f"{fmt.money(card['used'])}{t['sep']}{fmt.n(card['days_funded'])} {t['days_funded'].lower()}"
        steps.append({"label": labels[key], "done": done, "detail": detail})
    return {**card, "date": fmt.date(card["date"]), "timeline": steps,
            "credited_text": fmt.money(card["credited"]), "used_text": fmt.money(card["used"]),
            "days_text": fmt.n(card["days_funded"]),
            "weeks": [{"start": fmt.date(w["start"]), "amount": fmt.money(w["amount"]), "days": fmt.n(w["days"])}
                      for w in card["weeks"]]}


def display_panel(panel, fmt):
    return {**panel, "received": fmt.money(panel["received"]), "fees": fmt.money(panel["fees"]),
            "fee_percent": fmt.n(panel["fee_percent"]), "paid": fmt.money(panel["paid"]),
            "reserved": fmt.money(panel["reserved"]), "days_total": fmt.n(panel["days_total"]),
            "workers_total": fmt.n(panel["workers_total"]),
            "categories": [{**c, "balance": fmt.money(c["balance"]), "days": fmt.n(c["days"]),
                            "workers": fmt.n(c["workers"])} for c in panel["categories"]]}


# ── portal ──────────────────────────────────────────────────────────────────────

def login_view(request):
    lang = lang_of(request)
    ctx = _ctx(request, lang, error=None, email="")
    if request.method == "POST":
        email = (request.POST.get("email") or "").strip().lower()
        code = (request.POST.get("code") or "").strip()
        ip = client_ip(request)
        ctx["email"] = email
        if D.recent_failures(email, ip) >= D.LOGIN_MAX_FAILURES:
            _audit(request, "donor_login_blocked", email=email)
            ctx["error"] = ctx["t"]["login_locked"]
            return _noindex(render(request, "fund/donor_login.html", ctx, status=429))
        donor = D.authenticate(email, code)
        if donor is None:
            _audit(request, "donor_login_failed", email=email)
            ctx["error"] = ctx["t"]["login_failed"]
            return _noindex(render(request, "fund/donor_login.html", ctx, status=401))
        request.session.cycle_key()
        request.session["donor_id"] = donor.pk
        request.session["donor_login_at"] = time.time()
        request.session["fund_lang"] = lang
        request.session.set_expiry(D.SESSION_SECONDS)
        _audit(request, "donor_login", donor_id=donor.pk)
        if any(not d.category for d in D.donor_donations(donor)):
            return redirect("fund-donor:choose")
        return redirect("fund-donor:portal")
    if signed_in_donor(request):
        return redirect("fund-donor:portal")
    return _noindex(render(request, "fund/donor_login.html", ctx))


@require_POST
def logout_view(request):
    for key in ("donor_id", "donor_login_at"):
        request.session.pop(key, None)
    return redirect("fund-donor:login")


@donor_page
def portal_view(request, donor, lang):
    uses = D.load_uses()
    names = D.business_names(lang)
    fmt, t = Fmt(lang), text(lang)
    donations = [display_card(D.donation_card(d, uses, lang, names), fmt, t) for d in D.donor_donations(donor)]
    last4 = {d.pk: d.reference_last4 for d in D.donor_donations(donor)}
    for card in donations:
        card["reference"] = f"…{last4.get(card['id']) or '----'}"
    return render(request, "fund/donor_portal.html", _ctx(request, lang, donations=donations,
                                                          panel=display_panel(D.fund_panel(lang), fmt),
                                                          donor_name=donor.first_name))


@donor_page
def choose_view(request, donor, lang):
    uses = D.load_uses()
    donations = D.donor_donations(donor)
    error = None
    if request.method == "POST":
        donation = next((d for d in donations if str(d.pk) == request.POST.get("donation")), None)
        if donation is None:
            raise Http404
        try:
            D.choose_category(donation, request.POST.get("category") or "", uses)
            _audit(request, "donor_category_chosen", donor_id=donor.pk, donation_id=donation.pk,
                   category=donation.category)
            remaining = [d for d in D.donor_donations(donor) if not d.category]
            return redirect("fund-donor:choose" if remaining else "fund-donor:portal")
        except services.FundError as exc:
            error = text(lang)["locked"] if str(exc) in ("already_used", "pool_below_zero") else str(exc)
    wanted = request.GET.get("donation")
    rows = [d for d in donations if (str(d.pk) == wanted if wanted else not d.category) and D.can_change(d, uses)]
    if not rows and not error:
        return redirect("fund-donor:portal")
    options = [(c, D.category_label(c, lang)) for c in D.choosable_categories()]
    fmt = Fmt(lang)
    return render(request, "fund/donor_choose.html", _ctx(
        request, lang, rows=[{"id": d.pk, "amount": services.minor_display(d.amount, d.currency),
                              "date": fmt.date(d.donated_at.date()), "category": d.category} for d in rows],
        options=options, most_needed=D.MOST_NEEDED, error=error))


def manifest_view(request):
    data = {"name": "Wathb Fund — Donor portal", "short_name": "Wathb Fund", "start_url": "/donor/",
            "scope": "/donor/", "display": "standalone", "background_color": "#F5F6F4", "theme_color": "#006D6B",
            "icons": [{"src": "/donor/assets/icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "/donor/assets/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"}]}
    return _noindex(HttpResponse(json.dumps(data), content_type="application/manifest+json"))


def asset_view(request, name):
    path = (ASSETS / name).resolve()
    if path.parent != ASSETS or path.suffix != ".png" or not path.is_file():
        raise Http404
    response = FileResponse(path.open("rb"), content_type="image/png")
    response["Cache-Control"] = "public, max-age=604800"
    return response


# ── public ──────────────────────────────────────────────────────────────────────

def fund_page(request):
    lang = lang_of(request)
    panel = D.fund_panel(lang)
    campaign = Campaign.objects.filter(status=CampaignStatus.LIVE).order_by("-created_at").first()
    fmt = Fmt(lang)
    return render(request, "fund/public.html", _ctx(
        request, lang, panel=display_panel(panel, fmt), campaign=campaign,
        campaign_title=(campaign.title_ar if lang == "ar" else campaign.title_en) if campaign else ""))


def thanks_page(request):
    lang = lang_of(request)
    return render(request, "fund/thanks.html", _ctx(request, lang))
