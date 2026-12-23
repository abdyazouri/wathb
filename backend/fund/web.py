"""The donor portal (/donor/), the fund's only donor-facing page (its public face is the Chuffed campaign): sign in,
choose a category, then the running programmes and the donor's impact. Plain Django templates, English by default
with an Arabic (RTL) toggle, local fonts, no CDN, no JS. Installs on an iPhone home screen (manifest +
apple-touch-icon, display standalone, no service worker) and is never indexed."""
import json
import time
from functools import wraps
from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from fund import donor as D
from fund import services
from fund.i18n import text
from fund.models import Donor
from observers.audit import client_ip
from yawmiyati.money import SHEKEL_SIGN, format_amount, format_money, to_arabic_indic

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
        """Arabic as the apps write it (format_money); English «₪1,234» / «₪1,234.50», the sign first."""
        if self.lang == "ar":
            return format_money(agorot)
        return format_amount(agorot, SHEKEL_SIGN, before=True, grouping=True)

    def n(self, value):
        return to_arabic_indic(value) if self.lang == "ar" else f"{value:,}" if isinstance(value, int) else str(value)

    def days(self, value):
        """Funded work days as a number: «١», «١٫٥» (whole numbers without a decimal)."""
        return services.days_number_ar(value) if self.lang == "ar" else services.days_number_en(value)

    def work_days(self, value):
        """In a sentence: «يوم عمل واحد»، «يوما عمل»، «٣ أيام عمل»; "1 work day", "1.5 work days"."""
        return services.work_days_ar(value) if self.lang == "ar" else services.work_days_en(value)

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
        if donor is None:  # the sign-in keeps the language asked for (the home page's links carry ?lang=)
            lang = lang_of(request)
            return redirect(f"{reverse('fund-donor:login')}?lang={lang}" if request.GET.get("lang") in ("ar", "en")
                            else reverse("fund-donor:login"))
        return _noindex(view(request, donor, lang_of(request), *args, **kwargs))
    return wrapper


def display_card(card, fmt, t):
    """The donation card with every number and date as text for the language."""
    labels = {"chuffed": t["tl_chuffed"], "transit": t["tl_transit"], "fund": t["tl_fund"], "wages": t["tl_wages"],
              "used": t["tl_used"], "direct": t["tl_direct"]}
    steps = []
    for key, done, day in card["timeline"]:
        detail = ""
        if key == "chuffed":
            detail = fmt.date(day)
        elif key in ("fund", "direct") and done:
            detail = f"{fmt.date(day)}{t['sep']}{fmt.money(card['ils_received'] or 0)}"
            if key == "fund" and card.get("broker_fee"):
                detail += f" {t['after_broker_fee'].format(fee=fmt.money(card['broker_fee']))}"
        elif key == "wages" and done:
            detail = f"{fmt.money(card['used'])}{t['sep']}{fmt.work_days(card['days_funded'])}"
        steps.append({"label": labels[key], "done": done, "detail": detail})
    return {**card, "date": fmt.date(card["date"]), "timeline": steps,
            "campaign": card["campaign"] or t["direct_donation"],
            "credited_text": fmt.money(card["credited"]), "used_text": fmt.money(card["used"]),
            "days_text": fmt.days(card["days_funded"]),
            "weeks": [{"start": fmt.date(w["start"]), "amount": fmt.money(w["amount"]), "days": fmt.days(w["days"])}
                      for w in card["weeks"]]}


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
    running = [{**r, "last_week": fmt.date(r["last_week"]) if r["last_week"] else ""}
               for r in D.running_programmes(donor, lang)]
    return render(request, "fund/donor_portal.html", _ctx(request, lang, donations=donations, running=running,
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
            t = text(lang)
            error = {"already_used": t["locked"], "pool_below_zero": t["locked"],
                     "unknown_category": t["err_unknown_category"],
                     "no_programme": t["err_no_programme"]}.get(str(exc), t["err_generic"])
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
