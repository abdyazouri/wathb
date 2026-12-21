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
    ctx.update(kinds=InstitutionKind.choices,
               rows=[{"url": reverse("adminweb:institution", args=[i.pk]), "name": i.name,
                      "kind": i.get_kind_display(), "members": ctx["fmt"].n(i.members_count),
                      "programmes": ctx["fmt"].n(i.programmes_count)} for i in rows])
    return render(request, "adminweb/institutions.html", _tabs(ctx, "institutions"),
                  status=400 if ctx["error"] else 200)


@panel_page("institution", section="institutions")
def institution(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    inst = Institution.objects.filter(pk=pk).first()
    if inst is None:
        raise Http404
    ctx.update(error=None, link=None, values={})
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "member":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        role, language = request.POST.get("role", ""), request.POST.get("language") or ObserverLanguage.ARABIC
        ctx["values"] = request.POST
        if not name or "@" not in email or role not in MemberRole.values or language not in ObserverLanguage.values:
            ctx["error"] = t["member_fields_required"]
        else:
            try:
                member, link = services.create_member(institution=inst, name=name[:200], email=email, role=role,
                                                      language=language, actor=admin)
            except ValueError:
                ctx["error"] = t["email_taken"]
            else:  # shown on this answer only
                ctx["link"] = {"for": member.display_name, "url": link, "hours": fmt.n(LINK_VALID_HOURS)}
                ctx["values"] = {}
    if action == "link":
        member = InstitutionMember.objects.select_related("user").filter(pk=request.POST.get("member") or 0,
                                                                         institution=inst).first() \
            if str(request.POST.get("member", "")).isdigit() else None
        if member is None:
            raise Http404
        link = services.issue_member_link(member, admin, ip=client_ip(request))
        ctx["link"] = {"for": member.display_name, "url": link, "hours": fmt.n(LINK_VALID_HOURS)}
    members = inst.members.select_related("user").order_by("role", "display_name")
    ctx.update(institution={"name": inst.name, "kind": inst.get_kind_display(), "notes": inst.notes},
               roles=MemberRole.choices, languages=ObserverLanguage.choices,
               members=[{"pk": m.pk, "name": m.display_name, "email": m.user.email, "role": m.get_role_display(),
                         "language": m.get_language_display(), "active": m.user.is_active,
                         "has_password": m.user.has_usable_password()} for m in members],
               programmes=[{"url": reverse("adminweb:programme", args=[p.pk]), "name": p.name,
                            "dates": fmt.period(p.start_date, p.end_date)}
                           for p in inst.programmes.order_by("-start_date", "name")])
    return render(request, "adminweb/institution.html", _tabs(ctx, "institutions"),
                  status=400 if ctx["error"] else 200)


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
    ctx.update(levels=ObserverLevel.choices, languages=ObserverLanguage.choices,
               businesses=list(BusinessProfile.objects.filter(verification_status="APPROVED")
                               .order_by("legal_name").values_list("pk", "legal_name")),
               rows=[{"pk": o.pk, "name": o.display_name, "organisation": o.organisation, "email": o.user.email,
                      "level": o.level, "level_label": o.get_level_display(), "language": o.get_language_display(),
                      "expires": fmt.date(o.expires_at), "expires_iso": o.expires_at.isoformat(),
                      "active": o.user.is_active, "usable": o.is_usable,
                      "scope": t["scope_all"] if o.scope.all_businesses
                      else t["scope_some"].format(n=fmt.n(o.scope.businesses.count())),
                      "period": fmt.period(o.scope.start_date, o.scope.end_date)
                      if o.scope.start_date and o.scope.end_date else ""} for o in rows])
    return render(request, "adminweb/observers.html", _tabs(ctx, "observers"), status=400 if ctx["error"] else 200)
