"""A programme's businesses and its eligible workers in the admin web panel, through the services the API and the
management commands use (programmes.services, programmes.editing).

- Businesses: add (joined_on, and a weekly cap of its own, else capacity × operating days), set left_on, change the
  weekly cap (from the next week once the programme started), remove one with nothing recorded (no statement line,
  payment or worked day; otherwise left_on is the way).
- Eligible workers: add one by phone, hashed and matched exactly as import_eligible_workers does (the same
  import_workers, one row); a CSV import previewed first (the same import, rolled back), then saved; remove one not
  matched yet. A phone is never shown, stored or logged.
- Leaving and removing ask first, with the name, through the one-time token. Every change is audited by the service.
"""
import hashlib
import time
import unicodedata

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone

from accounts.models import BusinessProfile
from adminweb.confirm import ask, confirmed, done
from adminweb.forms import FieldErrors, date_value, whole_number
from adminweb.views import panel_page
from programmes import editing, services
from programmes.models import EligibleWorker, Programme, ProgrammeBusiness
from yawmiyati.request_ip import client_ip

IMPORT_HELD = "adminweb_eligible_import"
IMPORT_MAX_BYTES = 2 * 1024 * 1024
IMPORT_SECONDS = 30 * 60


def _programme(pk):
    p = Programme.objects.select_related("institution").filter(pk=pk).first()
    if p is None:
        raise Http404
    return p


def _ctx(ctx, programme):
    from adminweb.programmes import _tabs
    ctx["programme"] = programme
    return _tabs(ctx, "programmes")


# ── businesses ──────────────────────────────────────────────────────────────────

@panel_page("programme_businesses", section="programmes")
def businesses(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    programme = _programme(pk)
    here = reverse("adminweb:programme-businesses", args=[pk])
    ctx.update(error=None, ask=None, errors=FieldErrors(), values={})
    action = request.POST.get("action") if request.method == "POST" else None
    membership = None
    if action in ("leave", "cap", "remove"):
        membership = ProgrammeBusiness.objects.select_related("business", "programme").filter(
            pk=request.POST.get("membership") or 0, programme=programme).first() \
            if str(request.POST.get("membership", "")).isdigit() else None
        if membership is None:
            raise Http404

    if action == "add":
        ctx["values"] = request.POST
        business = BusinessProfile.objects.filter(pk=request.POST.get("business") or 0).first() \
            if str(request.POST.get("business", "")).isdigit() else None
        errors = ctx["errors"]
        if business is None:
            errors.add("business", t["field_errors"]["required"])
        try:
            joined_on = date_value(request.POST.get("joined_on")) or programme.start_date
        except ValueError:
            errors.add("joined_on", t["field_errors"]["date"])
        try:
            cap = whole_number(request.POST.get("weekly_cap"), low=1, high=7 * 50)
        except ValueError:
            errors.add("weekly_cap", t["field_errors"]["number"])
        if not errors:
            if ProgrammeBusiness.objects.filter(programme=programme, business=business).exists():
                errors.add("business", t["business_in_programme"])
            else:
                try:
                    with transaction.atomic():
                        m = services.add_business(programme, business, joined_on, actor=admin)
                        if cap is not None and cap != m.weekly_cap:  # its own cap, set as it joins (no day yet)
                            services.audit(admin, "programme_business_cap_changed", "ProgrammeBusiness", m.pk,
                                           ip=client_ip(request), programme_id=programme.pk,
                                           business_id=business.pk, changes={"weekly_cap": [str(m.weekly_cap), str(cap)]})
                            m.weekly_cap = cap
                            m.save(update_fields=["weekly_cap"])
                except ValueError as exc:
                    errors.add("business", str(exc))
                else:
                    return done(request, here, t["business_added"].format(name=business.legal_name))

    if action == "cap":
        try:
            cap = whole_number(request.POST.get("weekly_cap"), low=1, high=7 * 50)
        except ValueError:
            ctx["error"] = t["field_errors"]["number"]
        else:
            try:
                effective = editing.change_business_cap(membership, cap, actor=admin, ip=client_ip(request))
            except editing.EditError as exc:
                ctx["error"] = exc.detail
            else:
                return done(request, here, t["cap_changed_from"].format(week=fmt.date(effective)) if effective
                            else t["cap_changed"])

    if action == "leave":
        try:
            left_on = date_value(request.POST.get("left_on")) or timezone.localdate()
        except ValueError:
            ctx["error"] = t["field_errors"]["date"]
        else:
            what = f"membership:{membership.pk}:leave:{left_on}"
            if request.POST.get("confirm") != "1":
                ctx["ask"] = {"action": "leave", "token": ask(request, what), "button": t["do_leave"],
                              "fields": {"membership": membership.pk, "left_on": left_on.isoformat()},
                              "question": t["ask_leave"].format(name=membership.business.legal_name,
                                                                date=fmt.date(left_on))}
            elif not confirmed(request, what):
                return done(request, here, t["already_done"], "warn")
            else:
                try:
                    editing.leave(membership, left_on, actor=admin, ip=client_ip(request))
                except editing.EditError as exc:
                    ctx["error"] = exc.detail
                else:
                    return done(request, here, t["business_left"].format(name=membership.business.legal_name))

    if action == "remove":
        blocker = editing.removal_blocker(membership)
        what = f"membership:{membership.pk}:remove"
        if blocker:
            ctx["error"] = t["remove_blocked"][blocker]
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "remove", "token": ask(request, what), "button": t["do_remove_business"],
                          "fields": {"membership": membership.pk},
                          "question": t["ask_remove_business"].format(name=membership.business.legal_name)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            name = membership.business.legal_name
            editing.remove(membership, actor=admin, ip=client_ip(request))
            return done(request, here, t["business_removed"].format(name=name))

    taken = set(programme.memberships.values_list("business_id", flat=True))
    ctx.update(
        memberships=[{"pk": m.pk, "name": m.business.legal_name, "joined": fmt.date(m.joined_on),
                      "left": fmt.date(m.left_on) if m.left_on else "", "cap": m.weekly_cap or "",
                      "removable": editing.removal_blocker(m) is None}
                     for m in programme.memberships.select_related("business", "programme").order_by(
                         "business__legal_name")],
        candidates=[(b.pk, b.legal_name) for b in BusinessProfile.objects.filter(verification_status="APPROVED")
                    .exclude(pk__in=taken).order_by("legal_name")],
        today=timezone.localdate().isoformat(), start=programme.start_date.isoformat(),
        started=editing.has_started(programme),
        cap_note=t["cap_next_week"].format(week=fmt.date(editing.next_week())))
    status = 400 if ctx["error"] or ctx["errors"] else 200
    return render(request, "adminweb/programme_businesses.html", _ctx(ctx, programme), status=status)


# ── eligible workers ────────────────────────────────────────────────────────────

def _digest(text, programme_pk):
    return hashlib.sha256(f"{programme_pk}:{text}".encode()).hexdigest()


def _counts(fmt, result):
    s = result.summary
    return {"added": fmt.n(s["matched"] + s["not_registered_yet"]), "matched": fmt.n(s["matched"]),
            "skipped": fmt.n(s["already_listed"] + len(s["invalid_rows"])),
            "already": fmt.n(s["already_listed"]), "invalid_rows": [fmt.n(n) for n in s["invalid_rows"]]}


@panel_page("programme_eligible", section="programmes")
def eligible(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    programme = _programme(pk)
    here = reverse("adminweb:programme-eligible", args=[pk])
    ctx.update(error=None, ask=None, errors=FieldErrors(), values={}, preview=None, report=None)
    action = request.POST.get("action") if request.method == "POST" else None

    if action == "add":
        ctx["values"] = request.POST
        # Spaces and dashes typed by hand are dropped (and Arabic digits read): the number is then normalised and
        # hashed by import_workers itself, so the fingerprint is the one an import of the same number makes.
        phone = "".join(str(unicodedata.decimal(ch, ch)) for ch in request.POST.get("phone", "")
                        if ch not in " -\u00a0")
        if not phone:
            ctx["errors"].add("phone", t["field_errors"]["required"])
        else:
            try:
                result = services.add_eligible_worker(programme, phone, request.POST.get("ref", "").strip()[:100],
                                                      actor=admin, ip=client_ip(request))
            except ImproperlyConfigured:
                ctx["error"] = t["eligibility_key_missing"]
            else:
                s = result.summary
                if s["invalid_rows"]:
                    ctx["errors"].add("phone", t["phone_invalid"])
                elif s["already_listed"]:
                    ctx["errors"].add("phone", t["already_listed"])
                else:
                    return done(request, here, t["eligible_added_matched"] if s["matched"] else t["eligible_added"])

    if action == "preview":
        upload = request.FILES.get("file")
        if upload is None:
            ctx["error"] = t["choose_csv"]
        elif upload.size > IMPORT_MAX_BYTES:
            ctx["error"] = t["csv_too_big"]
        else:
            try:
                text = upload.read().decode("utf-8-sig")
                result = services.preview_import(programme, text)
            except UnicodeDecodeError:
                ctx["error"] = t["csv_not_utf8"]
            except ImproperlyConfigured:
                ctx["error"] = t["eligibility_key_missing"]
            except ValueError:
                ctx["error"] = t["csv_needs_phone"]
            else:
                digest = _digest(text, programme.pk)
                request.session[IMPORT_HELD] = {"text": text, "programme": programme.pk, "digest": digest,
                                                "at": time.time()}
                ctx["preview"] = {"digest": digest, **_counts(fmt, result)}

    if action == "import":
        held = request.session.get(IMPORT_HELD)
        if not isinstance(held, dict) or held.get("digest") != request.POST.get("digest") \
                or held.get("programme") != programme.pk or time.time() - held.get("at", 0) > IMPORT_SECONDS \
                or _digest(held.get("text", ""), programme.pk) != held.get("digest"):
            request.session.pop(IMPORT_HELD, None)
            ctx["error"] = t["import_expired"]
        else:
            request.session.pop(IMPORT_HELD, None)  # one import per preview
            result = services.import_workers(programme, held["text"], actor=admin, ip=client_ip(request))
            ctx["report"] = _counts(fmt, result)

    if action == "remove":
        row = EligibleWorker.objects.filter(pk=request.POST.get("eligible") or 0, programme=programme).first() \
            if str(request.POST.get("eligible", "")).isdigit() else None
        if row is None:
            raise Http404
        label = f"{t['worker_word']} {fmt.n(row.pseudonym)}"
        what = f"eligible:{row.pk}:remove"
        if row.worker_id is not None or row.via_task:
            ctx["error"] = t["eligible_matched_stays"]
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "remove", "token": ask(request, what), "button": t["do_remove_eligible"],
                          "fields": {"eligible": row.pk},
                          "question": t["ask_remove_eligible"].format(name=label, ref=row.reference or "—")}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            services.remove_eligible_worker(row, actor=admin, ip=client_ip(request))
            return done(request, here, t["eligible_removed"].format(name=label))

    rows = programme.eligible_workers.order_by("-created_at")
    ctx.update(rows=[{"pk": e.pk, "name": f"{t['worker_word']} {fmt.n(e.pseudonym)}", "ref": e.reference,
                      "status": "via_task" if e.via_task else ("matched" if e.worker_id else "waiting"),
                      "added": fmt.date(timezone.localtime(e.created_at).date())} for e in rows[:500]],
               total=fmt.n(rows.count()))
    status = 400 if ctx["error"] or ctx["errors"] else 200
    return render(request, "adminweb/programme_eligible.html", _ctx(ctx, programme), status=status)
