"""Creating and editing a campaign in the admin web panel, through fund.campaigns (the admin API's own rules).

- The target is typed and shown in whole currency units (2500, 2500.5) and kept in minor units, exactly (adminweb.forms
  units_to_minor / minor_to_units), with the currency's own places (none for JPY).
- Once the campaign has a donation, the currency and the Chuffed campaign id are shown read-only, each with one line
  saying why. A Chuffed id another campaign has is refused.
- Before a save that would leave this campaign as one of two or more LIVE campaigns with no Chuffed id, the page
  warns that the webhook could then bind none of them and donations would be refused, and asks to save anyway.
- One message per bad field, what was typed kept; a stale form changes nothing. No delete: a campaign is closed
  through its status on the list.
"""
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from adminweb.confirm import ask, confirmed, done
from adminweb.forms import FieldErrors, date_value, minor_to_units, units_to_minor, version
from adminweb.i18n import choice
from adminweb.views import panel_page
from fund import campaigns as svc
from fund.models import Campaign, CampaignKind
from fund.services import places

FIELDS = ("title_ar", "title_en", "kind", "currency", "display_target", "start_date", "end_date", "chuffed_url",
          "chuffed_campaign_id")
CONTROL = ("csrfmiddlewaretoken", "action", "confirm", "token")


def form_values(campaign):
    return {"title_ar": campaign.title_ar, "title_en": campaign.title_en, "kind": campaign.kind,
            "currency": campaign.currency,
            "display_target": minor_to_units(campaign.display_target, places(campaign.currency)),
            "start_date": campaign.start_date.isoformat() if campaign.start_date else "",
            "end_date": campaign.end_date.isoformat() if campaign.end_date else "",
            "chuffed_url": campaign.chuffed_url, "chuffed_campaign_id": campaign.chuffed_campaign_id}


def stamp(campaign):
    return version(form_values(campaign) | {"status": campaign.status})


def parse(post, t, locked=(), current=None):
    """{field: value} for fund.campaigns and FieldErrors, one per field."""
    msg, errors, values = t["field_errors"], FieldErrors(), {}
    for f in ("title_ar", "title_en"):
        values[f] = post.get(f, "").strip()
        if not values[f]:
            errors.add(f, msg["required"])
        elif len(values[f]) > 200:
            errors.add(f, t["too_long"].format(n=200))
    values["kind"] = post.get("kind", "")
    if values["kind"] not in CampaignKind.values:
        errors.add("kind", msg["choice"])
    currency = current.currency if "currency" in locked else post.get("currency", "").strip().upper()
    if "currency" not in locked:
        values["currency"] = currency
        if len(currency) != 3 or not currency.isalpha():
            errors.add("currency", t["campaign_currency_format"])
    try:
        values["display_target"] = units_to_minor(post.get("display_target"), places(currency)) or 0
    except ValueError:
        errors.add("display_target", t["campaign_target_format"].format(currency=currency or "—"))
    for f in ("start_date", "end_date"):
        try:
            values[f] = date_value(post.get(f))
        except ValueError:
            errors.add(f, msg["date"])
    values["chuffed_url"] = post.get("chuffed_url", "").strip()
    if "chuffed_campaign_id" not in locked:
        values["chuffed_campaign_id"] = post.get("chuffed_campaign_id", "").strip()[:64]
    return values, errors


def _shared_errors(t, exc, errors):
    """fund.campaigns' refusals, one per field, in the panel's language."""
    if exc.code != "invalid":
        errors.add("__all__", t["campaign_errors"].get(exc.code, exc.detail) if t["dir"] == "ltr" else exc.detail)
        return
    for field, messages in exc.errors.items():
        code = exc.codes.get(field)
        if code:
            errors.add(field, t["campaign_field_errors"][code])
        else:
            own = " ".join(str(m) for m in messages)
            errors.add(field if field in FIELDS else "__all__",
                       t["campaign_model_errors"].get(field, own) if t["dir"] == "ltr" else own)


def _fields(ctx, values, errors, locked=()):
    t = ctx["t"]
    out = []
    for f in FIELDS:
        value = values.get(f, "")
        shown = choice(t, CampaignKind, value) if f == "kind" and f in locked else value
        out.append({"name": f, "label": t["campaign_labels"][f], "value": "" if value is None else value,
                    "shown": shown, "error": errors.get(f), "locked": f in locked,
                    "why": t["campaign_locks"].get(f, "") if f in locked else "",
                    "help": t["campaign_help"].get(f, ""),
                    "kind": ("select" if f == "kind" else "date" if f.endswith("_date") else
                             "money" if f == "display_target" else "text"),
                    "options": [(v, choice(t, CampaignKind, v)) for v in CampaignKind.values] if f == "kind" else []})
    return out


def _render(request, ctx, status=200):
    from adminweb.fund import _ctx
    return render(request, "adminweb/campaign_form.html", _ctx(ctx, "campaigns"), status=status)


def _warning_ask(request, t, what, posted):
    return {"action": "save", "token": ask(request, what), "button": t["campaign_save_anyway"],
            "question": t["campaign_two_unbound"], "fields": posted}


@panel_page("fund_campaign_new", section="fund")
def campaign_new(request, admin, ctx):
    t = ctx["t"]
    ctx.update(title=t["campaign_new"], creating=True, ask=None, stamp="")
    if request.method != "POST":
        ctx["fields"] = _fields(ctx, {"kind": CampaignKind.PILOT, "currency": "USD"}, FieldErrors())
        return _render(request, ctx)
    values, errors = parse(request.POST, t)
    if not errors:
        try:
            campaign = svc.create_campaign(values, admin)
        except svc.CampaignError as exc:
            _shared_errors(t, exc, errors)
        else:  # a new campaign is a DRAFT: it never leaves two LIVE campaigns unbound
            return done(request, reverse("adminweb:fund-campaigns"),
                        t["campaign_created"].format(name=campaign.title_en if ctx["lang"] == "en" else campaign.title_ar))
    ctx.update(fields=_fields(ctx, request.POST, errors), form_error=errors.get("__all__"))
    return _render(request, ctx, 400)


@panel_page("fund_campaign_edit", section="fund")
def campaign_edit(request, admin, ctx, pk):
    t = ctx["t"]
    campaign = Campaign.objects.filter(pk=pk).first()
    if campaign is None:
        raise Http404
    here = reverse("adminweb:fund-campaign-edit", args=[pk])
    locked = svc.locked_fields(campaign)
    name = campaign.title_en if ctx["lang"] == "en" else campaign.title_ar
    ctx.update(title=t["campaign_edit"].format(name=name), creating=False, ask=None, stamp=stamp(campaign),
               error=None)
    typed, errors = None, FieldErrors()
    if request.method == "POST":
        typed = request.POST
        if request.POST.get("stamp") != ctx["stamp"]:
            ctx["error"], typed = t["stale_form"], None
        else:
            values, errors = parse(request.POST, t, locked, campaign)
            posted = {k: v for k, v in request.POST.items() if k not in CONTROL}
            what = f"campaign:{pk}:save:{version(posted)}"
            warn = not errors and svc.leaves_two_unbound(
                campaign, chuffed_campaign_id=values.get("chuffed_campaign_id", campaign.chuffed_campaign_id))
            if warn and request.POST.get("confirm") != "1":
                ctx["ask"] = _warning_ask(request, t, what, posted)
            elif warn and not confirmed(request, what):
                return done(request, here, t["already_done"], "warn")
            elif not errors:
                try:
                    changes = svc.update_campaign(campaign, values, admin)
                except svc.CampaignError as exc:
                    _shared_errors(t, exc, errors)
                else:
                    return done(request, reverse("adminweb:fund-campaigns"),
                                t["campaign_saved"].format(name=name) if changes else t["nothing_changed"],
                                "ok" if changes else "warn")
    values = typed if typed is not None else form_values(campaign)
    if typed is not None:  # a locked field shows what is stored, never what was posted
        values = {**dict(typed.items()), **{f: form_values(campaign)[f] for f in locked}}
    ctx.update(fields=_fields(ctx, values, errors, locked), form_error=errors.get("__all__"))
    return _render(request, ctx, 400 if (ctx["error"] or errors) else 200)
