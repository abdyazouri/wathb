"""«حساب المؤسسة» pages for qualifications (docs/PLACEMENTS.md, section 7), on the /org/ page rules (programmes.views):
the member's role is checked on the server, every view is audited, phones and wallets never appear.

- workers/<eligible>/qualification/   (MANAGER, ME) a listed worker's qualification, trust levels, the document when
                                       uploads are on, and «رأيت الشهادة»: mark it checked for this programme, or
                                       remove the mark.
- workers/<eligible>/qualification/document/  (MANAGER, ME) the uploaded file, only for a worker on this
                                       institution's list.
- candidates/                          (MANAGER) workers who consented to be visible as candidates, not yet on the
                                       list of this placement programme; ticking adds them through the eligible-worker
                                       service. In registration order, never ordered by any qualification field.
Every page answers 404 while PLACEMENTS_ENABLED is off."""
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from observers.audit import client_ip
from placements import services
from placements.models import Speciality
from programmes.models import EligibleWorker, MemberRole
from programmes.views import log, org_page, worker_label

M, ME = MemberRole.MANAGER, MemberRole.ME


def _gate():
    if not services.enabled():
        raise Http404


def _listed(programme, pk):
    """The eligible row of this programme, linked to a registered worker."""
    eligible = (EligibleWorker.objects.filter(programme=programme, pk=pk, via_task=False, worker__isnull=False)
                .select_related("worker__worker_profile").first())
    if eligible is None:
        raise Http404
    return eligible


def _qualification_rows(t, fmt, q, lang):
    linked = services.reference_business(q)
    rows = [(t["q_education"], t["education_levels"].get(q.education_level, q.education_level)),
            (t["q_speciality"], (q.speciality.name_en if lang == "en" else q.speciality.name_ar) if q.speciality else t["q_none"]),
            (t["q_graduation_year"], fmt.n(q.graduation_year) if q.graduation_year else t["q_none"]),
            (t["q_years"], fmt.n(q.years_experience) if q.years_experience is not None else t["q_none"]),
            (t["q_syndicate"], " ".join(x for x in (q.syndicate_name, q.syndicate_number) if x) or t["q_none"]),
            (t["q_reference"], (q.reference_name or t["q_none"]) + (f" ({t['q_reference_linked']}: {linked.legal_name})" if linked else ""))]
    return rows


@org_page("workers")
def qualification(request, member, programme, ctx, pk):
    _gate()
    t, fmt = ctx["t"], ctx["fmt"]
    eligible = _listed(programme, pk)
    worker = eligible.worker
    q = services.worker_qualification_for(worker)
    ctx.update(label=worker_label(programme, t, fmt, eligible, worker), eligible=eligible, error=None, notice=None,
               can_check=member.role in services.REVIEWING_ROLES)
    if request.method == "POST":
        action = request.POST.get("action")
        if not ctx["can_check"] or q is None:
            log(request, "org_qualification_action_denied", role=member.role, action=action)
            return render(request, "programmes/forbidden.html", ctx, status=403)
        if action == "check":
            services.mark_checked(q, programme, member.user, note=request.POST.get("note", "").strip(),
                                  ip=client_ip(request))
            request.session["org_notice"] = t["q_checked_done"]
            return redirect(reverse("programmes:qualification", args=[pk]))
        if action == "uncheck":
            services.unmark_checked(q, programme, member.user, ip=client_ip(request))
            request.session["org_notice"] = t["q_uncheck_done"]
            return redirect(reverse("programmes:qualification", args=[pk]))
    ctx["notice"] = request.session.pop("org_notice", None)
    if q is None:
        ctx.update(has_qualification=False, rows=[], check=None, document=None, trust=None)
        return render(request, "programmes/qualification.html", ctx)
    trust = services.trust(q, programme)
    check = q.checks.filter(programme=programme).select_related("checked_by").first()
    ctx.update(
        has_qualification=True, rows=_qualification_rows(t, fmt, q, ctx["lang"]),
        trust={"declared": t["trust_declared"], "proven": t["trust_proven"].format(n=fmt.n(trust["proven_by_work_days"])),
               "checked": check is not None},
        check={"at": fmt.date(check.checked_at.date()), "by": t["checker"].get(services._checker_role(check.checked_by), ""),
               "note": check.note} if check else None,
        document={"name": q.document_name, "uploaded": fmt.date(q.document_uploaded_at.date()) if q.document_uploaded_at else "",
                  "url": reverse("programmes:qualification-document", args=[pk])}
        if (q.document and services.documents_enabled()) else None,
        documents_enabled=services.documents_enabled())
    return render(request, "programmes/qualification.html", ctx)


@org_page("workers")
def qualification_document(request, member, programme, ctx, pk):
    _gate()
    eligible = _listed(programme, pk)
    q = services.worker_qualification_for(eligible.worker)
    if member.role not in services.REVIEWING_ROLES or not services.member_may_review(member, eligible.worker):
        log(request, "org_document_denied", role=member.role)
        return render(request, "programmes/forbidden.html", ctx, status=403)
    if q is None or not q.document or not services.documents_enabled():
        raise Http404
    services.audit(member.user, "qualification_document_viewed", "WorkerQualification", q.pk, ip=client_ip(request),
                   viewer="institution", programme_id=programme.pk)
    return FileResponse(q.document.open("rb"), content_type=q.document_content_type)


@org_page("candidates")
def candidates(request, member, programme, ctx):
    _gate()
    t, fmt = ctx["t"], ctx["fmt"]
    if not services.candidates_available(programme):
        raise Http404
    speciality = None
    wanted = request.GET.get("speciality", "")
    if wanted:
        speciality = Speciality.objects.filter(code=wanted).first()
    ctx["notice"] = request.session.pop("org_notice", None)
    if request.method == "POST":
        ids = []
        for raw in request.POST.getlist("worker"):
            try:
                import uuid
                ids.append(uuid.UUID(raw))
            except (ValueError, AttributeError):
                continue
        added = services.tick_candidates(programme, ids, member.user, ip=client_ip(request))
        request.session["org_notice"] = t["candidates_added"].format(n=fmt.n(len(added)))
        return redirect(reverse("programmes:candidates"))
    pool = services.candidate_pool(programme, speciality)
    lang = ctx["lang"]
    rows = []
    for q in pool:
        trust = services.trust(q)
        profile = getattr(q.worker, "worker_profile", None)
        rows.append({"id": str(q.worker_id), "name": profile.full_name if profile else "", "city": profile.location_city if profile else "",
                     "speciality": (q.speciality.name_en if lang == "en" else q.speciality.name_ar) if q.speciality else t["q_none"],
                     "education": t["education_levels"].get(q.education_level, q.education_level),
                     "years": fmt.n(q.years_experience) if q.years_experience is not None else t["q_none"],
                     "checked": fmt.n(len(trust["document_checked"])), "proven": fmt.n(trust["proven_by_work_days"])})
    ctx.update(rows=rows, specialities=services.speciality_options(lang), chosen=wanted,
               candidates_line=t["candidates_line"].format(n=fmt.n(len(rows))))
    return render(request, "programmes/candidates.html", ctx)


# ── phase 2: the programme's placements and seats, read-only (section 8) ───────────

@org_page("placements")
def placements_page(request, member, programme, ctx):
    _gate()
    if not services.candidates_available(programme):
        raise Http404
    t, fmt = ctx["t"], ctx["fmt"]
    from placements import days as day_rules
    from placements.models import Placement
    from programmes.models import EligibleWorker
    by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
    rows = []
    for p in Placement.objects.filter(programme=programme).select_related("business").prefetch_related("seats__worker").order_by("start_date", "pk"):
        seats = []
        for s in p.seats.all():
            counts = {"generated": 0, "attended": 0, "recorded": 0}
            for d in day_rules.seat_days(s):
                counts["generated"] += 1
                counts["attended"] += d["state"] in (day_rules.ATTENDED, day_rules.DONE, day_rules.RECORDED, day_rules.VERIFIED)
                counts["recorded"] += d["state"] in (day_rules.RECORDED, day_rules.VERIFIED)
            seats.append({"label": worker_label(programme, t, fmt, by_worker.get(s.worker_id), s.worker),
                          "status": t["seat_statuses"].get(s.status, s.status),
                          "generated": fmt.n(counts["generated"]), "attended": fmt.n(counts["attended"]),
                          "recorded": fmt.n(counts["recorded"])})
        rows.append({"title": p.title, "host": p.business.legal_name, "dates": fmt.period(p.start_date, p.end_date),
                     "days_per_week": fmt.n(len(p.weekdays)), "wage": fmt.money(p.daily_wage),
                     "seats": f"{fmt.n(sum(1 for s in p.seats.all() if s.status in ('ACCEPTED', 'ACTIVE', 'PAUSED_UNPAID')))} / {fmt.n(p.seat_count)}",
                     "status": t["placement_statuses"].get(p.status, p.status), "seat_rows": seats})
    ctx.update(rows=rows)
    return render(request, "programmes/placements.html", ctx)
