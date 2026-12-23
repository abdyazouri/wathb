"""«المؤسسات والمراقبون» in the admin web panel: what the admin API already allows, through the same functions
(programmes.services, observers.admin_actions) and, for observers, the API's own serializers for the form, so every
action writes the same audit event and is checked by the same rules.

- Institutions: the list, adding one, its members and programmes, adding a member, a member's new link.
- Observers (the T4P observer accounts): the list, adding one, changing the end date or the level, deactivating
  (asks first, with the name) or reactivating, a new link.
- A one-time set-password link is shown on that answer only (no redirect), never kept in the session or the log.
"""
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from accounts.models import BusinessProfile
from adminweb.confirm import ask, confirmed, done
from adminweb.i18n import choice
from adminweb.forms import FieldErrors, version
from adminweb.views import panel_page
from observers import admin_actions as observer_actions
from observers.api import ObserverCreateSerializer, ObserverUpdateSerializer
from observers.models import ObserverLanguage, ObserverLevel, ObserverProfile
from programmes import services
from programmes.models import Institution, InstitutionKind, InstitutionMember, MemberRole
from yawmiyati.request_ip import client_ip

TABS = [("institutions", "adminweb:institutions"), ("observers", "adminweb:observers")]
LINK_VALID_HOURS = 48


def _tabs(ctx, current):
    ctx["tabs"] = [{"name": n, "label": ctx["t"]["institution_tabs"][n], "url": reverse(u), "current": n == current}
                   for n, u in TABS]
    return ctx


# ── institutions ────────────────────────────────────────────────────────────────

@panel_page("institutions", section="institutions")
def institutions(request, admin, ctx):
    t = ctx["t"]
    ctx.update(error=None, values={})
    if request.method == "POST":
        name, kind = request.POST.get("name", "").strip(), request.POST.get("kind", "")
        ctx["values"] = request.POST
        if not name or len(name) > 200:
            ctx["error"] = t["institution_name_required"]
        elif kind not in InstitutionKind.values:
            ctx["error"] = t["institution_kind_unknown"]
        else:
            institution = services.create_institution(name=name, kind=kind,
                                                      notes=request.POST.get("notes", "")[:2000], actor=admin)
            return done(request, reverse("adminweb:institution", args=[institution.pk]),
                        t["institution_created"].format(name=name))
    from django.db.models import Count
    rows = Institution.objects.annotate(members_count=Count("members", distinct=True),
                                        programmes_count=Count("programmes", distinct=True)).order_by("name")
    ctx.update(kinds=[(v, choice(t, InstitutionKind, v)) for v in InstitutionKind.values],
               rows=[{"url": reverse("adminweb:institution", args=[i.pk]), "name": i.name,
                      "kind": choice(t, InstitutionKind, i.kind), "members": ctx["fmt"].n(i.members_count),
                      "programmes": ctx["fmt"].n(i.programmes_count)} for i in rows])
    return render(request, "adminweb/institutions.html", _tabs(ctx, "institutions"),
                  status=400 if ctx["error"] else 200)


def _institution_stamp(inst):
    return version({"name": inst.name, "kind": inst.kind, "notes": inst.notes})


def _member_stamp(m):
    return version({"role": m.role, "display_name": m.display_name, "language": m.language,
                    "active": m.user.is_active})


def _member_values(post, t, errors):
    values = {"display_name": post.get("display_name", "").strip()[:200], "role": post.get("role", ""),
              "language": post.get("language") or ObserverLanguage.ARABIC}
    if not values["display_name"]:
        errors.add("display_name", t["field_errors"]["required"])
    if values["role"] not in MemberRole.values:
        errors.add("role", t["field_errors"]["choice"])
    if values["language"] not in ObserverLanguage.values:
        errors.add("language", t["field_errors"]["choice"])
    return values


@panel_page("institution", section="institutions")
def institution(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    inst = Institution.objects.filter(pk=pk).first()
    if inst is None:
        raise Http404
    here = reverse("adminweb:institution", args=[pk])
    ctx.update(error=None, link=None, values={}, errors=FieldErrors(), edit_values=None, edit_errors=FieldErrors(),
               ask=None, member_errors={})
    action = request.POST.get("action") if request.method == "POST" else None
    member = None
    if action in ("link", "member_edit", "member_remove"):
        member = InstitutionMember.objects.select_related("user").filter(pk=request.POST.get("member") or 0,
                                                                         institution=inst).first() \
            if str(request.POST.get("member", "")).isdigit() else None
        if member is None:
            raise Http404

    if action == "member":
        ctx["values"] = request.POST
        errors = ctx["errors"]
        values = _member_values(request.POST, t, errors)
        email = request.POST.get("email", "").strip().lower()
        if "@" not in email:
            errors.add("email", t["field_errors"]["email"])
        if not errors:
            try:
                member, link = services.create_member(institution=inst, name=values["display_name"], email=email,
                                                      role=values["role"], language=values["language"], actor=admin)
            except services.FundInstitutionError:
                ctx["error"] = t["fund_no_members"]
            except ValueError:
                errors.add("email", t["email_taken"])
            else:  # shown on this answer only
                ctx["link"] = {"for": member.display_name, "url": link, "hours": fmt.n(LINK_VALID_HOURS)}
                ctx["values"] = {}

    if action == "link" and not member.user.is_active:
        ctx["error"] = t["member_inactive_no_link"]
    elif action == "link":
        link = services.issue_member_link(member, admin, ip=client_ip(request))
        ctx["link"] = {"for": member.display_name, "url": link, "hours": fmt.n(LINK_VALID_HOURS)}

    if action == "member_edit":
        errors = FieldErrors()
        if request.POST.get("stamp") != _member_stamp(member):
            ctx["error"] = t["stale_form"]
        else:
            values = _member_values(request.POST, t, errors)
            if errors:
                ctx["member_errors"] = {member.pk: errors}
            else:
                changes = services.update_member(member, values, actor=admin, ip=client_ip(request))
                return done(request, here, t["member_saved"].format(name=member.display_name) if changes
                            else t["nothing_changed"], "ok" if changes else "warn")

    if action == "member_remove":
        what = f"member:{member.pk}:remove"
        if not member.user.is_active:
            return done(request, here, t["status_changed"], "warn")
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "member_remove", "token": ask(request, what), "button": t["do_remove_member"],
                          "fields": {"member": member.pk},
                          "question": t["ask_remove_member"].format(name=member.display_name, institution=inst.name)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            services.remove_member(member, actor=admin, ip=client_ip(request))
            return done(request, here, t["member_removed"].format(name=member.display_name))

    if action == "edit":
        errors = ctx["edit_errors"]
        ctx["edit_values"] = request.POST
        if request.POST.get("stamp") != _institution_stamp(inst):
            ctx["error"] = t["stale_form"]
            ctx["edit_values"] = None
        else:
            values = {"name": request.POST.get("name", "").strip(), "kind": request.POST.get("kind", ""),
                      "notes": request.POST.get("notes", "")[:2000]}
            if not values["name"] or len(values["name"]) > 200:
                errors.add("name", t["institution_name_required"])
            if values["kind"] not in InstitutionKind.values:
                errors.add("kind", t["institution_kind_unknown"])
            if not errors:
                try:
                    changes = services.update_institution(inst, values, actor=admin, ip=client_ip(request))
                except ValueError:
                    errors.add("kind", t["kind_locked"])
                else:
                    return done(request, here, t["institution_saved"].format(name=inst.name) if changes
                                else t["nothing_changed"], "ok" if changes else "warn")

    if action == "delete":
        blocker = services.institution_delete_blocker(inst)
        what = f"institution:{inst.pk}:delete"
        if blocker:
            ctx["error"] = t["delete_blocked"][blocker]
        elif request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "delete", "token": ask(request, what), "button": t["do_delete_institution"],
                          "question": t["ask_delete_institution"].format(name=inst.name)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            name = inst.name
            services.delete_institution(inst, actor=admin, ip=client_ip(request))
            return done(request, reverse("adminweb:institutions"), t["institution_deleted"].format(name=name))

    members = inst.members.select_related("user").order_by("role", "display_name")
    blocker = services.institution_delete_blocker(inst)
    ctx.update(institution={"pk": inst.pk, "name": inst.name, "kind": choice(t, InstitutionKind, inst.kind), "notes": inst.notes,
                            "kind_value": inst.kind, "stamp": _institution_stamp(inst),
                            "kind_locked": inst.programmes.exists()},
               edit_values=ctx["edit_values"] or {"name": inst.name, "kind": inst.kind, "notes": inst.notes},
               kinds=[(v, choice(t, InstitutionKind, v)) for v in InstitutionKind.values], delete_blocked=t["delete_blocked"][blocker] if blocker else "",
               roles=[(v, choice(t, MemberRole, v)) for v in MemberRole.values],
               languages=[(v, choice(t, ObserverLanguage, v)) for v in ObserverLanguage.values],
               members=[{"pk": m.pk, "name": m.display_name, "email": m.user.email, "role": choice(t, MemberRole, m.role),
                         "role_value": m.role, "language": choice(t, ObserverLanguage, m.language), "language_value": m.language,
                         "active": m.user.is_active, "has_password": m.user.has_usable_password(),
                         "stamp": _member_stamp(m), "errors": ctx["member_errors"].get(m.pk, {})}
                        for m in members],
               programmes=[{"url": reverse("adminweb:programme", args=[p.pk]), "name": p.name,
                            "dates": fmt.period(p.start_date, p.end_date)}
                           for p in inst.programmes.order_by("-start_date", "name")],
               new_programme_url=reverse("adminweb:programme-new") + f"?institution={inst.pk}")
    bad = ctx["error"] or ctx["errors"] or ctx["edit_errors"] or ctx["member_errors"]
    return render(request, "adminweb/institution.html", _tabs(ctx, "institutions"), status=400 if bad else 200)


# ── observers ───────────────────────────────────────────────────────────────────

def _errors(serializer):
    return "؛ ".join(f"{field}: {' '.join(str(m) for m in messages)}" for field, messages in serializer.errors.items())


@panel_page("observers", section="institutions")
def observers(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    here = reverse("adminweb:observers")
    ctx.update(error=None, ask=None, link=None, values={})
    action = request.POST.get("action") if request.method == "POST" else None
    profile = None
    if action in ("update", "deactivate", "activate", "link"):
        profile = ObserverProfile.objects.select_related("user", "scope").filter(
            pk=request.POST.get("observer") or 0).first() if str(request.POST.get("observer", "")).isdigit() else None
        if profile is None:
            raise Http404

    if action == "create":
        p = request.POST
        data = {k: p.get(k, "").strip() for k in ("name", "organisation", "email", "level", "language", "expires_at")}
        data["business_ids"] = [int(i) for i in p.getlist("business_ids") if i.isdigit()]
        for k in ("start_date", "end_date"):
            data[k] = p.get(k) or None
        s = ObserverCreateSerializer(data=data)
        ctx["values"] = p
        if not s.is_valid():
            ctx["error"] = _errors(s)
        else:
            try:
                created, link = observer_actions.create(s.validated_data, admin, ip=client_ip(request))
            except ValueError:
                ctx["error"] = t["email_taken"]
            else:  # shown on this answer only
                ctx["link"] = {"for": created.display_name, "url": link, "hours": fmt.n(LINK_VALID_HOURS)}
                ctx["values"] = {}

    if action == "update":
        d = {k: request.POST.get(k) for k in ("expires_at", "level") if request.POST.get(k)}
        s = ObserverUpdateSerializer(data=d)
        if not d:
            ctx["error"] = t["nothing_to_change"]
        elif not s.is_valid():
            ctx["error"] = _errors(s)
        else:
            observer_actions.update(profile, s.validated_data, admin, ip=client_ip(request))
            return done(request, here, t["observer_updated"].format(name=profile.display_name))

    if action == "activate":
        if profile.user.is_active:
            return done(request, here, t["status_changed"], "warn")
        observer_actions.update(profile, {"is_active": True}, admin, ip=client_ip(request))
        return done(request, here, t["observer_activated"].format(name=profile.display_name))

    if action == "deactivate":
        what = f"observer:{profile.pk}:deactivate"
        if not profile.user.is_active:
            return done(request, here, t["status_changed"], "warn")
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "deactivate", "token": ask(request, what), "button": t["do_deactivate"],
                          "fields": {"observer": profile.pk},
                          "question": t["ask_deactivate"].format(name=profile.display_name,
                                                                 organisation=profile.organisation)}
        elif not confirmed(request, what):
            return done(request, here, t["already_done"], "warn")
        else:
            observer_actions.update(profile, {"is_active": False}, admin, ip=client_ip(request))
            return done(request, here, t["observer_deactivated"].format(name=profile.display_name))

    if action == "link":
        ctx["link"] = {"for": profile.display_name, "hours": fmt.n(LINK_VALID_HOURS),
                       "url": observer_actions.new_link(profile, admin, ip=client_ip(request))}

    rows = ObserverProfile.objects.select_related("user", "scope").order_by("-created_at")
    ctx.update(levels=[(v, choice(t, ObserverLevel, v)) for v in ObserverLevel.values],
               languages=[(v, choice(t, ObserverLanguage, v)) for v in ObserverLanguage.values],
               businesses=list(BusinessProfile.objects.filter(verification_status="APPROVED")
                               .order_by("legal_name").values_list("pk", "legal_name")),
               rows=[{"pk": o.pk, "name": o.display_name, "organisation": o.organisation, "email": o.user.email,
                      "level": o.level, "level_label": choice(t, ObserverLevel, o.level), "language": choice(t, ObserverLanguage, o.language),
                      "expires": fmt.date(o.expires_at), "expires_iso": o.expires_at.isoformat(),
                      "active": o.user.is_active, "usable": o.is_usable,
                      "scope": t["scope_all"] if o.scope.all_businesses
                      else t["scope_some"].format(n=fmt.n(o.scope.businesses.count())),
                      "period": fmt.period(o.scope.start_date, o.scope.end_date)
                      if o.scope.start_date and o.scope.end_date else ""} for o in rows])
    return render(request, "adminweb/observers.html", _tabs(ctx, "observers"), status=400 if ctx["error"] else 200)
