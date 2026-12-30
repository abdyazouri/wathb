"""Creating and changing programmes in the admin web panel, through programmes.editing (the admin API's own rule), so
the panel and the API can never differ.

- Money is entered and shown in shekels (adminweb.forms); the database keeps agorot.
- Fields the rule does not let change now are shown read-only, with one line saying why. After the start, a weekly
  cap counts from the next week (said on the form).
- One message per bad field, what was typed kept; a stale form (the programme changed since it was opened) changes
  nothing and shows the programme as it is now.
- Cancelling, wathb_funded_on and keep-for-next keep their own paths; statements and their lines are never edited here.
"""
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from adminweb.confirm import done
from adminweb.forms import FieldErrors, agorot_to_shekels, date_value, shekels_to_agorot, version, whole_number
from adminweb.i18n import choice
from adminweb.views import panel_page
from jobs import categories
from observers.models import ObserverLevel
from programmes import editing
from programmes.models import Eligibility, FundingPath, Institution, Payer, PayPeriod, Programme, ProgrammeKind
from yawmiyati.request_ip import client_ip

MONEY = ("reference_daily_wage", "support_per_day", "support_budget")
DATES = ("start_date", "end_date")
CHOICES = {"funding_path": FundingPath, "payer": Payer, "eligibility": Eligibility, "worker_visibility": ObserverLevel,
           "kind": ProgrammeKind, "pay_period": PayPeriod}
BOOLEANS = ("mou_signed", "data_sharing_signed")
TEXTS = ("name", "donor", "region", "share_payment_method", "category")
# Placements (docs/PLACEMENTS.md, section 5): the kind shows only while PLACEMENTS_ENABLED; the settings only when the
# kind is PLACEMENT. A whole number's allowed range; None means the field may be empty (no cap).
PLACEMENT_RANGES = {"pay_grace_days": (0, 60, False), "absence_threshold_days": (1, 30, False),
                    "daily_hours_cap": (1, 24, True), "weekly_hours_cap": (1, 168, True), "retention_months": (0, 24, False)}
FORM_FIELDS = ("name", "institution", "kind", "donor", "region", "category", "start_date", "end_date",
               "reference_daily_wage", "support_per_day", "support_budget", "weekly_days_cap_per_business",
               "operating_days_per_week", "funding_path", "payer", "eligibility", "worker_visibility",
               "share_payment_method", "mou_signed", "data_sharing_signed", *editing.PLACEMENT_FIELDS[1:])


def placements_on():
    from django.conf import settings
    return bool(settings.PLACEMENTS_ENABLED)


def shown_fields(kind, programme=None):
    """The fields the form shows: the kind while placements are on (or for a placement programme), the placement
    settings for a PLACEMENT kind. Hidden fields keep their defaults."""
    show_kind = placements_on() or (programme is not None and programme.is_placement)
    out = []
    for f in FORM_FIELDS:
        if f == "kind" and not show_kind:
            continue
        if f in editing.PLACEMENT_TUNABLE or f == "pay_period":
            if kind != ProgrammeKind.PLACEMENT:
                continue
        out.append(f)
    return out


def form_values(programme):
    """What the form shows for a programme: money in shekels, dates as ISO text."""
    out = {}
    for f in FORM_FIELDS:
        v = getattr(programme, f + "_id" if f == "institution" else f)
        out[f] = agorot_to_shekels(v) if f in MONEY else (v.isoformat() if f in DATES and v else
                                                           ("" if v is None else v))
    return out


def stamp(programme):
    return version({f: getattr(programme, f + "_id" if f == "institution" else f) for f in FORM_FIELDS}
                   | {"cancelled_on": programme.cancelled_on})


def parse(post, t, fields):
    """{field: model value} for the given fields from the posted form, and FieldErrors."""
    errors, values = FieldErrors(), {}
    msg = t["field_errors"]
    for f in fields:
        raw = post.get(f, "")
        try:
            if f in MONEY:
                v = shekels_to_agorot(raw)
                if v is None:
                    errors.add(f, msg["required"])
                    continue
            elif f in DATES:
                v = date_value(raw)
                if v is None:
                    errors.add(f, msg["required"])
                    continue
            elif f == "weekly_days_cap_per_business":
                v = whole_number(raw, low=1, high=7 * 50)
            elif f == "operating_days_per_week":
                v = whole_number(raw, low=1, high=7)
                if v is None:
                    errors.add(f, msg["required"])
                    continue
            elif f in PLACEMENT_RANGES:
                low, high, optional = PLACEMENT_RANGES[f]
                v = whole_number(raw, low=low, high=high)
                if v is None and not optional:
                    errors.add(f, msg["required"])
                    continue
            elif f == "institution":
                v = Institution.objects.filter(pk=raw).first() if str(raw).isdigit() else None
                if v is None:
                    errors.add(f, msg["required"])
                    continue
            elif f in CHOICES:
                if raw not in CHOICES[f].values:
                    errors.add(f, msg["choice"])
                    continue
                v = raw
            elif f in BOOLEANS:
                v = raw == "1"
            else:
                v = str(raw).strip()
                if f == "name" and not v:
                    errors.add(f, msg["required"])
                    continue
        except ValueError:
            errors.add(f, msg["amount"] if f in MONEY else msg["date"] if f in DATES else msg["number"])
            continue
        values[f] = v
    return values, errors


KINDS = {**{f: "money" for f in MONEY}, **{f: "date" for f in DATES}, **{f: "select" for f in CHOICES},
         **{f: "check" for f in BOOLEANS}, "institution": "select", "category": "select",
         "weekly_days_cap_per_business": "number", "operating_days_per_week": "number",
         "share_payment_method": "textarea", **{f: "number" for f in PLACEMENT_RANGES}}


def _form_ctx(ctx, programme, values, errors, locked=()):
    t, lang = ctx["t"], ctx["lang"]
    names = categories.labels(lang)
    started = bool(programme and editing.has_started(programme))
    options = {"institution": [(str(pk), name) for pk, name in Institution.objects.order_by("name")
                               .values_list("pk", "name")],
               "category": sorted(names.items(), key=lambda kv: kv[1]),
               **{f: [(v, choice(t, c, v)) for v in c.values] for f, c in CHOICES.items()}}
    help_text = dict(t["programme_help"])
    if started:
        help_text["weekly_days_cap_per_business"] = t["cap_next_week"].format(week=ctx["fmt"].date(editing.next_week()))
    kind = values.get("kind") or (programme.kind if programme else ProgrammeKind.DAILY)
    fields = []
    for f in shown_fields(kind, programme):
        raw = values.get(f, "")
        value = raw if not isinstance(raw, bool) else raw
        locked_here = f in locked
        shown = value
        if locked_here and f in options:
            shown = dict((str(k), v) for k, v in options[f]).get(str(value), value)
        if locked_here and f in BOOLEANS:
            shown = t["yes"] if value in (True, "True", "1") else t["no"]
        fields.append({"name": f, "label": t["programme_labels"][f], "kind": KINDS.get(f, "text"),
                       "value": "" if value is None else value, "shown": "" if shown is None else shown,
                       "options": options.get(f, []), "error": errors.get(f), "locked": locked_here,
                       "help": help_text.get(f, ""), "checked": value in (True, "True", "1"),
                       "placement_only": f in editing.PLACEMENT_FIELDS and f != "kind"})
    ctx.update(fields=fields, form_error=errors.get("__all__"), programme=programme, started=started,
               locked_any=bool(locked), cancelled=bool(programme and programme.cancelled_on),
               kind_select="kind" in shown_fields(kind, programme) and "kind" not in locked)
    from adminweb.programmes import _tabs
    return _tabs(ctx, "programmes")


def _model_errors(t, exc):
    """EditError("invalid") → one message per form field: the model's own Arabic texts, or in English the panel's
    (Programme.clean has exactly one message per field)."""
    errors = FieldErrors()
    for field, messages in exc.errors.items():
        target = field if field in FORM_FIELDS else "__all__"
        own = " ".join(str(m) for m in messages) if isinstance(messages, (list, tuple)) else str(messages)
        errors.add(target, t["model_errors"].get(field, own) if t["dir"] == "ltr" else own)
    return errors


def _edit_error(t, exc):
    """A refusal of the shared edit rule in the panel's language."""
    return t["edit_errors"].get(exc.code, exc.detail) if t["dir"] == "ltr" else exc.detail


@panel_page("programme_new", section="programmes")
def create(request, admin, ctx):
    t = ctx["t"]
    if request.method != "POST":
        initial = {"operating_days_per_week": "6", "funding_path": FundingPath.INSTITUTION_INDIRECT,
                   "payer": Payer.INSTITUTION, "eligibility": Eligibility.OPEN,
                   "worker_visibility": ObserverLevel.PSEUDONYMISED,
                   "institution": request.GET.get("institution", "")}
        return render(request, "adminweb/programme_form.html", _form_ctx(ctx, None, initial, FieldErrors()))
    posted_kind = request.POST.get("kind") if placements_on() else ProgrammeKind.DAILY
    values, errors = parse(request.POST, t, shown_fields(posted_kind if posted_kind in ProgrammeKind.values
                                                         else ProgrammeKind.DAILY))
    if "category" in values and not values["category"]:
        errors.add("category", t["field_errors"]["required"])
    if errors:
        return render(request, "adminweb/programme_form.html",
                      _form_ctx(ctx, None, request.POST, errors), status=400)
    values["share_payment_method"] = values.get("share_payment_method") or ""
    try:
        with transaction.atomic():
            programme = editing.create_programme(values, actor=admin)
    except editing.EditError as exc:
        errors = _model_errors(t, exc) if exc.code == "invalid" else FieldErrors(
            {"kind" if exc.code == "placements_disabled" else "payer": _edit_error(t, exc)})
        return render(request, "adminweb/programme_form.html",
                      _form_ctx(ctx, None, request.POST, errors), status=400)
    return done(request, reverse("adminweb:programme", args=[programme.pk]),
                t["programme_created"].format(name=programme.name))


@panel_page("programme_edit", section="programmes")
def edit(request, admin, ctx, pk):
    t = ctx["t"]
    programme = Programme.objects.select_related("institution").filter(pk=pk).first()
    if programme is None:
        raise Http404
    locked = editing.locked_fields(programme)
    if request.method != "POST":
        ctx["stamp"] = stamp(programme)
        return render(request, "adminweb/programme_form.html",
                      _form_ctx(ctx, programme, form_values(programme), FieldErrors(), locked))
    with transaction.atomic():
        programme = Programme.objects.select_for_update().select_related("institution").get(pk=pk)
        if request.POST.get("stamp") != stamp(programme):
            ctx["stamp"] = stamp(programme)
            ctx["stale"] = True
            return render(request, "adminweb/programme_form.html",
                          _form_ctx(ctx, programme, form_values(programme), FieldErrors(),
                                    editing.locked_fields(programme)), status=409)
        locked = editing.locked_fields(programme)
        posted_kind = request.POST.get("kind") if "kind" not in locked and placements_on() else programme.kind
        shown = shown_fields(posted_kind if posted_kind in ProgrammeKind.values else programme.kind, programme)
        open_fields = [f for f in shown if f not in locked]
        values, errors = parse(request.POST, t, open_fields)
        if errors:
            ctx["stamp"] = stamp(programme)
            typed = {**form_values(programme), **{f: request.POST.get(f, "") for f in open_fields}}
            return render(request, "adminweb/programme_form.html",
                          _form_ctx(ctx, programme, typed, errors, locked), status=400)
        current = {f: getattr(programme, f) for f in open_fields}
        changed = {f: v for f, v in values.items() if v != current[f]}
        try:
            with transaction.atomic():  # a refusal rolls back only this
                changes = editing.update_programme(programme, changed, actor=admin, ip=client_ip(request))
        except editing.EditError as exc:
            programme = Programme.objects.select_related("institution").get(pk=pk)
            if exc.code == "invalid":
                errors = _model_errors(t, exc)
            elif exc.code == "placements_disabled":
                errors = FieldErrors({"kind": _edit_error(t, exc)})
            else:
                errors = FieldErrors({f: _edit_error(t, exc) for f in (exc.locked_fields or ["__all__"])})
            ctx["stamp"] = stamp(programme)
            typed = {**form_values(programme), **{f: request.POST.get(f, "") for f in open_fields}}
            return render(request, "adminweb/programme_form.html",
                          _form_ctx(ctx, programme, typed, errors, locked), status=400)
    if not changes:
        return done(request, reverse("adminweb:programme", args=[pk]), t["nothing_changed"], "warn")
    return done(request, reverse("adminweb:programme", args=[pk]),
                t["programme_saved"].format(name=programme.name, n=ctx["fmt"].n(len(changes))))
