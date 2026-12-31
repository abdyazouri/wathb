"""Institution API (/api/v1/org/) for the iPhone app: the same numbers, roles and privacy rules as the /org/
web pages, with a JWT instead of a session.

- Only users with role INSTITUTION and an active membership, and only here: OrgJWTAuthentication refuses every
  other role (403), and AppJWTAuthentication still refuses INSTITUTION tokens on every other API route.
- Sign-in shares the web's lockout (5 failures in 15 minutes, by email or IP, counted from the audit log).
- Roles as on the web: MANAGER reads everything; ME no statements; FINANCE statements, payments and the summary.
  Only FINANCE records a payment, through the same ledger service as the web page.
- Never phones, wallets, locations, dispute text or payment-provider references; workers only as their programme
  pseudonym («عامل ١٢»). Every request is written to the audit log like a page view.

A statement line's id is «<programme>-<YYYYMMDD of its Saturday>-<business>» (e.g. "3-20261128-17"): a line is
computed live and stored only when finance pays it, so the id must exist before that.
"""
import datetime
import re
from collections import Counter, defaultdict

from django.contrib.auth.models import update_last_login
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from accounts.models import Role
from jobs import categories
from observers.audit import client_ip
from programmes import ledger as L
from programmes import payout, wathb_support
from programmes import views as web
from programmes.backends import InstitutionEmailBackend
from programmes.i18n import text
from programmes.models import EligibleWorker, MemberRole
from programmes.summary import money, summary
from programmes.tokens import institution_refresh
from yawmiyati.money import to_arabic_indic

M, ME, F = MemberRole.MANAGER, MemberRole.ME, MemberRole.FINANCE
NOT_FOUND = {"detail": "غير موجود."}
DAY_STATUSES = ("WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED", "AWAITING_ACK", "OPEN_DISPUTE")
LINE_ID = re.compile(r"^(\d+)-(\d{8})-(\d+)$")
AR = text("ar")


class OrgJWTAuthentication(JWTAuthentication):
    """JWT for institution members only (role INSTITUTION, active membership)."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        member = getattr(user, "institution_member", None) if user.role == Role.INSTITUTION else None
        if member is None or not member.is_usable:
            raise PermissionDenied("هذه الواجهة لحسابات المؤسسات فقط.")
        return user


class OrgRole(BasePermission):
    """The member's role must be in the view's `roles`."""

    def has_permission(self, request, view):
        member = getattr(request.user, "institution_member", None)
        return bool(member is not None and member.role in view.roles)


class OrgView(APIView):
    authentication_classes = [OrgJWTAuthentication]
    permission_classes = [IsAuthenticated, OrgRole]
    roles = {M, ME, F}
    page = ""

    def programme(self, request, pk):
        """The programme if it belongs to the member's institution; the request is audited like a page view."""
        member = request.user.institution_member
        programme = member.institution.programmes.filter(pk=pk).first()
        web.log(request, "org_view", page=self.page, role=member.role, channel="api",
                programme_id=programme.pk if programme else None,
                filters={k: v[:50] for k, v in request.query_params.items() if k in ("week", "business", "status", "page")})
        return programme

    def permission_denied(self, request, message=None, code=None):
        member = getattr(request.user, "institution_member", None)
        if member is not None and request.user.role == Role.INSTITUTION:
            web.log(request, "org_view_denied", page=self.page, role=member.role, channel="api")
        super().permission_denied(request, message, code)


def member_json(member):
    institution = member.institution
    return {
        "member": {"id": member.pk, "name": member.display_name, "email": member.user.email, "role": member.role,
                   "role_display": member.get_role_display(), "language": member.language},
        "institution": {"id": institution.pk, "name": institution.name, "kind": institution.kind,
                        "kind_display": institution.get_kind_display()},
        "programmes": [{"id": p.pk, "name": p.name, "stage": p.status, "start_date": p.start_date.isoformat(),
                        "end_date": p.end_date.isoformat(), "category": p.category,
                        "funding_path": p.funding_path, "eligibility": p.eligibility}
                       for p in institution.programmes.order_by("-start_date", "name")],
    }


# ── sign-in ──────────────────────────────────────────────────────────────────────

class OrgLoginView(APIView):
    """POST /api/v1/org/auth/login/ {"email", "password"} → {"access", "refresh", "member", "institution",
    "programmes"}. Locked for 15 minutes after 5 failures in 15 minutes (shared with the web sign-in)."""
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        email = (request.data.get("email") or "").strip().lower()
        password = request.data.get("password") or ""
        if web._recent_failures(email, client_ip(request)) >= web.LOGIN_MAX_FAILURES:
            web.log(request, "org_login_blocked", email=email, channel="api")
            return Response({"error": "login_locked", "detail": AR["login_locked"]},
                            status=status.HTTP_429_TOO_MANY_REQUESTS)
        user = InstitutionEmailBackend().authenticate(request, email=email, password=password)
        member = getattr(user, "institution_member", None) if user else None
        if user is None or member is None or not member.is_usable:
            web.log(request, "org_login_failed", email=email, channel="api")
            return Response({"error": "login_failed", "detail": AR["login_failed"]},
                            status=status.HTTP_401_UNAUTHORIZED)
        refresh = institution_refresh(user)  # 24 hours, renewed on each rotation
        update_last_login(None, user)
        web.log(request, "org_login", user=user, channel="api")
        return Response({"access": str(refresh.access_token), "refresh": str(refresh), **member_json(member)})


class OrgLogoutView(OrgView):
    """POST /api/v1/org/auth/logout/ {"refresh"} — blacklists the member's refresh token."""

    def post(self, request):
        try:
            token = RefreshToken(request.data.get("refresh") or "")
        except TokenError:
            return Response({"detail": "رمز غير صالح."}, status=status.HTTP_400_BAD_REQUEST)
        if str(token.get("user_id")) != str(request.user.pk):
            return Response({"detail": "رمز غير صالح."}, status=status.HTTP_400_BAD_REQUEST)
        token.blacklist()
        web.log(request, "org_logout", channel="api")
        return Response({"detail": "تم تسجيل الخروج."})


class OrgMeView(OrgView):
    """GET /api/v1/org/me/ — the member, their role, the institution and its programmes."""

    def get(self, request):
        return Response(member_json(request.user.institution_member))


# ── a programme ──────────────────────────────────────────────────────────────────

class OrgSummaryView(OrgView):
    """GET /api/v1/org/programmes/<id>/summary/ — the /org/ dashboard's numbers. MANAGER, ME, FINANCE."""
    page = "dashboard"

    def get(self, request, pk):
        programme = self.programme(request, pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response({"programme": {"id": programme.pk, "name": programme.name}, **summary(programme)})


class OrgPlacementsView(OrgView):
    """GET /api/v1/org/programmes/<id>/placements/ (placements, docs/PLACEMENTS.md section 8): the programme's
    placements with their seats and each seat's days. MANAGER and ME. 404 while PLACEMENTS_ENABLED is off or for a
    programme that is not a placement programme. Workers under their programme pseudonym."""
    page = "placements"
    roles = {M, ME}

    def get(self, request, pk):
        from placements import days as day_rules
        from placements.absence import absence_json
        from placements.models import Placement
        from placements.services import candidates_available
        programme = self.programme(request, pk)
        if programme is None or not candidates_available(programme):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
        out = []
        for p in Placement.objects.filter(programme=programme).select_related("business").prefetch_related("seats__absences").order_by("start_date", "pk"):
            seats = []
            for s in p.seats.all():
                number, label = _pseudonym(by_worker.get(s.worker_id))
                seats.append({"id": s.pk, "worker": label, "pseudonym": number, "status": s.status,
                              "status_display": s.get_status_display(),
                              "accepted_at": s.accepted_at.isoformat() if s.accepted_at else None,
                              "ended_at": s.ended_at.isoformat() if s.ended_at else None, "end_reason": s.end_reason,
                              "absences": [absence_json(a) for a in s.absences.all()],
                              "days": [{k: d[k] for k in ("work_date", "state", "state_display")} for d in day_rules.seat_days(s)]})
            out.append({"id": p.pk, "title": p.title, "host": p.business.legal_name, "host_kind": p.business.host_kind,
                        "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(),
                        "working_weekdays": p.weekdays, "daily_wage": money(p.daily_wage), "seat_count": p.seat_count,
                        "status": p.status, "status_display": p.get_status_display(), "seat_rows": seats})
        return Response({"programme": {"id": programme.pk, "name": programme.name}, "placements": out})


class OrgTerminationRequestsView(OrgView):
    """GET /api/v1/org/programmes/<id>/termination-requests/ (placements, section 9): the hosts' requests to end a
    seat, newest first, each with the seat's absent days and their excuses. MANAGER and ME. 404 while
    PLACEMENTS_ENABLED is off or for a programme that is not a placement programme."""
    page = "requests"
    roles = {M, ME}

    def get(self, request, pk):
        from placements.absence import absence_json
        from placements.ending import request_json
        from placements.models import TerminationRequest
        from placements.services import candidates_available
        programme = self.programme(request, pk)
        if programme is None or not candidates_available(programme):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
        rows = (TerminationRequest.objects.filter(seat__placement__programme=programme)
                .select_related("seat__placement__business", "seat__worker").prefetch_related("seat__absences"))
        out = []
        for r in rows:
            data = request_json(r)
            data.pop("worker_id")
            number, label = _pseudonym(by_worker.get(r.seat.worker_id))
            data.update(worker=label, pseudonym=number, host=r.seat.placement.business.legal_name,
                        seat_status=r.seat.status, absences=[absence_json(a) for a in r.seat.absences.all()],
                        can_decide=request.user.institution_member.role == M and r.status == "PENDING")
            out.append(data)
        return Response({"programme": {"id": programme.pk, "name": programme.name},
                         "absence_threshold_days": programme.absence_threshold_days, "requests": out})


class OrgPeriodPaysView(OrgView):
    """GET /api/v1/org/programmes/<id>/period-pays/ (placements, section 10): every period pay of the programme's
    seats with its covered days, status, due date, late date and each day's dispute (category, status, outcome;
    never the text). MANAGER, ME and FINANCE read; nobody here decides anything. 404 while PLACEMENTS_ENABLED is
    off or for a programme that is not a placement programme."""
    page = "placements"
    roles = {M, ME, F}

    def get(self, request, pk):
        from placements import periods
        from placements.models import PeriodPay
        from placements.services import candidates_available
        programme = self.programme(request, pk)
        if programme is None or not candidates_available(programme):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
        out = []
        for pp in PeriodPay.objects.filter(seat__placement__programme=programme).select_related(
                "seat__placement__programme", "seat__placement__business", "seat__worker"):
            periods.refresh_status(pp)
            pp.refresh_from_db()
            data = periods.period_pay_json(pp, with_days=True)
            data.pop("worker_id")
            data.pop("transaction_reference")
            data.pop("payee_wallet_last4")
            data.pop("payee_wallet_provider")
            for day in data["days"]:
                day.pop("wage_id", None)
            number, label = _pseudonym(by_worker.get(pp.seat.worker_id))
            data.update(worker=label, pseudonym=number, host=pp.seat.placement.business.legal_name,
                        total_amount=money(pp.total_amount), seat_status=pp.seat.status)
            out.append(data)
        return Response({"programme": {"id": programme.pk, "name": programme.name}, "period_pays": out})


class OrgExtensionRequestsView(OrgView):
    """GET /api/v1/org/programmes/<id>/extension-requests/ (placements, section 11): every request to extend a pay
    due date in the programme and its decision, the ones Wathb decided included, with the donor-report counts.
    MANAGER, ME and FINANCE read; can_decide marks what a MANAGER may decide now. 404 while PLACEMENTS_ENABLED is
    off or for a programme that is not a placement programme."""
    page = "extensions"
    roles = {M, ME, F}

    def get(self, request, pk):
        from placements import extensions
        from placements.models import PayExtensionRequest
        from placements.services import candidates_available
        programme = self.programme(request, pk)
        if programme is None or not candidates_available(programme):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        by_worker = {e.worker_id: e for e in EligibleWorker.objects.filter(programme=programme, worker__isnull=False)}
        member = request.user.institution_member
        out = []
        for r in PayExtensionRequest.objects.filter(period_pay__seat__placement__programme=programme).select_related(
                "period_pay__seat__placement__business", "period_pay__seat__worker"):
            data = extensions.request_json(r)
            number, label = _pseudonym(by_worker.get(r.period_pay.seat.worker_id))
            data.update(worker=label, pseudonym=number, host=r.period_pay.seat.placement.business.legal_name,
                        can_decide=member.role == M and r.status in ("PENDING", "REROUTED") and r.decider == "INSTITUTION")
            out.append(data)
        return Response({"programme": {"id": programme.pk, "name": programme.name}, "requests": out,
                         "stats": extensions.stats(programme)})


class OrgExtensionDecisionView(OrgView):
    """POST /api/v1/org/extension-requests/<id>/approve/ | refuse/ {"note"?}: MANAGER only, on a non-technical or
    rerouted request of the member's own institution. 404 while PLACEMENTS_ENABLED is off."""
    page = "extensions"
    roles = {M}
    approve = True

    def post(self, request, pk):
        from placements import extensions
        from placements.models import PayExtensionRequest
        from placements.services import enabled
        member = request.user.institution_member
        web.log(request, "org_view", page=self.page, role=member.role, channel="api", decision="approve" if self.approve else "refuse")
        req = (PayExtensionRequest.objects.filter(pk=pk, period_pay__seat__placement__programme__institution=member.institution)
               .select_related("period_pay__seat__placement__programme").first()) if enabled() else None
        if req is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            extensions.institution_decide(req, member, self.approve, note=str(request.data.get("note", "")), ip=client_ip(request))
        except extensions.ExtensionError as exc:
            return Response({"error": exc.code, "detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        req.refresh_from_db()
        return Response(extensions.request_json(req))


class OrgTerminationDecisionView(OrgView):
    """POST /api/v1/org/termination-requests/<id>/approve/ | refuse/ {"note"?}: MANAGER only, on a pending request of
    the member's own institution. Approval ends the seat (TERMINATED) and stops its days; the host and the worker are
    told. 404 while PLACEMENTS_ENABLED is off."""
    page = "requests"
    roles = {M}
    approve = True

    def post(self, request, pk):
        from placements import ending
        from placements.models import TerminationRequest
        from placements.services import enabled
        member = request.user.institution_member
        web.log(request, "org_view", page=self.page, role=member.role, channel="api", decision="approve" if self.approve else "refuse")
        req = (TerminationRequest.objects.filter(pk=pk, seat__placement__programme__institution=member.institution)
               .select_related("seat__placement__programme").first()) if enabled() else None
        if req is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            ending.decide_termination(req, member, self.approve, note=str(request.data.get("note", "")), ip=client_ip(request))
        except ending.EndingError as exc:
            return Response({"error": exc.code, "detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
        req.refresh_from_db()
        return Response(ending.request_json(req))


class OrgBusinessesView(OrgView):
    """GET /api/v1/org/programmes/<id>/businesses/ — per business, as the «المنشآت» page. MANAGER, ME."""
    roles = {M, ME}
    page = "businesses"

    def get(self, request, pk):
        from assignments.models import Assignment
        from disputes.models import Dispute, DisputeStatus
        programme = self.programme(request, pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        ledger = L.Ledger(programme)
        by_business = defaultdict(list)
        for d in ledger.days:
            by_business[d.business_id].append(d)
        due = web.business_due(programme, ledger)  # from fund.daily when Wathb pays
        from placements.services import enabled as placements_enabled
        gate = {} if placements_enabled() else {"assignment__job__placement_seat__isnull": True}  # off: a generated day is nowhere
        disputes = Counter(Dispute.objects.filter(assignment__job__programme=programme,
                                                  status__in=[DisputeStatus.OPEN, DisputeStatus.IN_REVIEW], **gate)
                           .values_list("assignment__job__business_id", flat=True))
        job_categories = defaultdict(Counter)
        task_gate = {} if placements_enabled() else {"job__placement_seat__isnull": True}
        for business_id, category in Assignment.objects.filter(job__programme=programme, **task_gate).values_list(
                "job__business_id", "job__category"):
            job_categories[business_id][category] += 1
        memberships = {m.business_id: m for m in programme.memberships.select_related("business")}
        labels = categories.labels()
        rows = []
        for business_id, name in sorted(ledger.business_names.items(), key=lambda kv: kv[1]):
            c = L.count(by_business.get(business_id, []))
            m = memberships.get(business_id)
            top = job_categories[business_id].most_common(1)
            category = (m.business.category if m and m.business.category else (top[0][0] if top else ""))
            rows.append({"id": business_id, "name": name, "category": category,
                         "category_display": labels.get(category, ""),
                         "joined_on": m.joined_on.isoformat() if m else None,
                         "left_on": m.left_on.isoformat() if m and m.left_on else None,
                         "weekly_cap": m.weekly_cap if m else None,
                         "days": {"verified": c.verified, "other_proof": c.other_proof, "pending": c.pending},
                         "wages_paid": money(c.wages_paid), "support_due": money(due[business_id]),
                         "open_disputes": disputes.get(business_id, 0)})
        return Response(rows)


def _pseudonym(eligible):
    if eligible is None:
        return None, "—"
    return eligible.pseudonym, f"{AR['worker_word']} {to_arabic_indic(eligible.pseudonym)}"


class OrgDaysView(OrgView):
    """GET /api/v1/org/programmes/<id>/days/?week=YYYY-MM-DD&business=<id>&status=<…>&page=N — newest first,
    50 a page. status: WORKER_ACK, ADMIN_PHONE, DISPUTE_RESOLVED, AWAITING_ACK or OPEN_DISPUTE. MANAGER, ME."""
    roles = {M, ME}
    page = "days"

    def get(self, request, pk):
        programme = self.programme(request, pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        ledger = L.Ledger(programme)
        result = ledger.days
        wanted = request.query_params.get("status", "")
        if wanted and wanted not in DAY_STATUSES:
            return Response({"detail": f"status واحد من: {', '.join(DAY_STATUSES)}."}, status=status.HTTP_400_BAD_REQUEST)
        if wanted in ("WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED"):
            result = [d for d in result if d.proof_level == wanted]
        elif wanted:
            result = [d for d in result if d.kind == L.PENDING and d.pending_reason == wanted]
        week = web._parse_date(request.query_params.get("week"))
        if week:
            result = [d for d in result if d.week == week]
        business = request.query_params.get("business", "")
        if business.isdigit():
            result = [d for d in result if d.business_id == int(business)]
        result = list(reversed(result))
        pages = max(1, -(-len(result) // web.DAYS_PER_PAGE))
        try:
            page = min(max(int(request.query_params.get("page", 1)), 1), pages)
        except ValueError:
            page = 1
        eligible = web._eligible_by_worker(programme)
        wathb_pays = payout.wathb_pays(programme)
        rows = []
        for d in result[(page - 1) * web.DAYS_PER_PAGE: page * web.DAYS_PER_PAGE]:
            share = wathb_support.day_support(programme, d) if wathb_pays else (
                programme.support_rate if d.kind == L.VERIFIED else None)
            pseudonym, label = _pseudonym(eligible.get(d.worker_id))
            badge = web._badge(AR, d)
            rows.append({"date": d.work_date.isoformat(), "week_number": L.week_number(programme, d.week),
                         "business_id": d.business_id, "business": d.business_name,
                         "worker_pseudonym": pseudonym, "worker": label, "wage": money(d.wage),
                         "support": money(share) if share is not None else None,
                         "kind": d.kind, "proof_level": d.proof_level, "pending_reason": d.pending_reason,
                         "status_display": badge["text"]})
        return Response({"count": len(result), "page": page, "pages": pages, "results": rows})


def report_json(r):
    return {"days": {"total": r["recorded"], "verified": r["verified"], "other_proof": r["other"], "pending": r["pending"]},
            "workers": r["workers"], "businesses": r["businesses"], "wages_paid": money(r["wages"]),
            "support_due": money(r["support_due"]), "support_paid": money(r["support_paid"]),
            "open_disputes": r["disputes"], "budget_used": money(r["budget_used"]), "budget_percent": r["budget_percent"]}


class OrgReportsView(OrgView):
    """GET /api/v1/org/programmes/<id>/reports/?month=YYYY-MM-01 — the monthly report (by default the latest month
    that has days in the programme) and, once the programme has ended, the final report. As the «التقارير» page."""
    page = "reports"

    def get(self, request, pk):
        programme = self.programme(request, pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        ledger = L.Ledger(programme)
        months = web._months(programme, ledger.today)
        month = web._chosen_month(request, months, ledger)
        support = wathb_support.for_programme(programme)
        return Response({
            "months": [m.isoformat() for m in months],
            "month": month.isoformat() if month else None,
            "report": report_json(web._report(programme, ledger, month, support)) if month else None,
            "final": report_json(web._report(programme, ledger, None, support)) if programme.has_ended else None,
        })


def line_id(line):
    return f"{line.programme_id}-{line.week:%Y%m%d}-{line.business_id}"


def line_json(programme, line, member, support=None):
    """support (wathb_support, when Wathb pays): the line's amount from fund.daily; no payment for the institution
    to record."""
    amount_due = support.week(line.week, line.business_id)[0] if support else line.amount_due
    return {
        "id": line_id(line), "statement_line_id": line.frozen.pk if line.frozen else None,
        "week_number": L.week_number(programme, line.week), "week_start": line.week.isoformat(),
        "business_id": line.business_id, "business": line.business_name,
        "verified_days": line.verified_days, "other_proof_days": line.other_proof_days,
        "pending_days": line.pending_days, "adjustment_days": line.adjustment_days, "rate": money(line.rate),
        "amount_due": money(amount_due), "status": line.status,
        "status_display": AR["wathb_status"] if support else AR["statuses"][line.status],
        "payment": {"amount": money(line.payment.amount), "reference": line.payment.reference,
                    "recorded_at": line.payment.recorded_at.isoformat(),
                    "business_status": line.payment.business_status} if line.payment else None,
        "can_pay": member.role == F and support is None and payout.payer_is_institution(programme)
        and line.frozen is None and line.amount_due > 0,
    }


class OrgStatementsView(OrgView):
    """GET /api/v1/org/programmes/<id>/statements/?week=YYYY-MM-DD — weekly statements (every week, or one).
    MANAGER, FINANCE."""
    roles = {M, F}
    page = "statements"

    def get(self, request, pk):
        programme = self.programme(request, pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        member = request.user.institution_member
        ledger = L.Ledger(programme)
        week = web._parse_date(request.query_params.get("week"))
        weeks = [week] if week in ledger.weeks else ledger.weeks
        support = wathb_support.for_programme(programme)
        result = []
        for w in weeks:
            lines = ledger.week_lines(w)
            if support:  # Wathb pays day by day (fund.daily)
                due, paid = support.week(w)
            else:
                due = sum(l.amount_due for l in lines)
                paid = sum(l.payment.amount for l in lines if l.payment)
            result.append({"number": L.week_number(programme, w), "start": w.isoformat(),
                           "end": (w + datetime.timedelta(days=6)).isoformat(), "due": money(due), "paid": money(paid),
                           "awaiting": money(due - paid),
                           "lines": [line_json(programme, l, member, support) for l in lines]})
        return Response({"current_week": L.week_number(programme, L.current_week(programme, ledger.today)),
                         "weeks": result, "unplaced_adjustment_days": sum(n for _, n in ledger.unplaced)})


class OrgPaymentView(OrgView):
    """POST /api/v1/org/statement-lines/<id>/payment/ {"reference"} — FINANCE records the payment of exactly
    the line's amount due (the web page's service); the business is notified to confirm it."""
    roles = {F}
    page = "statements"

    def post(self, request, line):
        match = LINE_ID.match(line)
        if not match:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        programme = self.programme(request, int(match.group(1)))
        try:
            week = datetime.datetime.strptime(match.group(2), "%Y%m%d").date()
        except ValueError:
            week = None
        if programme is None or week not in L.programme_weeks(programme):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        business_id = int(match.group(3))
        try:
            L.record_payment(programme, week, business_id, request.data.get("reference") or "", request.user,
                             ip=client_ip(request))
        except L.PaymentError as exc:
            code = str(exc)
            http = {"reference_required": 400, "nothing_due": 400, "no_line": 404, "already_paid": 409,
                    "wathb_pays": 409}[code]
            return Response({"error": code, "detail": AR["payment_errors"].get(code, AR["payment_errors"]["no_line"])},
                            status=http)
        line_obj = L.Ledger(programme).line(week, business_id)
        return Response(line_json(programme, line_obj, request.user.institution_member), status=status.HTTP_201_CREATED)
