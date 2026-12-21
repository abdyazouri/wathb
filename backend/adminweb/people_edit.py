"""Creating and changing workers and businesses in the admin web panel («الناس»), through accounts.admin_people.

- Creating shows the temporary password once, on the answer itself (never in the session, never after a redirect),
  exactly as the reset button does: the same function makes it.
- Editing: one message per bad field, what was typed kept; a stale form (the record changed since it was opened)
  changes nothing and shows the record as it is now. A changed phone asks first, saying what the change affects
  (whether the worker's wage wallet is empty, so the wage follows the number; that every app session ends), with
  a box to tick for each programme list waiting for the new number (unticked: not linked), then saves at once.
- Verification, suspension, temporary passwords and the per-assignment wage wallet keep their actions on the
  person's page; this page links there. The national ID hash is never shown or accepted (no ID numbers are
  collected).
- The test flag: marked or unmarked from the edit page, asking first; refused with the reason once the account has
  real records.
"""
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from accounts import admin_people as svc
from accounts import wage_wallet
from accounts.models import BusinessProfile, WorkerProfile
from adminweb.confirm import ask as _ask, confirmed as _confirmed, done as _done
from adminweb.forms import FieldErrors, version, whole_number
from adminweb.people import local_phone
from adminweb.views import panel_page
from jobs import categories
from yawmiyati.request_ip import client_ip

CONTROL = ("csrfmiddlewaretoken", "action", "confirm", "token", "link")  # "link": ticked on the confirmation
TEXTAREAS = ("skills", "experience_summary", "location_address")
CHECKS = ("is_available", "public_name_consent")
REQUIRED = ("full_name", "legal_name", "contact_name", "contact_phone")
LIMITS = {"full_name": 200, "location_city": 100, "location_region": 100, "legal_name": 300, "trade_name": 300,
          "registration_number": 100, "contact_name": 200, "skills": 2000, "experience_summary": 2000,
          "location_address": 1000}
WORKER_FORM = ("phone",) + svc.WORKER_FIELDS
BUSINESS_NEW = ("phone",) + svc.BUSINESS_FIELDS
BUSINESS_FORM = ("phone",) + svc.BUSINESS_EDIT_FIELDS


def _mobile(raw):
    from accounts.utils import normalize_phone, tidy_phone
    return normalize_phone(tidy_phone(raw))


def parse(post, t, fields, current=None):
    """{field: model value} and FieldErrors. The support wallet and its provider go through
    accounts.admin_people.clean_support_wallet, the admin API's own rule."""
    msg = t["field_errors"]
    errors, values = FieldErrors(), {}
    for f in fields:
        raw = post.get(f, "")
        text = str(raw).strip()
        if f in CHECKS:
            values[f] = raw == "1"
            continue
        if f in REQUIRED and not text:
            errors.add(f, msg["required"])
            continue
        if f == "support_wallet":
            try:
                values[f], values["support_wallet_provider"] = svc.clean_support_wallet(
                    text, post.get("support_wallet_provider", ""))
            except svc.SupportWalletError as exc:
                errors.add(exc.field, t["mobile_invalid"] if exc.code == "wallet" else msg["choice"]
                           if exc.code == "provider" else t["provider_required"])
            continue
        if f == "support_wallet_provider":
            continue  # with support_wallet, above
        if f in ("phone", "contact_phone") or (f == "jawwal_pay_wallet" and text):
            if f == "phone" and not text:
                errors.add(f, msg["required"])
                continue
            try:
                values[f] = _mobile(text)
            except ValueError:
                errors.add(f, t["mobile_invalid"])
            continue
        if f == "jawwal_pay_wallet":
            values[f] = ""
        elif f == "capacity":
            try:
                values[f] = whole_number(text, low=1, high=1000)
            except ValueError:
                errors.add(f, t["capacity_range"])
        elif f == "category":
            if text and text != getattr(current, "category", None) and not categories.choosable(text):
                errors.add(f, msg["choice"])
            else:
                values[f] = text
        elif len(text) > LIMITS.get(f, 100):
            errors.add(f, t["too_long"].format(n=LIMITS.get(f, 100)))
        else:
            values[f] = text
    return values, errors


def _shown(profile, f):
    if f == "phone":
        return local_phone(profile.user.phone)
    v = getattr(profile, f)
    if f in ("contact_phone", "jawwal_pay_wallet", "support_wallet"):
        return local_phone(v)
    return "" if v is None else v


def form_values(profile, fields):
    return {f: _shown(profile, f) for f in fields}


def stamp(profile, fields):
    return version({f: _shown(profile, f) for f in fields} | {"is_test": profile.is_test})


def _fields(ctx, names, values, errors, current=None):
    t, lang = ctx["t"], ctx["lang"]
    labels = t["person_labels"]
    options = {"category": [("", "—")] + [(o["value"], o["label"]) for o in categories.options(lang)],
               "support_wallet_provider": [("", "—")] + [(v, t["other_provider"] if v == "OTHER"
                                                          else wage_wallet.provider_name(v))
                                                         for v in svc.SUPPORT_PROVIDERS]}
    stored = getattr(current, "category", "")
    if stored and stored not in dict(options["category"]):
        options["category"].append((stored, categories.label(stored, lang)))
    out = []
    for f in names:
        v = values.get(f, "")
        kind = ("check" if f in CHECKS else "select" if f in options else "textarea" if f in TEXTAREAS
                else "tel" if f in ("phone", "contact_phone", "jawwal_pay_wallet", "support_wallet")
                else "number" if f == "capacity" else "text")
        out.append({"name": f, "label": labels[f], "kind": kind, "value": "" if v is None else v,
                    "checked": v in (True, "1", "True"), "options": options.get(f, []), "error": errors.get(f),
                    "help": t["person_help"].get(f, ""), "required": f in REQUIRED or f == "phone"})
    return out


def _render(request, ctx, status=200):
    ctx["kind"] = ctx.get("kind")
    return render(request, "adminweb/person_form.html", ctx, status=status)


# ── creating ─────────────────────────────────────────────────────────────────────

def _create(request, admin, ctx, kind):
    t = ctx["t"]
    names, create = (WORKER_FORM, svc.create_worker) if kind == "workers" else (BUSINESS_NEW, svc.create_business)
    ctx.update(kind=kind, title=t["new_worker"] if kind == "workers" else t["new_business"], creating=True)
    if request.method != "POST":
        ctx["fields"] = _fields(ctx, names, {"is_available": True}, FieldErrors())
        return _render(request, ctx)
    values, errors = parse(request.POST, t, names)
    if not errors:
        try:
            profile, password = create(admin, values.pop("phone"), values, ip=client_ip(request))
        except svc.PhoneTaken as exc:
            errors.add("phone", _clash(t, exc.other))
        except ValueError:
            errors.add("phone", t["mobile_invalid"])
        else:  # shown on this answer only (no redirect: the password is never kept)
            name = getattr(profile, "full_name", None) or profile.legal_name
            ctx.update(temporary_password=password, reset_for=t["created_with_password"].format(name=name),
                       created_url=reverse("adminweb:worker" if kind == "workers" else "adminweb:business",
                                           args=[profile.pk]))
            return render(request, "adminweb/person_created.html", ctx)
    ctx["fields"] = _fields(ctx, names, request.POST, errors)
    return _render(request, ctx, 400)


def _clash(t, other):
    """«0599… is already the phone of the worker «Name»», with no more than the panel already shows."""
    profile = getattr(other, "worker_profile", None) or getattr(other, "business_profile", None)
    if isinstance(profile, WorkerProfile):
        return t["phone_taken_worker"].format(name=profile.full_name)
    if isinstance(profile, BusinessProfile):
        return t["phone_taken_business"].format(name=profile.legal_name)
    return t["phone_taken_other"]


@panel_page("worker_new", section="people")
def worker_new(request, admin, ctx):
    return _create(request, admin, ctx, "workers")


@panel_page("business_new", section="people")
def business_new(request, admin, ctx):
    return _create(request, admin, ctx, "businesses")


# ── editing ──────────────────────────────────────────────────────────────────────

def _effects_lines(t, fmt, effects, role_worker):
    lines = [t["fx_sign_in"].format(old=local_phone(effects["old_phone"]), new=local_phone(effects["new_phone"])),
             t["fx_sms"] + (" " + t["fx_unverified"] if effects["verified"] else "")]
    if role_worker:
        if effects["wallet_empty"]:
            lines.append(t["fx_wallet_empty"].format(new=local_phone(effects["new_phone"])))
        else:
            provider, wallet = effects["wallet"]
            lines.append(t["fx_wallet_set"].format(wallet=f"{provider} …{wallet[-4:]}"))
        lines.append(t["fx_assignments"].format(n=fmt.n(effects["assignments"]), pinned=fmt.n(effects["pinned"]),
                                                old=local_phone(effects["old_phone"])))
        lines.append(t["fx_listings"] if effects["listings"] else t["fx_no_listings"])
    else:
        lines.append(t["fx_contact_follows"] if effects["contact_follows"] else t["fx_contact_stays"])
        lines.append(t["fx_business_wallets"])
    lines.append(t["fx_signed_out"])
    lines.append(t["fx_nothing_deleted"])
    return lines


def _edit(request, admin, ctx, kind, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    worker = kind == "workers"
    model, names, update = ((WorkerProfile, WORKER_FORM, svc.update_worker) if worker
                            else (BusinessProfile, BUSINESS_FORM, svc.update_business))
    profile = model.objects.select_related("user").filter(pk=pk).first()
    if profile is None:
        raise Http404
    page = reverse("adminweb:worker" if worker else "adminweb:business", args=[pk])
    here = reverse("adminweb:worker-edit" if worker else "adminweb:business-edit", args=[pk])
    name = profile.full_name if worker else profile.legal_name
    action = request.POST.get("action") if request.method == "POST" else None
    ctx.update(kind=kind, title=t["edit_person"].format(name=name), person_url=page, error=None, ask=None,
               stamp=stamp(profile, names), is_test=profile.is_test, editing=True)
    if worker:
        ctx["wage_wallet"] = (t["wage_wallet_phone"] if not profile.wage_wallet else
                              f"{wage_wallet.provider_name(profile.wage_wallet_provider)} "
                              f"{local_phone(profile.wage_wallet)}")
    typed, errors = None, FieldErrors()

    if action == "test":
        wanted = request.POST.get("is_test") == "1"
        what = f"{kind}:{pk}:test:{wanted}"
        blockers = svc.test_flag_blockers(profile)
        if wanted == profile.is_test:
            return _done(request, here, t["status_changed"], "warn")
        if blockers:
            ctx["error"] = t["test_blocked"].format(what=t["list_sep"].join(t["test_blockers"][b] for b in blockers))
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "test", "token": _ask(request, what), "fields": {"is_test": "1" if wanted else "0"},
                          "button": t["do_mark_test"] if wanted else t["do_unmark_test"],
                          "question": (t["ask_mark_test"] if wanted else t["ask_unmark_test"]).format(name=name)}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        else:
            try:
                svc.set_test_flag(admin, profile, wanted, ip=client_ip(request))
            except ValueError as exc:
                ctx["error"] = t["test_blocked"].format(what=t["list_sep"].join(t["test_blockers"][b] for b in exc.args[0]))
            else:
                return _done(request, here, (t["marked_test"] if wanted else t["unmarked_test"]).format(name=name))

    if action == "delete":
        what = f"{kind}:{pk}:delete"
        listing = reverse("adminweb:workers" if worker else "adminweb:businesses")
        reasons = svc.delete_blockers(profile)
        if reasons:
            ctx["error"] = _delete_refused(t, reasons)
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "delete", "token": _ask(request, what), "button": t["do_delete_account"],
                          "question": t["ask_delete_account"].format(name=name, last4=profile.user.phone[-4:])}
        elif not _confirmed(request, what):
            return _done(request, listing, t["already_done"], "warn")
        else:
            try:
                svc.delete_account(admin, profile, ip=client_ip(request))
            except svc.DeleteRefused as exc:
                ctx["error"] = _delete_refused(t, exc.reasons, exc.model)
            else:
                return _done(request, listing, t["account_deleted"].format(name=name))

    if action == "save":
        typed = request.POST
        if request.POST.get("stamp") != ctx["stamp"]:
            ctx["error"], typed = t["stale_form"], None
        else:
            values, errors = parse(request.POST, t, names, current=profile)
            phone = values.pop("phone", None)
            moving = bool(phone) and phone != profile.user.phone
            if not errors and moving:
                try:
                    effects = svc.phone_change_effects(profile.user, phone)
                except svc.PhoneTaken as exc:
                    errors.add("phone", _clash(t, exc.other))
                except ValueError:
                    errors.add("phone", t["mobile_invalid"])
            if not errors:
                posted = {k: v for k, v in request.POST.items() if k not in CONTROL}
                what = f"{kind}:{pk}:save:{version(posted)}"
                if moving and request.POST.get("confirm") != "1":
                    ctx["ask"] = {"action": "save", "token": _ask(request, what), "button": t["do_change_phone"],
                                  "question": t["ask_change_phone"].format(name=name),
                                  "lines": _effects_lines(t, fmt, effects, worker),
                                  "choices": [{"name": "link", "value": e["id"],
                                               "label": t["link_listing"].format(programme=e["programme"],
                                                                                 institution=e["institution"])}
                                              for e in effects.get("listings", [])],
                                  "fields": posted}
                elif moving and not _confirmed(request, what):
                    return _done(request, here, t["already_done"], "warn")
                else:
                    try:
                        with transaction.atomic():
                            changes = update(admin, profile, values, ip=client_ip(request))
                            if moving:
                                result = svc.change_phone(admin, profile.user, phone, ip=client_ip(request),
                                                        link_listings=request.POST.getlist("link"))
                                changes = {**changes, "phone": True}
                    except svc.PhoneTaken as exc:  # taken between the question and the answer
                        errors.add("phone", _clash(t, exc.other))
                    else:
                        if not changes:
                            return _done(request, page, t["nothing_changed"], "warn")
                        saved = t["person_saved"].format(name=name)
                        if moving and result["linked"]:
                            saved += " " + t["listings_linked"].format(programmes=t["list_sep"].join(result["linked"]))
                        return _done(request, page, saved)

    values = typed if typed is not None else form_values(profile, names)
    ctx["fields"] = _fields(ctx, names, values, errors, current=profile)
    blockers = svc.delete_blockers(profile)
    ctx["delete_blocked"] = _delete_refused(t, blockers) if blockers else ""
    bad = ctx["error"] or errors
    return _render(request, ctx, 400 if bad else 200)


def _delete_refused(t, reasons, model=""):
    named = [t["delete_reasons"][r] for r in reasons if r != "other_records"]
    if "other_records" in reasons:
        named.append(t["delete_reasons"]["other_records"].format(model=model))
    return t["delete_refused"].format(what=t["list_sep"].join(named))


@panel_page("worker_edit", section="people")
def worker_edit(request, admin, ctx, pk):
    return _edit(request, admin, ctx, "workers", pk)


@panel_page("business_edit", section="people")
def business_edit(request, admin, ctx, pk):
    return _edit(request, admin, ctx, "businesses", pk)
