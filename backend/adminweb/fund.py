"""«صندوق وَثْب» in the admin web panel: windows onto the fund's admin API (fund/admin_api.py), through the same
functions (fund.services, fund.admin_actions, fund.weekly, fund.mailer), so every action writes the same audit event.

- The pages read only. Unlike the API they do not run weekly.lazy() first: the scheduler (yawmiyati.cycle, every 15
  minutes) does the fund's deadlines, the due weekly check and the settlements; opening a page changes nothing.
- Shown about a donor: what the app shows (first name, email, the donation's amounts, state, source, category, date).
  No page here names a worker.
- Asks first, with the amount and the name (adminweb.confirm, a one-time token for exactly the values asked about):
  a direct donation, a transfer, a donation's category (it enters its pool), a reversal, a new reference code, the
  fund settings and running the weekly check.
- Running the check is tied to the preview the admin saw: its fingerprint goes with the request and the one-time
  token; the preview is computed again and must match; and the run itself happens in a transaction that is rolled
  back, and refused, if what it did differs from what the preview showed (notifications are sent only on commit).
- The demo's simulated donation and its chosen-week check are not here at all.
"""
import datetime
import hashlib
import json
import unicodedata

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from adminweb.confirm import ask, confirmed, done
from adminweb.i18n import choice
from adminweb.views import panel_page
from fund import admin_actions, attribution, chuffed, mailer, services, weekly
from fund import donor as fund_donor
from fund.admin_api import ERRORS
from fund.models import (
    Campaign, CampaignKind, CampaignStatus, CategorySource, CheckTrigger, Donation, DonationSource, EntryKind, FEE_ACCOUNT, OutboxEmail, OutboxStatus, PoolEntry, ShortfallAlert, TransferBatch, WeeklyCheck,
)
from jobs import categories

PER_PAGE = 25
TABS = [("campaigns", "adminweb:fund-campaigns"), ("donations", "adminweb:fund-donations"),
        ("direct", "adminweb:fund-direct"), ("transfers", "adminweb:fund-transfers"), ("pools", "adminweb:fund-pools"),
        ("check", "adminweb:fund-check"), ("outbox", "adminweb:fund-outbox"), ("settings", "adminweb:fund-settings"),
        ("import", "adminweb:donations-import")]


def fund_tabs(t, current):
    return [{"name": n, "label": t["fund_tabs"][n], "url": reverse(u), "current": n == current} for n, u in TABS]


def _ctx(ctx, tab):
    ctx["tabs"] = fund_tabs(ctx["t"], tab)
    return ctx


def error_text(t, code):
    """A fund error code in the page's language (the API's Arabic sentence in Arabic)."""
    return ERRORS.get(code, code) if t["dir"] == "rtl" else t["fund_errors"].get(code, code)


def foreign(amount, currency):
    return services.minor_display(amount, currency) if amount is not None else "—"


def shekels(raw):
    """«1,250.50» or «١٢٥٠٫٥» → agorot, exactly (fund.chuffed.whole_units_to_minor), or None."""
    text = "".join(str(unicodedata.decimal(ch, ch)) for ch in str(raw or "").strip()).replace("٫", ".")
    return chuffed.whole_units_to_minor(text, "ILS") if text else None


def donor_name(d):
    """As the app: the first name, or the email when there is none."""
    return d.donor.first_name or d.donor.email


def _title(campaign, lang):
    if campaign is None:
        return ""
    return campaign.title_ar if lang == "ar" else campaign.title_en


def _labels(lang):
    return categories.labels(lang)


# ── campaigns ───────────────────────────────────────────────────────────────────

@panel_page("fund_campaigns", section="fund")
def campaigns(request, admin, ctx):
    t = ctx["t"]
    here = reverse("adminweb:fund-campaigns")
    ctx["ask"] = None
    if request.method == "POST":
        from fund.campaigns import leaves_two_unbound
        campaign = Campaign.objects.filter(pk=request.POST.get("campaign") or 0).first() \
            if str(request.POST.get("campaign", "")).isdigit() else None
        if campaign is None:
            raise Http404
        new = request.POST.get("status")
        what = f"campaign:{campaign.pk}:status:{new}"
        # The webhook binds an unknown Chuffed id only when exactly one LIVE campaign has none: say so first.
        warn = new != campaign.status and leaves_two_unbound(campaign, status=new)
        if warn and request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "status", "token": ask(request, what), "button": t["campaign_save_anyway"],
                          "question": t["campaign_two_unbound"], "fields": {"campaign": campaign.pk, "status": new}}
        elif warn and not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                admin_actions.set_campaign_status(campaign, new, admin)
            except services.FundError:
                return done(request, here, t["bad_status"], "warn")
            return done(request, here, t["campaign_status_done"].format(
                name=_title(campaign, ctx["lang"]), status=t["campaign_status"][campaign.status]))
    rows = Campaign.objects.annotate(n=Count("donations"), raised=Sum("donations__converted_amount")).order_by("-pk")
    ctx["rows"] = [{"pk": c.pk, "edit_url": reverse("adminweb:fund-campaign-edit", args=[c.pk]),
                    "title": _title(c, ctx["lang"]), "kind": choice(t, CampaignKind, c.kind), "status": c.status,
                    "status_label": t["campaign_status"][c.status], "currency": c.currency,
                    "count": ctx["fmt"].n(c.n), "raised": foreign(c.raised or 0, c.currency),
                    "target": foreign(c.display_target, c.currency),
                    "dates": ctx["fmt"].period(c.start_date, c.end_date) if c.start_date and c.end_date else ""}
                   for c in rows]
    ctx["statuses"] = [(v, t["campaign_status"][v]) for v in CampaignStatus.values]
    return render(request, "adminweb/fund_campaigns.html", _ctx(ctx, "campaigns"))


# ── donations ───────────────────────────────────────────────────────────────────

STATES = ("in_transit", "received", "unassigned", "reversed")


@panel_page("fund_donations", section="fund")
def donations(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    f = {k: request.GET.get(k, "").strip()[:100] for k in ("q", "campaign", "state", "source")}
    rows = Donation.objects.select_related("donor", "campaign", "transfer").order_by("-donated_at", "-pk")
    if f["q"]:
        rows = rows.filter(Q(donor__email__icontains=f["q"]) | Q(donor__first_name__icontains=f["q"])
                           | Q(chuffed_donation_id=f["q"]) | Q(transfer__bank_reference=f["q"]))
    if f["campaign"] == "direct":
        rows = rows.filter(campaign__isnull=True)
    elif f["campaign"].isdigit():
        rows = rows.filter(campaign_id=f["campaign"])
    if f["state"] == "in_transit":
        rows = rows.filter(transfer__isnull=True)
    elif f["state"] == "received":
        rows = rows.filter(transfer__isnull=False).exclude(category="")
    elif f["state"] == "unassigned":
        rows = rows.filter(transfer__isnull=False, category="", reversed_at__isnull=True)
    elif f["state"] == "reversed":
        rows = rows.filter(reversed_at__isnull=False)
    if f["source"] in DonationSource.values and f["source"] != DonationSource.DEMO:
        rows = rows.filter(source=f["source"])
    paginator = Paginator(rows, PER_PAGE)
    page = paginator.get_page(request.GET.get("page"))
    keep = {k: v for k, v in f.items() if v}
    from urllib.parse import urlencode
    names = _labels(lang)
    ctx.update(f=f, campaigns=[(c.pk, _title(c, lang)) for c in Campaign.objects.order_by("-pk")],
               states=[(s, t["donation_state"][s]) for s in STATES],
               sources=[(s, choice(t, DonationSource, s)) for s in DonationSource.values if s != DonationSource.DEMO],
               page_line=t["people_page"].format(page=fmt.n(page.number), pages=fmt.n(paginator.num_pages),
                                                 count=fmt.n(paginator.count)),
               prev_url="?" + urlencode({**keep, "page": page.previous_page_number()}) if page.has_previous() else None,
               next_url="?" + urlencode({**keep, "page": page.next_page_number()}) if page.has_next() else None,
               rows=[{"url": reverse("adminweb:fund-donation", args=[d.pk]), "donor": donor_name(d),
                      "date": fmt.date(timezone.localtime(d.donated_at).date()),
                      "amount": foreign(d.amount, d.currency),
                      "ils": fmt.money(d.ils_received) if d.ils_received is not None else "—",
                      "state": "reversed" if d.reversed_at else d.state.lower(),
                      "state_label": t["donation_state"]["reversed" if d.reversed_at else d.state.lower()],
                      "category": names.get(d.category, d.category) if d.category else "—",
                      "campaign": _title(d.campaign, lang) or t["direct_donation"]} for d in page.object_list])
    return render(request, "adminweb/fund_donations.html", _ctx(ctx, "donations"))


def _donation(pk):
    d = Donation.objects.select_related("donor", "campaign", "transfer__recorded_by").filter(pk=pk).first()
    if d is None:
        raise Http404
    return d


@panel_page("fund_donation", section="fund")
def donation(request, admin, ctx, pk):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    d = _donation(pk)
    here = reverse("adminweb:fund-donation", args=[pk])
    names = _labels(lang)
    name, amount = donor_name(d), (fmt.money(d.ils_received) if d.ils_received is not None
                                    else foreign(d.amount, d.currency))
    use = attribution.load()[0].get(d.pk)
    used = use.used if use else 0
    can_reverse = d.is_direct and not d.reversed_at and used == 0
    can_category = not d.reversed_at and not d.entries.exists()
    action = request.POST.get("action") if request.method == "POST" else None
    ctx.update(error=None, ask=None)

    if action == "category" and can_category:
        category = request.POST.get("category", "")
        what = f"donation:{pk}:category:{category}"
        if not categories.choosable(category):
            ctx["error"] = error_text(t, "unknown_category")
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "category", "token": ask(request, what), "button": t["do_category"],
                          "question": t["ask_category" if d.transfer_id else "ask_category_transit"].format(
                              name=name, amount=amount, category=names.get(category, category)),
                          "fields": {"category": category}}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                services.set_category(d, category, CategorySource.ADMIN, admin)
            except services.FundError as exc:
                ctx["error"] = error_text(t, str(exc))
            else:
                return done(request, here, t["category_done"].format(category=names.get(category, category)))

    if action == "reference" and not d.reversed_at:
        what = f"donation:{pk}:reference"
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "reference", "token": ask(request, what), "button": t["do_reference"],
                          "question": t["ask_reference"].format(name=name, amount=amount)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            with transaction.atomic():
                services.issue_reference(d, admin, kind="reference_renewed")
            return done(request, here, t["reference_done"].format(name=name))

    if action == "reverse" and can_reverse:
        reason = request.POST.get("reason", "").strip()[:200]
        what = f"donation:{pk}:reverse:{reason}"
        if not reason:
            ctx["error"] = error_text(t, "reason_required")
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "reverse", "token": ask(request, what), "button": t["do_reverse"],
                          "question": t["ask_reverse"].format(name=name, amount=amount, reason=reason),
                          "fields": {"reason": reason}}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                services.reverse_direct(d, reason, admin)
            except services.FundError as exc:
                ctx["error"] = error_text(t, str(exc))
            else:
                return done(request, here, t["reverse_done"].format(name=name, amount=amount))
    elif action and not ctx["ask"] and not ctx["error"]:
        return done(request, here, t["status_changed"], "warn")

    labels = t["donation_fields"]
    state = "reversed" if d.reversed_at else d.state.lower()
    fields = [(labels["donor"], d.donor.first_name), (labels["email"], d.donor.email),
              (labels["amount"], foreign(d.amount, d.currency)),
              (labels["converted"], foreign(d.converted_amount, d.campaign.currency)
               if d.converted_amount is not None and d.campaign else ""),
              (labels["ils"], fmt.money(d.ils_received) if d.ils_received is not None else ""),
              (labels["state"], t["donation_state"][state]), (labels["source"], choice(t, DonationSource, d.source)),
              (labels["campaign"], _title(d.campaign, lang) or t["direct_donation"]),
              (labels["wallet_reference"], d.transfer.bank_reference if d.is_direct and d.transfer else ""),
              (labels["fee"], fmt.money(d.direct_fee) if d.is_direct else ""),
              (labels["category"], names.get(d.category, d.category) if d.category else ""),
              (labels["date"], fmt.date(timezone.localtime(d.donated_at).date())),
              (labels["reversal"], d.reversal_reason if d.reversed_at else "")]
    ctx.update(donation={"name": name, "amount": amount, "state": state},
               fields=[(k, v) for k, v in fields if v not in ("", None)],
               can_reverse=can_reverse, can_category=can_category, can_reference=not d.reversed_at,
               category_options=[o for o in categories.options(lang)])
    return render(request, "adminweb/fund_donation.html", _ctx(ctx, "donations"), status=400 if ctx["error"] else 200)


@panel_page("fund_direct", section="fund")
def direct(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    names = _labels(lang)
    choosable = fund_donor.choosable_categories()
    ctx.update(error=None, ask=None, today=timezone.localdate().isoformat(),
               category_options=[(c, names.get(c, c)) for c in choosable], values=request.POST)
    if request.method != "POST":
        return render(request, "adminweb/fund_direct.html", _ctx(ctx, "direct"))
    p = request.POST
    ils, fee = shekels(p.get("ils_received")), shekels(p.get("fee") or "0")
    currency = p.get("original_currency", "").strip().upper()
    original = chuffed.whole_units_to_minor(p.get("original_amount"), currency) if p.get("original_amount") else None
    try:
        received_on = datetime.date.fromisoformat(p.get("received_on", ""))
    except ValueError:
        received_on = None
    if ils is None:
        ctx["error"] = error_text(t, "ils_required")
    elif fee is None:
        ctx["error"] = error_text(t, "bad_fee")
    elif received_on is None:
        ctx["error"] = t["bad_date"]
    elif p.get("original_amount") and original is None:
        ctx["error"] = error_text(t, "original_amount_and_currency")
    if ctx["error"]:
        return render(request, "adminweb/fund_direct.html", _ctx(ctx, "direct"), status=400)
    fields = {k: p.get(k, "").strip() for k in ("ils_received", "fee", "received_on", "email", "first_name",
                                                  "category", "wallet_reference", "original_amount",
                                                  "original_currency")}
    what = "direct:" + json.dumps(fields, sort_keys=True, ensure_ascii=False)
    if p.get("confirm") != "1":
        ctx["ask"] = {"action": "", "token": ask(request, what), "button": t["do_direct"], "fields": fields,
                      "question": t["ask_direct"].format(
                          amount=fmt.money(ils), name=fields["first_name"] or fields["email"],
                          fee=fmt.money(fee), date=fmt.date(received_on),
                          category=names.get(fields["category"], fields["category"]) if fields["category"]
                          else t["category_by_donor"])}
        return render(request, "adminweb/fund_direct.html", _ctx(ctx, "direct"))
    if not confirmed(request, what):
        return done(request, reverse("adminweb:fund-direct"), t["already_done"], "warn")
    try:
        d = services.record_direct(ils_received=ils, received_on=received_on, email=fields["email"],
                                   first_name=fields["first_name"], category=fields["category"],
                                   wallet_reference=fields["wallet_reference"], original_amount=original,
                                   original_currency=currency if original is not None else "", fee=fee, actor=admin)
    except services.FundError as exc:
        ctx["error"] = error_text(t, str(exc))
        return render(request, "adminweb/fund_direct.html", _ctx(ctx, "direct"), status=400)
    return done(request, reverse("adminweb:fund-donation", args=[d.pk]),
                t["direct_done"].format(amount=fmt.money(ils), name=donor_name(d)))


# ── transfers ───────────────────────────────────────────────────────────────────

ROUTE_TEXT = ("crypto_transaction_id", "crypto_asset", "crypto_amount", "broker_receipt_reference")


@panel_page("fund_transfers", section="fund")
def transfers(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    here = reverse("adminweb:fund-transfers")
    in_transit = list(Donation.objects.filter(transfer__isnull=True).select_related("campaign").order_by("donated_at"))
    ctx.update(error=None, ask=None, today=timezone.localdate().isoformat(), values=request.POST,
               in_transit=[{"pk": d.pk, "campaign": _title(d.campaign, lang), "amount": foreign(d.amount, d.currency),
                            "converted": foreign(d.converted_amount, d.campaign.currency) if d.campaign else "—",
                            "date": fmt.date(timezone.localtime(d.donated_at).date()),
                            "missing": d.converted_amount is None} for d in in_transit],
               rows=[{"date": fmt.date(b.received_on), "ils": fmt.money(b.ils_received), "reference": b.bank_reference,
                      "count": fmt.n(b.n), "direct": b.direct, "route": bool(b.crypto_asset or b.crypto_transaction_id)}
                     for b in TransferBatch.objects.annotate(n=Count("donations")).order_by("-received_on", "-pk")[:200]])
    if request.method != "POST":
        return render(request, "adminweb/fund_transfers.html", _ctx(ctx, "transfers"))
    p = request.POST
    ils = shekels(p.get("ils_received"))
    every = p.get("all_in_transit") == "1"
    ids = sorted({int(i) for i in p.getlist("donation") if i.isdigit()})
    chosen = [d for d in in_transit if every or d.pk in ids]
    try:
        received_on = datetime.date.fromisoformat(p.get("received_on", ""))
    except ValueError:
        received_on = None
    rate, fee = p.get("broker_rate", "").strip(), p.get("broker_fee", "").strip()
    route = {**{k: p.get(k, "").strip() for k in ROUTE_TEXT},
             "broker_rate_agorot": shekels(rate) if rate else None, "broker_fee_agorot": shekels(fee) if fee else None}
    if received_on is None:
        ctx["error"] = t["bad_date"]
    elif ils is None:
        ctx["error"] = error_text(t, "ils_required")
    elif not chosen or (not every and len(chosen) != len(ids)):
        ctx["error"] = error_text(t, "no_donations")
    elif (rate and route["broker_rate_agorot"] is None) or (fee and route["broker_fee_agorot"] is None):
        ctx["error"] = error_text(t, "bad_broker_rate" if rate and route["broker_rate_agorot"] is None
                                  else "bad_broker_fee")
    if ctx["error"]:
        return render(request, "adminweb/fund_transfers.html", _ctx(ctx, "transfers"), status=400)
    fields = {"ils_received": p.get("ils_received", "").strip(), "received_on": p.get("received_on", ""),
              "bank_reference": p.get("bank_reference", "").strip(), "broker_rate": rate, "broker_fee": fee,
              **{k: route[k] for k in ROUTE_TEXT}}
    picked = [d.pk for d in chosen]
    what = "transfer:" + json.dumps({**fields, "donations": picked}, sort_keys=True, ensure_ascii=False)
    if p.get("confirm") != "1":
        titles = sorted({_title(d.campaign, lang) for d in chosen if d.campaign})
        ctx["ask"] = {"action": "", "token": ask(request, what), "button": t["do_transfer"],
                      "fields": fields, "multi": {"donation": picked},
                      "question": t["ask_transfer"].format(amount=fmt.money(ils), reference=fields["bank_reference"],
                                                           count=fmt.n(len(chosen)), campaigns="، ".join(titles)
                                                           if lang == "ar" else ", ".join(titles))}
        return render(request, "adminweb/fund_transfers.html", _ctx(ctx, "transfers"))
    if not confirmed(request, what):
        return done(request, here, t["already_done"], "warn")
    try:
        with transaction.atomic():
            services.record_transfer(received_on, ils, fields["bank_reference"],
                                     Donation.objects.filter(pk__in=picked).order_by("pk"), admin, route=route)
    except services.FundError as exc:
        ctx["error"] = error_text(t, str(exc))
        return render(request, "adminweb/fund_transfers.html", _ctx(ctx, "transfers"), status=400)
    return done(request, here, t["transfer_done"].format(amount=fmt.money(ils), count=fmt.n(len(picked))))


# ── pools ───────────────────────────────────────────────────────────────────────

@panel_page("fund_pools", section="fund")
def pools(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    rows = []
    for code, label in _labels(lang).items():
        entries = list(PoolEntry.objects.filter(account=code).select_related("programme", "programme_week")[:200])
        bal = services.balance(code)
        if entries or bal:
            rows.append({"label": label, "balance": fmt.money(bal),
                         "entries": [{"kind": choice(t, EntryKind, e.kind), "amount": fmt.money(e.amount),
                                      "programme": e.programme.name if e.programme_id else "",
                                      "week": fmt.date(e.programme_week.week_start) if e.programme_week_id else "",
                                      "note": e.note, "date": fmt.date(timezone.localtime(e.created_at).date())}
                                     for e in entries]})
    transit = services.in_transit()
    ctx.update(categories=rows, unassigned=fmt.money(services.unassigned_total()),
               unassigned_count=fmt.n(Donation.objects.filter(transfer__isnull=False, category="",
                                                              reversed_at__isnull=True).count()),
               transit_count=fmt.n(transit["count"]),
               transit=[foreign(v, k) for k, v in sorted(transit["by_currency"].items())],
               fees=fmt.money(services.balance(FEE_ACCOUNT)), fee_percent=t["percent"].format(n=fmt.n(services.fund_settings().fee_percent)),
               shortfalls=[{"programme": a.programme_week.programme.name, "week": fmt.date(a.programme_week.week_start),
                            "amount": fmt.money(a.amount)}
                           for a in ShortfallAlert.objects.filter(resolved_at__isnull=True)
                           .select_related("programme_week__programme")])
    return render(request, "adminweb/fund_pools.html", _ctx(ctx, "pools"))


# ── the weekly check ────────────────────────────────────────────────────────────

def fingerprint(preview):
    """What a run must match: the target week and, per category, the balance, every waiting programme with its quorum
    and whether it would be activated, and the total reserved."""
    shape = {"week": preview["target_week"], "categories": [
        {"category": c["category"], "balance": c["balance"], "reserve": c["would_reserve"],
         "waiting": [(w["programme_id"], w["quorum"], w["would_activate"]) for w in c["waiting"]]}
        for c in preview["categories"]]}
    return hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()


def _promised(preview):
    return {c["category"]: (c["balance"], sorted(w["programme_id"] for w in c["waiting"] if w["would_activate"]),
                            c["would_reserve"]) for c in preview["categories"]}


def _did(check):
    return {c["category"]: (c["balance_before"], sorted(c["chosen"]), c["reserved"]) for c in check.log["categories"]}


class Mismatch(Exception):
    pass


def _check_ctx(ctx, preview):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    names = _labels(lang)
    ctx.update(
        preview={"week": fmt.date(datetime.date.fromisoformat(preview["target_week"])),
                 "can_run": preview["can_run_now"], "fingerprint": fingerprint(preview),
                 "reserve": fmt.money(sum(c["would_reserve"] for c in preview["categories"])),
                 "schedule": t["check_schedule"].format(day=t["weekdays"][preview["check_weekday"]],
                                                        time=fmt.n(preview["check_time"])),
                 "categories": [{"label": names.get(c["category"], c["category"]), "balance": fmt.money(c["balance"]),
                                 "reserve": fmt.money(c["would_reserve"]), "after": fmt.money(c["balance_after"]),
                                 "note": c["note"],
                                 "waiting": [{"name": w["name"], "institution": w["institution"],
                                              "quorum": fmt.money(w["quorum"]), "waited": fmt.n(w["checks_waited"]),
                                              "coverage": t["percent"].format(n=fmt.n(w["coverage_percent"])), "chosen": w["would_activate"]}
                                             for w in c["waiting"]]} for c in preview["categories"]]},
        history=[{"week": fmt.date(c.target_week), "trigger": choice(t, CheckTrigger, c.trigger),
                  "run_at": fmt.date(timezone.localtime(c.run_at).date()),
                  "reserved": fmt.money(sum(cat["reserved"] for cat in c.log.get("categories", []))),
                  "activated": fmt.n(sum(len(cat["chosen"]) for cat in c.log.get("categories", []))),
                  "categories": [{"label": names.get(cat["category"], cat["category"]),
                                  "before": fmt.money(cat["balance_before"]), "reserved": fmt.money(cat["reserved"]),
                                  "after": fmt.money(cat["balance_after"]),
                                  "chosen": [w["name"] for w in cat["waiting"] if w["programme_id"] in cat["chosen"]]}
                                 for cat in c.log.get("categories", [])]}
                 for c in WeeklyCheck.objects.all()[:52]])
    return ctx


@panel_page("fund_check", section="fund")
def check(request, admin, ctx):
    t, fmt, lang = ctx["t"], ctx["fmt"], ctx["lang"]
    here = reverse("adminweb:fund-check")
    preview = weekly.preview()
    ctx.update(ask=None, error=None)
    if request.method == "POST" and request.POST.get("action") == "run":
        seen = request.POST.get("fingerprint", "")
        target = weekly.due_check()
        what = f"fund:check:{seen}"
        if target is None or not preview["can_run_now"] or preview["target_week"] != target.isoformat():
            ctx["error"] = t["check_not_due"]
        elif fingerprint(preview) != seen:
            ctx["error"] = t["check_changed"]  # the page below is the new preview
        elif request.POST.get("confirm") != "1":
            chosen = [w["name"] for c in preview["categories"] for w in c["waiting"] if w["would_activate"]]
            ctx["ask"] = {"action": "run", "token": ask(request, what), "button": t["do_check"],
                          "fields": {"fingerprint": seen},
                          "question": t["ask_check"].format(
                              week=fmt.date(target), amount=fmt.money(sum(c["would_reserve"]
                                                                          for c in preview["categories"])),
                              names=("، " if lang == "ar" else ", ").join(chosen) or t["check_none"])}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            try:
                with transaction.atomic():
                    result, created = weekly.run_check(target, CheckTrigger.ADMIN, actor=admin)
                    if not created or _did(result) != _promised(preview):
                        raise Mismatch
            except Mismatch:
                ctx["error"] = t["check_mismatch"]
                preview = weekly.preview()
            else:
                return done(request, here, t["check_done"].format(
                    week=fmt.date(target), amount=fmt.money(sum(c["reserved"] for c in result.log["categories"]))))
    return render(request, "adminweb/fund_check.html", _ctx(_check_ctx(ctx, preview), "check"),
                  status=409 if ctx["error"] else 200)


# ── the donor outbox ────────────────────────────────────────────────────────────

@panel_page("fund_outbox", section="fund")
def outbox(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    here = reverse("adminweb:fund-outbox")
    ctx.update(error=None, test_result=None)
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "resend":
        email = OutboxEmail.objects.filter(pk=request.POST.get("email") or 0).first()
        if email is None:
            raise Http404
        try:
            email = admin_actions.resend_email(email, admin)
        except services.FundError:
            return done(request, here, t["not_resendable"], "warn")
        except mailer.NotConfigured as exc:
            return done(request, here, str(exc), "warn")
        return done(request, here, t["resent_email"].format(status=choice(t, OutboxStatus, email.status)))
    if action == "test":
        try:
            ok, message, answer = admin_actions.send_test_email(request.POST.get("to", "").strip(), admin)
        except ValidationError:
            ctx["error"] = t["bad_email"]
        else:
            ctx["test_result"] = {"ok": ok, "message": message, "answer": answer}
    wanted = request.GET.get("status", "")
    emails = OutboxEmail.objects.all()
    if wanted in OutboxStatus.values:
        emails = emails.filter(status=wanted)
    counts = dict(OutboxEmail.objects.values_list("status").annotate(n=Count("pk")))
    code, missing = mailer.problem_code()
    problem = t["email_problems"][code].format(names=t["list_sep"].join(missing)) if code else ""
    ctx.update(status=wanted, sending=code is None, problem=problem,
               statuses=[(s, choice(t, OutboxStatus, s), fmt.n(counts.get(s, 0))) for s in OutboxStatus.values],
               emails=[{"pk": e.pk, "to": e.to_email, "subject": e.subject, "body": e.body, "kind": e.kind,
                        "status": e.status, "status_label": choice(t, OutboxStatus, e.status), "attempts": fmt.n(e.attempts),
                        "created": fmt.date(timezone.localtime(e.created_at).date()),
                        "sent": fmt.date(timezone.localtime(e.sent_at).date()) if e.sent_at else "",
                        "error": e.last_error, "can_resend": admin_actions.can_resend(e)} for e in emails[:200]])
    return render(request, "adminweb/fund_outbox.html", _ctx(ctx, "outbox"), status=400 if ctx["error"] else 200)


# ── settings ────────────────────────────────────────────────────────────────────

@panel_page("fund_settings", section="fund")
def fund_settings(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    here = reverse("adminweb:fund-settings")
    s = services.fund_settings()
    current = admin_actions.settings_values(s)
    ctx.update(error=None, ask=None, current=current,
               fixed={"check": t["check_schedule"].format(day=t["weekdays"][s.check_weekday],
                                                          time=fmt.n(s.check_time.strftime("%H:%M"))),
                      "priority": fmt.n(s.priority_after_checks)})
    if request.method == "POST":
        values = {}
        for field, low, high in admin_actions.SETTINGS_FIELDS:
            raw = request.POST.get(field, "").strip()
            if raw.isdigit():
                values[field] = int(raw)
            else:
                ctx["error"] = t["settings_range"].format(field=t["settings_labels"][field], low=fmt.n(low),
                                                          high=fmt.n(high))
        if ctx["error"] is None:
            out_of_range = next(((f, lo, hi) for f, lo, hi in admin_actions.SETTINGS_FIELDS
                                 if not lo <= values[f] <= hi), None)
            if out_of_range:
                f, lo, hi = out_of_range
                ctx["error"] = t["settings_range"].format(field=t["settings_labels"][f], low=fmt.n(lo), high=fmt.n(hi))
        if ctx["error"] is None:
            changes = {f: v for f, v in values.items() if v != current[f]}
            what = "settings:" + json.dumps(values, sort_keys=True)
            if not changes:
                return done(request, here, t["settings_same"], "warn")
            if request.POST.get("confirm") != "1":
                ctx["ask"] = {"action": "", "token": ask(request, what), "button": t["do_settings"],
                              "fields": {f: str(v) for f, v in values.items()},
                              "question": t["ask_settings"].format(changes="؛ ".join(
                                  f"{t['settings_labels'][f]}: {fmt.n(current[f])} {t['arrow']} {fmt.n(v)}"
                                  for f, v in changes.items()))}
            elif not confirmed(request, what):
                return done(request, here, t["already_done"], "warn")
            else:
                admin_actions.change_settings(values, admin)
                return done(request, here, t["settings_done"])
    ctx["values"] = request.POST if request.method == "POST" else current
    return render(request, "adminweb/fund_settings.html", _ctx(ctx, "settings"), status=400 if ctx["error"] else 200)
