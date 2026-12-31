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
import datetime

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
    from placements import periods
    from placements.models import Placement
    from programmes.models import EligibleWorker
    by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
    rows = []
    for p in Placement.objects.filter(programme=programme).select_related("business").prefetch_related("seats__worker", "seats__absences", "seats__period_pays").order_by("start_date", "pk"):
        seats = []
        for s in p.seats.all():
            counts = {"generated": 0, "attended": 0, "recorded": 0}
            for d in day_rules.seat_days(s):
                counts["generated"] += 1
                counts["attended"] += d["state"] in (day_rules.ATTENDED, day_rules.DONE, day_rules.RECORDED, day_rules.VERIFIED)
                counts["recorded"] += d["state"] in (day_rules.RECORDED, day_rules.VERIFIED)
            absences = list(s.absences.all())
            pays = []
            for pp in s.period_pays.all():
                periods.refresh_status(pp)
                pp.refresh_from_db()
                wages = list(periods.covered_wages(pp))
                disputes = [periods.dispute_summary(w) for w in wages]
                disputes = [d for d in disputes if d]
                if any(d["status"] in ("OPEN", "IN_REVIEW") for d in disputes):
                    dispute = t["dispute_outcomes"]["open"]
                elif disputes:
                    dispute = t["dispute_outcomes"]["verified" if all(d["outcome"] == "verified" for d in disputes) else "rejected"]
                else:
                    dispute = ""
                pays.append({"period": fmt.period(pp.period_start, pp.period_end), "n": fmt.n(pp.days.count()),
                             "amount": fmt.money(pp.total_amount), "due": fmt.date(pp.effective_due_date),
                             "status": t["period_pay_statuses"].get(pp.status, pp.status),
                             "late": fmt.date(pp.late_since) if pp.late_since else "", "dispute": dispute})
            seats.append({"period_pays": pays, "label": worker_label(programme, t, fmt, by_worker.get(s.worker_id), s.worker),
                          "status": t["seat_statuses"].get(s.status, s.status),
                          "generated": fmt.n(counts["generated"]), "attended": fmt.n(counts["attended"]),
                          "recorded": fmt.n(counts["recorded"]), "absent": fmt.n(len(absences)),
                          "excused": fmt.n(sum(1 for a in absences if a.excused)),
                          "end_reason": s.end_reason if s.status in ("WITHDRAWN", "TERMINATED") else "",
                          "excuses": [{"day": fmt.date(a.work_date), "kind": t["excuse_kinds"].get(a.excuse_kind, a.excuse_kind),
                                       "note": a.excuse_note} for a in absences if a.excused]})
        rows.append({"title": p.title, "host": p.business.legal_name, "dates": fmt.period(p.start_date, p.end_date),
                     "days_per_week": fmt.n(len(p.weekdays)), "wage": fmt.money(p.daily_wage),
                     "seats": f"{fmt.n(sum(1 for s in p.seats.all() if s.status in ('ACCEPTED', 'ACTIVE', 'PAUSED_UNPAID')))} / {fmt.n(p.seat_count)}",
                     "status": t["placement_statuses"].get(p.status, p.status), "seat_rows": seats})
    ctx.update(rows=rows)
    return render(request, "programmes/placements.html", ctx)


# ── phase 3: absences, excuses, termination requests, withdrawals (section 9) ─────

@org_page("requests")
def termination_requests(request, member, programme, ctx):
    """«طلبات الإنهاء»: the hosts' requests to end a seat, with the seat's absent days and excuses. MANAGER and ME read;
    only MANAGER decides (POST action=approve|refuse, request=<id>, note?)."""
    _gate()
    if not services.candidates_available(programme):
        raise Http404
    t, fmt = ctx["t"], ctx["fmt"]
    from placements import ending
    from placements.models import TerminationRequest, TerminationRequestStatus
    if request.method == "POST":
        if member.role != M:
            log(request, "org_decision_denied", role=member.role)
            return render(request, "programmes/forbidden.html", ctx, status=403)
        action = request.POST.get("action")
        req = TerminationRequest.objects.filter(pk=request.POST.get("request", "0") or 0,
                                                seat__placement__programme=programme).first()
        if req is None or action not in ("approve", "refuse"):
            raise Http404
        try:
            ending.decide_termination(req, member, action == "approve", note=request.POST.get("note", ""), ip=client_ip(request))
            request.session["org_notice"] = t["request_approved_done"] if action == "approve" else t["request_refused_done"]
        except ending.EndingError as exc:
            request.session["org_notice"] = exc.detail
        return redirect(reverse("programmes:termination-requests"))
    ctx["notice"] = request.session.pop("org_notice", None)
    by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
    rows = []
    qs = (TerminationRequest.objects.filter(seat__placement__programme=programme)
          .select_related("seat__placement__business", "seat__worker", "decided_by").prefetch_related("seat__absences"))
    for r in qs:
        seat = r.seat
        rows.append({
            "id": r.pk, "title": seat.placement.title, "host": seat.placement.business.legal_name,
            "worker": worker_label(programme, t, fmt, by_worker.get(seat.worker_id), seat.worker),
            "absent_days": "، ".join(fmt.date(datetime.date.fromisoformat(d)) for d in (r.absent_days or [])),
            "n": fmt.n(len(r.absent_days or [])), "reason": r.reason or t["no_reason"],
            "status": t["request_statuses"].get(r.status, r.status), "when": fmt.date(r.created_at.date()),
            "pending": r.status == TerminationRequestStatus.PENDING,
            "decided": (f"{fmt.date(r.decided_at.date())}" + (f" · {r.decision_note}" if r.decision_note else "")) if r.decided_at else "",
            "seat_status": t["seat_statuses"].get(seat.status, seat.status),
            "excuses": [{"day": fmt.date(a.work_date), "kind": t["excuse_kinds"].get(a.excuse_kind, a.excuse_kind), "note": a.excuse_note}
                        for a in seat.absences.all() if a.excused],
        })
    ctx.update(rows=rows, can_decide=member.role == M, threshold=fmt.n(programme.absence_threshold_days))
    return render(request, "programmes/termination_requests.html", ctx)


# ── phase 5: extensions of the pay due date (section 11) ─────────────────────────

@org_page("extensions")
def extension_requests(request, member, programme, ctx):
    """«طلبات التمديد»: every request to pay a period later and its decision, Wathb's included. MANAGER, ME and
    FINANCE read; only MANAGER decides a non-technical or rerouted one (POST action=approve|refuse, request=<id>, note?)."""
    _gate()
    if not services.candidates_available(programme):
        raise Http404
    t, fmt = ctx["t"], ctx["fmt"]
    from placements import extensions
    from placements.models import PayExtensionRequest
    if request.method == "POST":
        if member.role != M:
            log(request, "org_decision_denied", role=member.role)
            return render(request, "programmes/forbidden.html", ctx, status=403)
        action = request.POST.get("action")
        req = PayExtensionRequest.objects.filter(pk=request.POST.get("request", "0") or 0,
                                                 period_pay__seat__placement__programme=programme).first()
        if req is None or action not in ("approve", "refuse"):
            raise Http404
        try:
            extensions.institution_decide(req, member, action == "approve", note=request.POST.get("note", ""), ip=client_ip(request))
            request.session["org_notice"] = t["extension_approved_done"] if action == "approve" else t["extension_refused_done"]
        except extensions.ExtensionError as exc:
            request.session["org_notice"] = exc.detail
        return redirect(reverse("programmes:extension-requests"))
    ctx["notice"] = request.session.pop("org_notice", None)
    by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
    rows = []
    for r in PayExtensionRequest.objects.filter(period_pay__seat__placement__programme=programme).select_related(
            "period_pay__seat__placement__business", "period_pay__seat__worker"):
        pp = r.period_pay
        decided = ""
        if r.decided_at:
            decided = f"{t['decided_as'][r.decided_as]} · {fmt.date(r.decided_at.date())}" + (f" · {r.decision_note}" if r.decision_note else "")
        elif r.rerouted_at:
            decided = f"{t['extension_statuses']['REROUTED']} · {fmt.date(r.rerouted_at.date())}"
        rows.append({
            "id": r.pk, "title": pp.seat.placement.title, "host": pp.seat.placement.business.legal_name,
            "worker": worker_label(programme, t, fmt, by_worker.get(pp.seat.worker_id), pp.seat.worker),
            "period": fmt.period(pp.period_start, pp.period_end), "amount": fmt.money(pp.total_amount),
            "reason": t["extension_reasons"].get(r.reason_kind, r.reason_kind), "technical": r.technical, "note": r.note,
            "from_due": fmt.date(r.from_due_date), "until": fmt.date(r.requested_until), "days": fmt.n(r.days_requested),
            "status": t["extension_statuses"].get(r.status, r.status), "when": fmt.date(r.created_at.date()),
            "decider": t["deciders"][r.decider], "decided": decided,
            "can_decide": member.role == M and r.status in ("PENDING", "REROUTED") and r.decider == "INSTITUTION",
        })
    st = extensions.stats(programme)["totals"]
    ctx.update(rows=rows, can_decide=member.role == M, max_days=fmt.n(extensions.MAX_EXTENSION_DAYS),
               stats_line=t["extension_stats_line"].format(n=fmt.n(st["requests"]), approved=fmt.n(st["approved"]),
                                                          refused=fmt.n(st["refused"]), pending=fmt.n(st["pending"]),
                                                          days=fmt.n(st["days_granted"])))
    return render(request, "programmes/extension_requests.html", ctx)
