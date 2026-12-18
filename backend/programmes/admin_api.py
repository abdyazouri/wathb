"""Admin API for institution programmes (the admin iPhone app). Only the Wathb admin creates a programme and
delegates it to an institution; institutions never create programmes. Every write goes to the audit log.

Amounts are integers in agorot. A one-time set-password link is returned once in the response that creates
it and is never written to a log or to the audit trail.
"""
import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import BusinessProfile, Role
from accounts.permissions import IsAdminRole
from jobs import categories
from observers.audit import client_ip
from observers.models import ObserverLanguage
from programmes import services
from programmes.models import (
    Eligibility, FundingPath, Institution, InstitutionKind, InstitutionMember, MemberRole, Payer, Programme,
    ProgrammeBusiness, ProgrammeMoney, Stage,
)
from programmes.summary import money, summary
from programmes.tokens import new_link

NOT_FOUND = {"detail": "غير موجود."}
LINK_VALID_HOURS = 48
# Used when the admin leaves share_payment_method empty; a programme that has a text keeps it.
DEFAULT_SHARE_METHOD = {
    FundingPath.FUND: "يدفع صندوق وَثْب حصة الدعم لكل منشأة أسبوعيًا من حساب الحملات المخصص، بعد كشف الأيام الموثّقة.",
    FundingPath.INSTITUTION_INDIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من تمويل مانحها، بعد كشف الأيام الموثّقة.",
    FundingPath.INSTITUTION_DIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من ميزانيتها، بعد كشف الأيام الموثّقة.",
}
WATHB_SHARE_METHOD = ("يدفع وَثْب حصة المؤسسة لكل منشأة يوميًا من رصيد البرنامج الذي حوّلته المؤسسة إليه، بعد أن "
                      "يؤكد العمال استلام أجورهم.")
PAYER_DISABLED = "«وَثْب يدفع عنكم» غير متاح بعد."
CANCELLED_LOCKED = "أُلغي البرنامج قبل بدايته، فلا يُعدَّل ولا تُضاف إليه منشآت."


def default_share_method(funding_path, payer):
    return WATHB_SHARE_METHOD if payer == Payer.WATHB else DEFAULT_SHARE_METHOD[funding_path]
# Fields the admin sets on a simple programme. Before the start date any of them may change; after it,
# only a later end_date and a higher support_budget.
EDITABLE = ("name", "institution", "funding_path", "payer", "category", "start_date", "end_date", "reference_daily_wage",
            "support_per_day", "operating_days_per_week", "support_budget", "eligibility", "share_payment_method")
AFTER_START = ("end_date", "support_budget")


def _audit(request, action, model, pk, **details):
    services.audit(request.user, action, model, pk, ip=client_ip(request), **details)


def _errors(exc):
    return {"detail": "تحقق من البيانات.", "errors": exc.message_dict if hasattr(exc, "message_dict") else
            {"non_field_errors": exc.messages}}


# ── JSON ─────────────────────────────────────────────────────────────────────────

def institution_json(i):
    return {"id": i.pk, "name": i.name, "kind": i.kind, "kind_display": i.get_kind_display(), "notes": i.notes}


def member_json(m):
    return {"id": m.pk, "name": m.display_name, "email": m.user.email, "role": m.role,
            "role_display": m.get_role_display(), "language": m.language, "is_active": m.user.is_active,
            "has_password": m.user.has_usable_password()}


def membership_json(m):
    """payout_wallet_consent (optional for the apps): null, or when and how the business agreed that this
    programme's institution sees its support wallet in the payments file."""
    return {"id": m.pk, "business_id": m.business_id, "name": m.business.legal_name, "joined_on": m.joined_on.isoformat(),
            "left_on": m.left_on.isoformat() if m.left_on else None, "weekly_cap": m.weekly_cap,
            "capacity": m.business.capacity,
            "payout_wallet_consent": {"at": m.payout_wallet_consent_at.isoformat(),
                                      "note": m.payout_wallet_consent_note} if m.payout_wallet_consent_at else None}


def _is_admin(user):
    return bool(user is not None and user.is_authenticated and user.role == Role.ADMIN)


def programme_json(p, with_businesses=False, user=None):
    """stage: the stage from the dates, or CANCELLED (stage_display «أُلغي») once cancelled before its start.
    can_cancel (optional for the apps, absent means false): the viewer is an admin and the programme, of any kind,
    has not started and was not cancelled (POST …/cancel/)."""
    data = {
        "id": p.pk, "name": p.name, "institution": institution_json(p.institution),
        "funding_path": p.funding_path, "funding_path_display": p.get_funding_path_display(),
        # Who pays the businesses (optional for the apps): INSTITUTION, or WATHB («وَثْب يدفع عنكم»).
        "payer": p.payer, "payer_display": p.get_payer_display(),
        "cancelled_on": p.cancelled_on.isoformat() if p.cancelled_on else None,
        "can_cancel": _is_admin(user) and services.can_cancel(p),
        "category": p.category, "category_display": categories.label(p.category) if p.category else "",
        "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(),
        "stage": p.status, "stage_display": Stage(p.status).label,
        "reference_daily_wage": money(p.reference_daily_wage), "support_per_day": money(p.support_per_day),
        "support_cap_per_day": money(p.support_cap_per_day), "operating_days_per_week": p.operating_days_per_week,
        "support_budget": money(p.support_budget), "eligibility": p.eligibility,
        "eligibility_display": p.get_eligibility_display(), "share_payment_method": p.share_payment_method,
        "worker_visibility": p.worker_visibility, "mou_signed": p.mou_signed,
        "data_sharing_signed": p.data_sharing_signed,
    }
    if with_businesses:
        data["businesses"] = [membership_json(m) for m in
                              p.memberships.select_related("business").order_by("business__legal_name")]
    return data


def _programme(pk):
    return Programme.objects.select_related("institution").filter(pk=pk).first()


# ── institutions and members ─────────────────────────────────────────────────────

class InstitutionListView(APIView):
    """GET/POST /api/v1/admin/institutions/ — {"name", "kind", "notes"?}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        rows = Institution.objects.annotate(members_count=Count("members", distinct=True),
                                            programmes_count=Count("programmes", distinct=True)).order_by("name")
        return Response([{**institution_json(i), "members_count": i.members_count,
                          "programmes_count": i.programmes_count} for i in rows])

    def post(self, request):
        name = (request.data.get("name") or "").strip()
        kind = request.data.get("kind") or InstitutionKind.ASSOCIATION
        if not name or len(name) > 200:
            return Response({"detail": "اكتب اسم الجهة (٢٠٠ حرف على الأكثر)."}, status=status.HTTP_400_BAD_REQUEST)
        if kind not in InstitutionKind.values:
            return Response({"detail": "نوع الجهة غير معروف."}, status=status.HTTP_400_BAD_REQUEST)
        institution = services.create_institution(name=name, kind=kind, notes=(request.data.get("notes") or "")[:2000],
                                                  actor=request.user)
        return Response(institution_json(institution), status=status.HTTP_201_CREATED)


class InstitutionDetailView(APIView):
    """GET /api/v1/admin/institutions/<id>/ — the institution, its members and its programmes."""
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        institution = Institution.objects.filter(pk=pk).first()
        if institution is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        members = institution.members.select_related("user").order_by("role", "display_name")
        programmes = institution.programmes.select_related("institution").order_by("-start_date", "name")
        return Response({**institution_json(institution), "members": [member_json(m) for m in members],
                         "programmes": [programme_json(p, user=request.user) for p in programmes]})


class MemberCreateView(APIView):
    """POST /api/v1/admin/institutions/<id>/members/ {"name", "email", "role", "language"?} — the member and
    their one-time set-password link (48 hours), returned only in this response."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        institution = Institution.objects.filter(pk=pk).first()
        if institution is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        name = (request.data.get("name") or "").strip()
        email = (request.data.get("email") or "").strip().lower()
        role = request.data.get("role")
        language = request.data.get("language") or ObserverLanguage.ARABIC
        if not name or "@" not in email or role not in MemberRole.values or language not in ObserverLanguage.values:
            return Response({"detail": "الاسم والبريد والدور (MANAGER أو ME أو FINANCE) مطلوبة، واللغة ar أو en."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            member, link = services.create_member(institution=institution, name=name[:200], email=email, role=role,
                                                  language=language, actor=request.user)
        except ValueError:
            return Response({"detail": "يوجد حساب بهذا البريد."}, status=status.HTTP_409_CONFLICT)
        return Response({"member": member_json(member), "set_password_link": link,
                         "link_valid_hours": LINK_VALID_HOURS}, status=status.HTTP_201_CREATED)


class MemberNewLinkView(APIView):
    """POST /api/v1/admin/institutions/<id>/members/<mid>/new-link/ — a fresh one-time link (48 hours); every
    earlier unused link of the member stops working."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk, mid):
        member = InstitutionMember.objects.select_related("user").filter(pk=mid, institution_id=pk).first()
        if member is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        link = new_link(member)
        _audit(request, "institution_member_link_issued", "InstitutionMember", member.pk, institution_id=pk)
        return Response({"member": member_json(member), "set_password_link": link, "link_valid_hours": LINK_VALID_HOURS})


# ── businesses ───────────────────────────────────────────────────────────────────

class BusinessProgrammeProfileView(APIView):
    """PATCH /api/v1/admin/businesses/<id>/programme-profile/ {"category"?, "capacity"?, "public_name_consent"?}
    — admin only. public_name_consent: the donor portal may show the business's name."""
    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        business = BusinessProfile.objects.filter(pk=pk).first()
        if business is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        changes = {}
        if "category" in request.data:
            category = request.data.get("category") or ""
            if category and category != business.category and not categories.choosable(category):
                return Response({"detail": "فئة غير معروفة أو موقوفة."}, status=status.HTTP_400_BAD_REQUEST)
            changes["category"] = category
        if "capacity" in request.data:
            capacity = request.data.get("capacity")
            if capacity is not None and (not isinstance(capacity, int) or isinstance(capacity, bool)
                                         or not 1 <= capacity <= 1000):
                return Response({"detail": "السعة عدد عمال وَثْب في اليوم: من ١ إلى ١٠٠٠، أو null."},
                                status=status.HTTP_400_BAD_REQUEST)
            changes["capacity"] = capacity
        for field, limit in (("support_wallet", 30), ("support_wallet_provider", 30)):
            if field in request.data:
                value = request.data.get(field) or ""
                if not isinstance(value, str) or len(value.strip()) > limit:
                    return Response({"detail": f"{field}: نص قصير."}, status=status.HTTP_400_BAD_REQUEST)
                changes[field] = value.strip()
        if "public_name_consent" in request.data:
            consent = request.data.get("public_name_consent")
            if not isinstance(consent, bool):
                return Response({"detail": "public_name_consent: true أو false."}, status=status.HTTP_400_BAD_REQUEST)
            changes["public_name_consent"] = consent
        if not changes:
            return Response({"detail": "أرسل category أو capacity أو public_name_consent."},
                            status=status.HTTP_400_BAD_REQUEST)
        before = {k: getattr(business, k) for k in changes}
        for k, v in changes.items():
            setattr(business, k, v)
        business.save(update_fields=list(changes))
        hidden = {"support_wallet"}  # never in the audit log: only whether it changed
        _audit(request, "business_programme_profile_set", "BusinessProfile", business.pk,
               before={k: v for k, v in before.items() if k not in hidden},
               after={k: v for k, v in changes.items() if k not in hidden},
               support_wallet_changed="support_wallet" in changes)
        return Response({"id": business.pk, "name": business.legal_name, "category": business.category,
                         "capacity": business.capacity, "public_name_consent": business.public_name_consent,
                         "support_wallet": business.support_wallet,
                         "support_wallet_provider": business.support_wallet_provider})


# ── programmes ───────────────────────────────────────────────────────────────────

def _parse(field, value):
    """Converts one request value to the model's type; raises ValueError with the field name."""
    if field in ("start_date", "end_date"):
        return datetime.date.fromisoformat(value)
    if field in ("reference_daily_wage", "support_per_day", "support_budget", "operating_days_per_week"):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise ValueError(field)
        return value
    if field == "institution":
        institution = Institution.objects.filter(pk=value).first()
        if institution is None:
            raise ValueError(field)
        return institution
    if field in ("funding_path", "eligibility", "payer"):
        choices = {"funding_path": FundingPath.values, "eligibility": Eligibility.values, "payer": Payer.values}[field]
        if value not in choices:
            raise ValueError(field)
        return value
    if not isinstance(value, str):
        raise ValueError(field)
    return value.strip()


def _parsed(data, fields):
    values, bad = {}, []
    for field in fields:
        if field in data:
            try:
                values[field] = _parse(field, data[field])
            except (ValueError, TypeError):
                bad.append(field)
    return values, bad


def _check_memberships(programme):
    """The existing rule: a business is in at most one programme for overlapping dates."""
    for m in programme.memberships.select_related("business"):
        clash = services.overlapping_membership(m.business, m.first_day, m.last_day, exclude_pk=m.pk)
        if clash:
            raise ValidationError({"businesses": f"«{m.business.legal_name}» في «{clash.programme.name}» في الفترة نفسها."})


class ProgrammeListView(APIView):
    """GET /api/v1/admin/programmes/ (?institution=<id>) and POST a simple programme."""
    permission_classes = [IsAdminRole]
    REQUIRED = ("name", "institution", "category", "start_date", "end_date", "reference_daily_wage",
                "support_per_day", "support_budget")

    def get(self, request):
        rows = Programme.objects.select_related("institution").order_by("-start_date", "name")
        if request.query_params.get("institution", "").isdigit():
            rows = rows.filter(institution_id=request.query_params["institution"])
        return Response([programme_json(p, user=request.user) for p in rows])

    def post(self, request):
        missing = [f for f in self.REQUIRED if request.data.get(f) in (None, "")]
        values, bad = _parsed(request.data, EDITABLE)
        if missing or bad:
            return Response({"detail": "تحقق من البيانات.", "missing": missing, "invalid": bad},
                            status=status.HTTP_400_BAD_REQUEST)
        institution = values["institution"]
        values.setdefault("funding_path", FundingPath.FUND if institution.kind == InstitutionKind.WATHB_FUND
                          else FundingPath.INSTITUTION_INDIRECT)
        values.setdefault("eligibility", Eligibility.OPEN)
        values.setdefault("operating_days_per_week", 6)
        values.setdefault("payer", Payer.INSTITUTION)
        if values["payer"] == Payer.WATHB and not settings.WATHB_PAYS_ENABLED:
            return Response({"error": "payer", "detail": PAYER_DISABLED}, status=status.HTTP_400_BAD_REQUEST)
        values["share_payment_method"] = values.get("share_payment_method") or default_share_method(
            values["funding_path"], values["payer"])
        try:
            programme = services.create_programme(actor=request.user, support_cap_per_day=values["support_per_day"],
                                                  **values)
        except ValidationError as exc:
            return Response(_errors(exc), status=status.HTTP_400_BAD_REQUEST)
        return Response(programme_json(programme, with_businesses=True, user=request.user),
                        status=status.HTTP_201_CREATED)


class ProgrammeDetailView(APIView):
    """GET/PATCH /api/v1/admin/programmes/<id>/. Before the start date any field may change; after it only a
    later end_date and a higher support_budget."""
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(programme_json(programme, with_businesses=True, user=request.user))

    def patch(self, request, pk):
        with transaction.atomic():
            programme = Programme.objects.select_for_update().filter(pk=pk).first()
            if programme is None:
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            if programme.cancelled_on:
                return Response({"error": "cancelled", "detail": CANCELLED_LOCKED}, status=status.HTTP_400_BAD_REQUEST)
            values, bad = _parsed(request.data, EDITABLE)
            unknown = [k for k in request.data if k not in EDITABLE]
            if bad or unknown:
                return Response({"detail": "تحقق من البيانات.", "invalid": bad + unknown},
                                status=status.HTTP_400_BAD_REQUEST)
            started = programme.stage != Stage.BEFORE_START
            if values.get("payer") == Payer.WATHB and programme.payer != Payer.WATHB \
                    and not settings.WATHB_PAYS_ENABLED:
                return Response({"error": "payer", "detail": PAYER_DISABLED}, status=status.HTTP_400_BAD_REQUEST)
            if "payer" in values and values["payer"] != programme.payer and (
                    started or ProgrammeMoney.objects.filter(programme=programme).exists()):
                return Response({"error": "payer", "detail": "لا يتغيّر الدافع بعد بداية البرنامج أو بعد تسجيل أي تحويل.",
                                 "locked_fields": ["payer"]}, status=status.HTTP_400_BAD_REQUEST)
            if started:
                locked = [k for k in values if k not in AFTER_START]
                if "end_date" in values and values["end_date"] <= programme.end_date:
                    locked.append("end_date")
                if "support_budget" in values and values["support_budget"] <= programme.support_budget:
                    locked.append("support_budget")
                if locked:
                    return Response({"detail": "بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية.",
                                     "locked_fields": locked}, status=status.HTTP_400_BAD_REQUEST)
            changes = {k: [str(getattr(programme, k + "_id" if k == "institution" else k)),
                           str(v.pk if k == "institution" else v)] for k, v in values.items()
                       if getattr(programme, k) != v}
            for k, v in values.items():
                setattr(programme, k, v)
            if not programme.share_payment_method:  # emptied by the admin: the path's default text
                programme.share_payment_method = default_share_method(programme.funding_path, programme.payer)
            elif "payer" in changes and programme.share_payment_method in (
                    WATHB_SHARE_METHOD, *DEFAULT_SHARE_METHOD.values()):
                programme.share_payment_method = default_share_method(programme.funding_path, programme.payer)
            programme.support_cap_per_day = programme.support_per_day
            try:
                programme.full_clean()
                programme.save()
                _check_memberships(programme)
            except ValidationError as exc:
                transaction.set_rollback(True)
                return Response(_errors(exc), status=status.HTTP_400_BAD_REQUEST)
            if not started and ({"start_date", "end_date"} & set(changes)):
                for m in programme.memberships.select_related("business"):
                    services.relink_open_jobs(m.business, request.user, reason="programme_dates_changed")
            if "operating_days_per_week" in changes:
                for m in programme.memberships.select_related("business").filter(business__capacity__isnull=False):
                    m.weekly_cap = m.business.capacity * programme.operating_days_per_week
                    m.save(update_fields=["weekly_cap"])
            if changes:
                _audit(request, "programme_updated", "Programme", programme.pk, changes=changes)
        return Response(programme_json(_programme(pk), with_businesses=True, user=request.user))


def suggested_businesses(category, start, end, programme=None):
    """Verified businesses of the category with a capacity, in no programme overlapping start..end (and not in
    `programme`), fewest supported verified days in the last 30 days first."""
    today = timezone.localdate()
    since = today - datetime.timedelta(days=30)
    recent = Q(job_listings__programme__isnull=False, job_listings__work_date__gte=since,
               job_listings__work_date__lte=today,
               job_listings__assignments__wage_obligation__status="VERIFIED_PAID",
               job_listings__assignments__wage_obligation__proof_level="WORKER_ACK")
    rows = BusinessProfile.objects.filter(verification_status="APPROVED", category=category, capacity__isnull=False)
    if programme is not None:
        rows = rows.exclude(programme_memberships__programme=programme)
    rows = (rows.annotate(supported_days_30=Count("job_listings__assignments", filter=recent, distinct=True))
            .order_by("supported_days_30", "legal_name"))
    return [{"id": b.pk, "name": b.legal_name, "capacity": b.capacity, "supported_days_30": b.supported_days_30,
             "is_test": b.is_test}
            for b in rows if not services.overlapping_membership(b, start, end)]


class SuggestedBusinessesView(APIView):
    """GET /api/v1/admin/programmes/<id>/suggested-businesses/ — for the programme's category and dates."""
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        if programme.cancelled_on:
            return Response([])  # a cancelled programme takes no business
        return Response(suggested_businesses(programme.category, programme.start_date, programme.end_date, programme))


class SuggestedBusinessesForNewView(APIView):
    """GET /api/v1/admin/programmes/suggested-businesses/?category=&start_date=&end_date= — the same list before
    the programme exists (step «المنشآت» of «برنامج جديد» in the admin app)."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        category = request.query_params.get("category", "")
        try:
            start = datetime.date.fromisoformat(request.query_params.get("start_date", ""))
            end = datetime.date.fromisoformat(request.query_params.get("end_date", ""))
        except ValueError:
            return Response({"detail": "start_date و end_date بصيغة YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        if not categories.choosable(category) or start > end:
            return Response({"detail": "فئة معروفة، وتاريخ بداية قبل النهاية."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(suggested_businesses(category, start, end))


class ProgrammeBusinessesView(APIView):
    """POST /api/v1/admin/programmes/<id>/businesses/ {"business_ids": [...], "joined_on"?} — all or none.
    joined_on defaults to the programme's start date; weekly_cap = capacity × operating days."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        if programme.cancelled_on:
            return Response({"error": "cancelled", "detail": CANCELLED_LOCKED}, status=status.HTTP_400_BAD_REQUEST)
        ids = request.data.get("business_ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids):
            return Response({"detail": "أرسل business_ids قائمة أرقام."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            joined_on = datetime.date.fromisoformat(request.data["joined_on"]) if request.data.get("joined_on") \
                else programme.start_date
        except (TypeError, ValueError):
            return Response({"detail": "تاريخ الانضمام بصيغة YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        businesses = {b.pk: b for b in BusinessProfile.objects.filter(pk__in=ids)}
        errors = {str(i): "غير موجود." for i in ids if i not in businesses}
        added = []
        with transaction.atomic():
            for i in dict.fromkeys(ids):
                if i not in businesses:
                    continue
                if ProgrammeBusiness.objects.filter(programme=programme, business_id=i).exists():
                    errors[str(i)] = "في البرنامج من قبل."
                    continue
                try:
                    added.append(services.add_business(programme, businesses[i], joined_on, actor=request.user))
                except ValueError as exc:
                    errors[str(i)] = str(exc)
            if errors:
                transaction.set_rollback(True)
                return Response({"detail": "لم تُضَف أي منشأة.", "errors": errors}, status=status.HTTP_400_BAD_REQUEST)
        return Response([membership_json(m) for m in added], status=status.HTTP_201_CREATED)


class PayoutConsentView(APIView):
    """POST /api/v1/admin/programmes/<id>/businesses/<pb_id>/payout-consent/ {"note"} — the business agreed (how,
    in the note) that the programme's institution sees its support wallet in the FINANCE payments file.
    POST …/payout-consent/withdraw/ {"note"?} — consent withdrawn. Both audited, never with the wallet."""
    permission_classes = [IsAdminRole]
    withdraw = False

    def post(self, request, pk, pb_id):
        from programmes import payout
        membership = ProgrammeBusiness.objects.select_related("programme", "business").filter(
            pk=pb_id, programme_id=pk).first()
        if membership is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        note = str(request.data.get("note") or "").strip()[:300]
        if self.withdraw:
            if not membership.payout_wallet_consent_at:
                return Response({"detail": "لا موافقة مسجّلة."}, status=status.HTTP_409_CONFLICT)
            membership.payout_wallet_consent_at = membership.payout_wallet_consent_by = None
            membership.payout_wallet_consent_note = ""
            action = "payout_wallet_consent_withdrawn"
        else:
            if not payout.payer_is_institution(membership.programme):
                return Response({"detail": "برامج الصندوق يدفعها وَثْب، فلا ملف دفع للمؤسسة."},
                                status=status.HTTP_400_BAD_REQUEST)
            if not note:
                return Response({"error": "note", "detail": "اكتب كيف وافقت المنشأة، مثل «وافق بالتلفون يوم كذا»."},
                                status=status.HTTP_400_BAD_REQUEST)
            membership.payout_wallet_consent_at = timezone.now()
            membership.payout_wallet_consent_by = request.user
            membership.payout_wallet_consent_note = note
            action = "payout_wallet_consent_recorded"
        membership.save(update_fields=["payout_wallet_consent_at", "payout_wallet_consent_by",
                                       "payout_wallet_consent_note"])
        _audit(request, action, "ProgrammeBusiness", membership.pk, programme_id=membership.programme_id,
               business_id=membership.business_id, note=note)
        return Response(membership_json(membership))


class ProgrammeBusinessLeaveView(APIView):
    """POST /api/v1/admin/programmes/<id>/businesses/<pb_id>/leave/ {"left_on"?} (default today)."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk, pb_id):
        membership = ProgrammeBusiness.objects.select_related("programme", "business").filter(
            pk=pb_id, programme_id=pk).first()
        if membership is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        if membership.left_on:
            return Response({"detail": "غادرت المنشأة البرنامج من قبل."}, status=status.HTTP_409_CONFLICT)
        try:
            left_on = datetime.date.fromisoformat(request.data["left_on"]) if request.data.get("left_on") \
                else timezone.localdate()
        except (TypeError, ValueError):
            return Response({"detail": "تاريخ المغادرة بصيغة YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        if not membership.first_day <= left_on <= membership.programme.end_date:
            return Response({"detail": "تاريخ المغادرة بين انضمام المنشأة ونهاية البرنامج."},
                            status=status.HTTP_400_BAD_REQUEST)
        services.leave_business(membership, left_on, actor=request.user, ip=client_ip(request))
        return Response(membership_json(membership))


class ProgrammeCancelView(APIView):
    """POST /api/v1/admin/programmes/<id>/cancel/ {"note"?} — any programme (fund, institution or «وَثْب يدفع عنكم»),
    before its start date and once (programmes.services.cancel_programme): its memberships end today, it is never
    linked to an opportunity again and it leaves the fund's check and the donors' choices. A «وَثْب يدفع عنكم»
    balance keeps its own rule (programmes.wathb: the whole amount goes back within 14 days). Returns the programme."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        note = str(request.data.get("note") or "").strip()
        try:
            services.cancel_programme(programme, request.user, note=note, ip=client_ip(request))
        except services.CancelError as exc:
            code = str(exc)
            return Response({"error": code, "detail": services.CANCEL_ERRORS[code]},
                            status=status.HTTP_400_BAD_REQUEST)
        return Response(programme_json(_programme(pk), with_businesses=True, user=request.user))


class DemoSimulateWeekView(APIView):
    """POST /api/v1/admin/demo/simulate-week/ {"programme": <id>, "week"?: "YYYY-MM-DD"} — demo service only
    (DEMO_MODE): one week of accepted tasks and worker-acknowledged wages for the programme's test businesses,
    within each one's weekly cap. Without "week": the earliest started week that has no days yet."""
    permission_classes = [IsAdminRole]

    def post(self, request):
        from django.conf import settings
        from programmes.simulation import SimulationError, simulate_week
        if not getattr(settings, "DEMO_MODE", False):
            return Response({"detail": "متاح في الخدمة التجريبية فقط."}, status=status.HTTP_403_FORBIDDEN)
        programme = _programme(request.data.get("programme")) if str(request.data.get("programme", "")).isdigit() else None
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            week = datetime.date.fromisoformat(request.data["week"]) if request.data.get("week") else None
            result = simulate_week(programme, request.user, week, ip=client_ip(request))
        except (TypeError, ValueError):
            return Response({"detail": "الأسبوع بصيغة YYYY-MM-DD (يوم سبت)."}, status=status.HTTP_400_BAD_REQUEST)
        except SimulationError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({**result, "summary": summary(programme)}, status=status.HTTP_201_CREATED)


class ProgrammeSummaryView(APIView):
    """GET /api/v1/admin/programmes/<id>/summary/ — the /org/ dashboard's numbers."""
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(summary(programme))
