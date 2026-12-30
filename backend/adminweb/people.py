"""«الناس» in the admin web panel: workers and businesses, with the actions the app has, through the same functions
as the app's API, so each writes the same audit event with the same fields.

- Shown: what the app's admin screens show, no more. A worker: name, verified or not, phone, city; «محفظة الأجر»: the
  assignments whose wage is not declared paid yet (job, business, day, the frozen wallet). A business: the list's
  name, status, email and city; its page: trade name, registration number, email, city, address, contact name and
  phone, verification date, the reason it was stopped.
- Actions: a worker is verified, suspended, given a temporary password, or has the wallet on one assignment changed
  (reason required); a business is approved, rejected, suspended (reason required for both) or reactivated, by its
  status as in the app, or given a temporary password.
- An action that cannot simply be undone (suspending, rejecting, a temporary password, a wallet change) asks first,
  with the person's name in the question. The confirmation carries a one-time token kept in the session: a refresh
  or a second press does nothing. Other actions post, then redirect.
"""
import datetime

from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

from accounts import wage_wallet
from accounts.models import BusinessProfile, VerificationStatus, WalletProvider, WorkerProfile
from accounts.passwords import reset_password_by_admin
from accounts.utils import normalize_phone
from accounts.views import BUSINESS_ACTIONS, suspend_worker, verify_worker
from accounts.wage_wallet_api import PayeeWalletError, change_payee_wallet, payable_assignments
from adminweb.confirm import ask as _ask, confirmed as _confirmed, done as _done
from adminweb.i18n import provider as provider_label
from adminweb.views import panel_page
from yawmiyati.request_ip import client_ip

PER_PAGE = 25
# As the app (android AdminBusinessActions.forStatus): an approved business can only be suspended.
BUSINESS_CHOICES = {
    VerificationStatus.APPROVED: ["suspend"],
    VerificationStatus.REJECTED: ["approve"],
    VerificationStatus.SUSPENDED: ["approve"],
    VerificationStatus.PENDING: ["approve", "reject"],
}
NEEDS_REASON = {"reject", "suspend"}
ASKS_FIRST = {"suspend", "reject", "reset", "wallet"}


def local_phone(e164):
    """+970599123456 → 0599123456, as the app shows numbers."""
    return "0" + e164[4:] if e164 and e164[:4] in ("+970", "+972") else (e164 or "")


def _search_phone(q):
    digits = q.replace(" ", "")
    return digits.lstrip("0") if digits.isdigit() else q


def _hide_test(request):
    """«إخفاء حسابات الاختبار»: on unless the form turned it off (the checkbox sends "1" after a hidden "0")."""
    return request.GET.get("hide_test", "1") != "0"


def _page(request, rows):
    paginator = Paginator(rows, PER_PAGE)
    return paginator, paginator.get_page(request.GET.get("page"))


def _links(request, page, keep):
    from urllib.parse import urlencode

    def link(n):
        return "?" + urlencode({**keep, "page": n})
    return (link(page.previous_page_number()) if page.has_previous() else None,
            link(page.next_page_number()) if page.has_next() else None)


# ── workers ─────────────────────────────────────────────────────────────────────

@panel_page("workers", section="people")
def workers(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    q = request.GET.get("q", "").strip()[:100]
    verified = request.GET.get("verified", "")
    rows = WorkerProfile.objects.select_related("user").order_by("-id")
    hide_test = _hide_test(request)
    hidden = rows.filter(is_test=True).count() if hide_test else 0
    if hide_test:
        rows = rows.filter(is_test=False)
    if verified in ("yes", "no"):
        rows = rows.filter(user__is_verified=verified == "yes")
    if q:
        rows = rows.filter(Q(full_name__icontains=q) | Q(user__phone__icontains=_search_phone(q)))
    paginator, page = _page(request, rows)
    prev_url, next_url = _links(request, page, {k: v for k, v in {"q": q, "verified": verified,
                                                                  "hide_test": "" if hide_test else "0"}.items() if v})
    ctx.update(q=q, verified=verified, kind="workers", prev_url=prev_url, next_url=next_url, hide_test=hide_test,
               hidden_line=t["test_hidden"].format(n=fmt.n(hidden)) if hidden else "",
               page_line=t["people_page"].format(page=fmt.n(page.number), pages=fmt.n(paginator.num_pages),
                                                 count=fmt.n(paginator.count)),
               rows=[{"url": reverse("adminweb:worker", args=[w.pk]), "name": w.full_name,
                      "verified": w.user.is_verified, "phone": local_phone(w.user.phone), "is_test": w.is_test,
                      "city": w.location_city or ""} for w in page.object_list])
    return render(request, "adminweb/people_list.html", ctx)


def _providers(t):
    """The providers the admin may choose now (only Jawwal Pay until the apps show the others)."""
    allowed = WalletProvider.values if wage_wallet.enabled() else [WalletProvider.JAWWAL_PAY]
    return [(value, provider_label(t, value)) for value in allowed]


@panel_page("worker", section="people")
def worker(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    profile = WorkerProfile.objects.select_related("user").filter(pk=pk).first()
    if profile is None:
        raise Http404
    here = reverse("adminweb:worker", args=[pk])
    name = profile.full_name
    action = request.POST.get("action") if request.method == "POST" else None
    ctx.update(error=None, ask=None, temporary_password=None)

    # As the app: «توثيق» for an unverified worker, «إيقاف» for a verified one; a stale page changes nothing.
    if action in ("verify", "suspend") and (action == "verify") == profile.user.is_verified:
        return _done(request, here, t["status_changed"], "warn")

    if action == "verify":
        with transaction.atomic():
            verify_worker(admin, profile)
        return _done(request, here, t["worker_verified"].format(name=name))

    if action in ("suspend", "reset"):
        what = f"worker:{pk}:{action}"
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": action, "token": _ask(request, what),
                          "question": t[f"ask_{action}"].format(name=name), "button": t[f"do_{action}"]}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        elif action == "suspend":
            with transaction.atomic():
                suspend_worker(admin, profile)
            return _done(request, here, t["worker_suspended"].format(name=name))
        elif not profile.user.is_active:
            ctx["error"] = t["inactive"]
        else:  # shown on this answer only (no redirect: the password is never kept)
            ctx["temporary_password"] = reset_password_by_admin(admin, profile.user, ip_address=client_ip(request))
            ctx["reset_for"] = t["reset_done"].format(name=name)

    if action in ("check", "uncheck"):
        from django.conf import settings as dj_settings
        from placements import services as placement_services
        from programmes.models import Programme
        if not dj_settings.PLACEMENTS_ENABLED:
            raise Http404
        q = placement_services.worker_qualification_for(profile.user)
        programme = Programme.objects.filter(pk=request.POST.get("programme", "")).first() \
            if str(request.POST.get("programme", "")).isdigit() else None
        if q is None or programme is None or programme not in placement_services.listing_programmes(profile.user):
            ctx["error"] = t["field_errors"]["choice"]
        else:
            with transaction.atomic():
                if action == "check":
                    placement_services.mark_checked(q, programme, admin, note=request.POST.get("note", "").strip(),
                                                    ip=client_ip(request))
                else:
                    placement_services.unmark_checked(q, programme, admin, ip=client_ip(request))
            return _done(request, here, t["q_check_saved"].format(name=name))

    if action == "wallet":
        assignment = request.POST.get("assignment", "")
        provider = request.POST.get("provider", WalletProvider.JAWWAL_PAY)
        note = request.POST.get("note", "").strip()
        what = f"worker:{pk}:wallet:{assignment}:{provider}:{request.POST.get('wallet', '')}:{note}"
        if request.POST.get("confirm") != "1":
            try:
                wallet = normalize_phone(str(request.POST.get("wallet", "")))
            except ValueError:
                ctx["error"] = t["mobile_invalid"]
                wallet = None
            if wallet and not note:
                ctx["error"] = t["wallet_note_required"]
            row = next((r for r in payable_assignments(profile) if r["assignment"] == assignment), None)
            if row is None:
                ctx["error"] = t["wallet_not_payable"]
            if ctx["error"] is None:
                ctx["ask"] = {"action": "wallet", "token": _ask(request, what), "button": t["do_wallet"],
                              "question": t["ask_wallet"].format(
                                  name=name, job=row["job_title"],
                                  wallet=f"{provider_label(t, provider)} {local_phone(wallet)}"),
                              "fields": {"assignment": assignment, "provider": provider,
                                         "wallet": request.POST.get("wallet", ""), "note": note}}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        else:
            try:
                _, wallet, provider = change_payee_wallet(admin, assignment, provider, request.POST.get("wallet"),
                                                          note, ip=client_ip(request))
            except PayeeWalletError as exc:
                ctx["error"] = t["payee_wallet_errors"].get(exc.field) if ctx["lang"] == "en" else exc.detail
            else:
                return _done(request, here, t["wallet_done"].format(
                    wallet=f"{provider_label(t, provider)} {local_phone(wallet)}"))

    ctx.update(kind="workers", person={"pk": profile.pk, "is_test": profile.is_test, "name": name,
                                        "verified": profile.user.is_verified,
                                        "phone": local_phone(profile.user.phone), "city": profile.location_city or ""},
               providers=_providers(t),
               payable=[{**r, "work_day": fmt.date(datetime.date.fromisoformat(r["work_date"])),
                         "wallet_line": f"{provider_label(t, r['worker_wallet_provider'])} {local_phone(r['worker_wallet'])}"}
                        for r in payable_assignments(profile)],
               qualification=_qualification_ctx(t, fmt, profile))
    return render(request, "adminweb/worker.html", ctx, status=400 if ctx["error"] else 200)


# ── businesses ──────────────────────────────────────────────────────────────────

@panel_page("businesses", section="people")
def businesses(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    q = request.GET.get("q", "").strip()[:100]
    wanted = request.GET.get("status", "")
    rows = BusinessProfile.objects.select_related("user").order_by("-id")
    hide_test = _hide_test(request)
    hidden = rows.filter(is_test=True).count() if hide_test else 0
    if hide_test:
        rows = rows.filter(is_test=False)
    if wanted in VerificationStatus.values:
        rows = rows.filter(verification_status=wanted)
    if q:
        rows = rows.filter(Q(legal_name__icontains=q) | Q(trade_name__icontains=q) | Q(user__email__icontains=q) | Q(user__phone__icontains=_search_phone(q))
                           | Q(contact_phone__icontains=_search_phone(q)))
    paginator, page = _page(request, rows)
    prev_url, next_url = _links(request, page, {k: v for k, v in {"q": q, "status": wanted,
                                                                  "hide_test": "" if hide_test else "0"}.items() if v})
    ctx.update(q=q, status=wanted, kind="businesses", prev_url=prev_url, next_url=next_url, hide_test=hide_test,
               hidden_line=t["test_hidden"].format(n=fmt.n(hidden)) if hidden else "",
               statuses=[(value, t["business_status"][value]) for value in VerificationStatus.values],
               page_line=t["people_page"].format(page=fmt.n(page.number), pages=fmt.n(paginator.num_pages),
                                                 count=fmt.n(paginator.count)),
               rows=[{"url": reverse("adminweb:business", args=[b.pk]), "name": b.legal_name,
                      "status": b.verification_status, "status_label": t["business_status"][b.verification_status],
                      "email": b.user.email or "", "city": b.location_city or "", "is_test": b.is_test}
                     for b in page.object_list])
    return render(request, "adminweb/people_list.html", ctx)


def _qualification_ctx(t, fmt, profile):
    """Placements (docs/PLACEMENTS.md, section 7) on the admin's worker page: what the worker declared (no reference
    phone), the trust levels, the document link while uploads are on, and «رأيت الشهادة» per listing programme."""
    from django.conf import settings as dj_settings
    from placements import services as ps
    if not dj_settings.PLACEMENTS_ENABLED:
        return None
    q = ps.worker_qualification_for(profile.user)
    programmes = ps.listing_programmes(profile.user)
    if q is None:
        return {"filled": False, "programmes": []}
    linked = ps.reference_business(q)
    rows = [(t["q_labels"]["education"], t["education_levels"][q.education_level]),
            (t["q_labels"]["speciality"], (q.speciality.name_en if t["dir"] == "ltr" else q.speciality.name_ar) if q.speciality else ""),
            (t["q_labels"]["graduation_year"], fmt.n(q.graduation_year) if q.graduation_year else ""),
            (t["q_labels"]["years"], fmt.n(q.years_experience) if q.years_experience is not None else ""),
            (t["q_labels"]["syndicate"], " ".join(x for x in (q.syndicate_name, q.syndicate_number) if x)),
            (t["q_labels"]["reference"], (q.reference_name or "") + (f" ({t['q_labels']['linked']}: {linked.legal_name})" if linked else ""))]
    trust = ps.trust(q)
    checked = {c["programme_id"]: c for c in trust["document_checked"]}
    return {"filled": True, "rows": [(k, v) for k, v in rows if v],
            "proven": t["q_proven"].format(n=fmt.n(trust["proven_by_work_days"])),
            "document": {"name": q.document_name, "url": reverse("adminweb:worker-qualification-document", args=[profile.pk])}
            if q.document and ps.documents_enabled() else None,
            "consents": [(t["consent_kinds"][k], ps.consent_given(profile.user, k)) for k in ("DOCUMENT_UPLOAD", "CANDIDATE_VISIBILITY")],
            "programmes": [{"pk": p.pk, "name": p.name, "checked": checked.get(p.pk),
                            "checked_line": t["q_checked_on"].format(
                                date=fmt.date(datetime.date.fromisoformat(checked[p.pk]["checked_at"][:10])))
                            if p.pk in checked else ""}
                           for p in programmes]}


@panel_page("worker_qualification_document", section="people")
def worker_qualification_document(request, admin, ctx, pk):
    from django.conf import settings as dj_settings
    from django.http import FileResponse
    from placements import services as ps
    profile = WorkerProfile.objects.select_related("user").filter(pk=pk).first()
    q = ps.worker_qualification_for(profile.user) if profile else None
    if not dj_settings.PLACEMENTS_ENABLED or q is None or not q.document or not ps.documents_enabled():
        raise Http404
    ps.audit(admin, "qualification_document_viewed", "WorkerQualification", q.pk, ip=client_ip(request), viewer="admin")
    return FileResponse(q.document.open("rb"), content_type=q.document_content_type)


@panel_page("business", section="people")
def business(request, admin, ctx, pk):
    t, fmt = ctx["t"], ctx["fmt"]
    bp = BusinessProfile.objects.select_related("user").filter(pk=pk).first()
    if bp is None:
        raise Http404
    here = reverse("adminweb:business", args=[pk])
    name = bp.legal_name
    action = request.POST.get("action") if request.method == "POST" else None
    reason = request.POST.get("reason", "").strip()[:500]
    ctx.update(error=None, ask=None, temporary_password=None)

    if action in ("approve", "reject", "suspend"):
        what = f"business:{pk}:{action}:{reason}"
        if action not in BUSINESS_CHOICES.get(bp.verification_status, []):
            return _done(request, here, t["status_changed"], "warn")
        if action in NEEDS_REASON and not reason:
            ctx["error"] = t["reason_required"]
        elif action in ASKS_FIRST and request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": action, "token": _ask(request, what), "button": t[f"do_business_{action}"],
                          "question": t[f"ask_business_{action}"].format(name=name), "fields": {"reason": reason}}
        elif action in ASKS_FIRST and not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        else:
            with transaction.atomic():
                BUSINESS_ACTIONS[action](admin, bp, reason)
            return _done(request, here, t[f"business_{action}_done"].format(name=name))

    if action == "host_kind":
        from django.conf import settings as dj_settings
        from placements.services import set_host_kind
        if not dj_settings.PLACEMENTS_ENABLED:
            raise Http404
        try:
            with transaction.atomic():
                changed = set_host_kind(admin, bp, request.POST.get("host_kind", ""), ip=client_ip(request))
        except ValueError:
            ctx["error"] = t["field_errors"]["choice"]
        else:
            return _done(request, here, t["host_kind_saved"].format(name=name) if changed else t["nothing_changed"],
                         "ok" if changed else "warn")

    if action == "reset":
        what = f"business:{pk}:reset"
        if request.POST.get("confirm") != "1":
            ctx["ask"] = {"action": "reset", "token": _ask(request, what), "button": t["do_reset"],
                          "question": t["ask_reset"].format(name=name)}
        elif not _confirmed(request, what):
            return _done(request, here, t["already_done"], "warn")
        elif not bp.user.is_active:
            ctx["error"] = t["inactive"]
        else:
            ctx["temporary_password"] = reset_password_by_admin(admin, bp.user, ip_address=client_ip(request))
            ctx["reset_for"] = t["reset_done"].format(name=name)

    labels = t["business_fields"]
    fields = [(labels["trade_name"], bp.trade_name), (labels["registration_number"], bp.registration_number),
              (labels["email"], bp.user.email), (labels["city"], bp.location_city),
              (labels["address"], bp.location_address), (labels["contact_name"], bp.contact_name),
              (labels["contact_phone"], local_phone(bp.contact_phone) if bp.contact_phone else ""),
              (labels["verified_at"], fmt.date(bp.verified_at.date()) if bp.verified_at else ""),
              (labels["suspension_reason"], bp.suspension_reason)]
    from django.conf import settings as dj_settings
    if dj_settings.PLACEMENTS_ENABLED:  # placements (docs/PLACEMENTS.md, section 6)
        from accounts.models import HostKind
        fields.append((labels["host_kind"], t["host_kinds"][bp.host_kind]))
        ctx["host_kind"] = {"value": bp.host_kind, "options": [(v, t["host_kinds"][v]) for v in HostKind.values]}
    ctx.update(kind="businesses", person={"pk": bp.pk, "is_test": bp.is_test, "name": name,
                                           "status": bp.verification_status,
                                           "status_label": t["business_status"][bp.verification_status]},
               fields=[(label, value) for label, value in fields if value],
               choices=[{"action": a, "label": t["business_actions"][bp.verification_status if a == "approve" else a],
                         "reason": a in NEEDS_REASON} for a in BUSINESS_CHOICES.get(bp.verification_status, [])])
    return render(request, "adminweb/business.html", ctx, status=400 if ctx["error"] else 200)
