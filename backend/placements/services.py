"""Placements, phase 1 rules shared by the worker API, the institution portal and the admin panel. Every change is
audited (programmes.services.audit). Nothing here orders workers by any qualification field."""
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from accounts.models import BusinessProfile, HostKind, Role, User
from accounts.utils import normalize_phone
from placements import consent as consent_texts
from placements.models import (
    ConsentKind, QualificationCheck, QualificationConsent, Speciality, WorkerQualification,
)
from programmes.models import EligibleWorker, MemberRole, ProgrammeKind
from programmes.services import audit

# The members who may review a qualification and mark it checked (section 7): never FINANCE.
REVIEWING_ROLES = (MemberRole.MANAGER, MemberRole.ME)
TRUST_LABELS = {"DECLARED": "مصرَّح به", "DOCUMENT_CHECKED": "موثّق بمستند", "PROVEN_BY_WORK": "مثبت بالعمل"}


def enabled():
    return bool(settings.PLACEMENTS_ENABLED)


def documents_enabled():
    return enabled() and bool(settings.QUALIFICATION_DOCUMENTS_ENABLED)


# ── the worker's own record ──────────────────────────────────────────────────────

def get_or_create(worker):
    qualification, _ = WorkerQualification.objects.get_or_create(worker=worker)
    return qualification


def reference_business(qualification):
    """The verified Wathb business whose contact or account phone is the reference's phone, or None. Shown as linked
    (its name), never as a number."""
    phone = qualification.reference_phone
    if not phone:
        return None
    return (BusinessProfile.objects.filter(verification_status="APPROVED")
            .filter(models_q(phone)).select_related("user").order_by("pk").first())


def models_q(phone):
    from django.db.models import Q
    return Q(contact_phone=phone) | Q(user__phone=phone)


def tidy_reference_phone(raw):
    """A Palestinian mobile is kept in E.164; anything else is refused (ValueError), an empty value clears it."""
    raw = (raw or "").strip()
    return normalize_phone(raw) if raw else ""


# ── consents ─────────────────────────────────────────────────────────────────────

def consent_state(worker, kind):
    """The latest record of the kind, or None: given when its given is True."""
    return QualificationConsent.objects.filter(worker=worker, kind=kind).order_by("-recorded_at", "-pk").first()


def consent_given(worker, kind):
    latest = consent_state(worker, kind)
    return bool(latest and latest.given)


def record_consent(worker, kind, given, ip=None):
    """A new record (never an edit). Giving records the current text version; withdrawing records the version
    given. Audited."""
    version = consent_texts.TEXTS[kind][0]
    row = QualificationConsent.objects.create(worker=worker, kind=kind, text_version=version, given=bool(given),
                                              ip_address=ip)
    audit(worker, "qualification_consent_given" if given else "qualification_consent_withdrawn",
          "QualificationConsent", row.pk, ip=ip, kind=kind, text_version=version)
    return row


# ── the document ─────────────────────────────────────────────────────────────────

class DocumentRefused(Exception):
    """code: disabled, consent, missing, size, type."""

    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


def _detect_type(upload):
    head = upload.read(2048)
    upload.seek(0)
    try:
        import magic as _magic
        return _magic.from_buffer(head, mime=True)
    except Exception:
        from wages.views import _detect_mime_from_bytes
        return _detect_mime_from_bytes(head)


@transaction.atomic
def store_document(qualification, upload, ip=None):
    """The certificate, stored as payment evidence files are. Refused while uploads are off, without the document
    consent, or for a file too big or of another type than JPEG, PNG or PDF."""
    worker = qualification.worker
    if not documents_enabled():
        raise DocumentRefused("disabled", "رفع مستندات المؤهل متوقف حاليًا.")
    if not consent_given(worker, ConsentKind.DOCUMENT_UPLOAD):
        raise DocumentRefused("consent", "وافق أولًا على شروط رفع المستند.")
    if upload is None:
        raise DocumentRefused("missing", "لم يتم إرفاق ملف.")
    if upload.size > settings.MAX_UPLOAD_SIZE_BYTES:
        raise DocumentRefused("size", "حجم الملف يتجاوز الحد المسموح.")
    detected = _detect_type(upload)
    if detected not in settings.ALLOWED_UPLOAD_CONTENT_TYPES:
        raise DocumentRefused("type", "نوع الملف غير مسموح. الأنواع المسموحة: صورة JPEG أو PNG أو ملف PDF.")
    if qualification.document:
        qualification.document.delete(save=False)
    qualification.document = upload
    qualification.document_name = upload.name[:255]
    qualification.document_content_type = detected
    qualification.document_size = upload.size
    qualification.document_uploaded_at = timezone.now()
    qualification.save()
    audit(worker, "qualification_document_uploaded", "WorkerQualification", qualification.pk, ip=ip,
          content_type=detected, size=upload.size)
    return qualification


@transaction.atomic
def remove_document(qualification, actor=None, ip=None):
    if not qualification.document:
        return qualification
    qualification.document.delete(save=False)
    qualification.document = ""
    qualification.document_name = qualification.document_content_type = ""
    qualification.document_size = qualification.document_uploaded_at = None
    qualification.save()
    audit(actor or qualification.worker, "qualification_document_removed", "WorkerQualification", qualification.pk,
          ip=ip)
    return qualification


# ── who may see what ─────────────────────────────────────────────────────────────

def listing_programmes(worker, institution=None):
    """The programmes whose list the worker is on (linked rows, not via_task), optionally of one institution."""
    rows = EligibleWorker.objects.filter(worker=worker, via_task=False).select_related("programme__institution")
    if institution is not None:
        rows = rows.filter(programme__institution=institution)
    return [e.programme for e in rows.order_by("programme__start_date", "programme_id")]


def member_may_review(member, worker):
    """A MANAGER or ME member of an institution whose programme lists the worker (section 7). The document and the
    qualification page follow this rule; FINANCE never reviews."""
    if member is None or member.role not in REVIEWING_ROLES:
        return False
    return EligibleWorker.objects.filter(worker=worker, via_task=False, programme__institution=member.institution).exists()


def may_see_document(user, worker):
    """The worker themself, the Wathb admin, or a reviewing member of a listing institution. Never a host (business),
    a donor (funder), an observer, another worker or another institution."""
    if user is None or not user.is_authenticated:
        return False
    if user.pk == worker.pk or user.role == Role.ADMIN:
        return True
    if user.role == Role.INSTITUTION:
        return member_may_review(getattr(user, "institution_member", None), worker)
    return False


# ── trust levels ─────────────────────────────────────────────────────────────────

def proven_days(qualification):
    """Verified days (the worker confirmed the wage, proof WORKER_ACK) in the speciality's category. 0 without a
    speciality or a category for it."""
    speciality = qualification.speciality
    if speciality is None or not speciality.category:
        return 0
    from wages.models import ProofLevel, WageObligation, WageObligationStatus
    return WageObligation.objects.filter(
        assignment__worker=qualification.worker, assignment__job__category=speciality.category,
        status=WageObligationStatus.VERIFIED_PAID, proof_level=ProofLevel.WORKER_ACK).count()


def trust(qualification, programme=None):
    """The three levels as the apps and the portal show them: declared (always, once the record exists), the
    document checks (all, or the one of a programme) and the count of days proven by work."""
    checks = qualification.checks.select_related("programme", "checked_by").order_by("checked_at")
    if programme is not None:
        checks = checks.filter(programme=programme)
    return {
        "declared": True,
        "document_checked": [{"programme_id": c.programme_id, "programme_name": c.programme.name,
                              "checked_at": c.checked_at.isoformat(), "by_role": _checker_role(c.checked_by)}
                             for c in checks],
        "proven_by_work_days": proven_days(qualification),
        "labels": TRUST_LABELS,
    }


def _checker_role(user):
    if user.role == Role.ADMIN:
        return "WATHB"
    member = getattr(user, "institution_member", None)
    return member.role if member else user.role


@transaction.atomic
def mark_checked(qualification, programme, actor, note="", ip=None):
    """DOCUMENT_CHECKED for the programme: the actor saw the certificate (outside the app, or the uploaded file) and
    says so. Idempotent: an existing check stays as first recorded."""
    check, created = QualificationCheck.objects.get_or_create(
        qualification=qualification, programme=programme, defaults={"checked_by": actor, "note": note[:300]})
    if created:
        audit(actor, "qualification_checked", "QualificationCheck", check.pk, ip=ip, programme_id=programme.pk,
              worker_id=str(qualification.worker_id), note=note[:300])
    return check


@transaction.atomic
def unmark_checked(qualification, programme, actor, ip=None):
    check = QualificationCheck.objects.filter(qualification=qualification, programme=programme).first()
    if check is None:
        return False
    pk = check.pk
    check.delete()
    audit(actor, "qualification_check_removed", "QualificationCheck", pk, ip=ip, programme_id=programme.pk,
          worker_id=str(qualification.worker_id))
    return True


# ── candidates ───────────────────────────────────────────────────────────────────

def candidate_pool(programme, speciality=None):
    """Workers who filled a qualification and whose latest CANDIDATE_VISIBILITY consent is given, not yet on the
    programme's list. In registration order and nothing else: no ordering by any qualification field."""
    given = {}
    for row in QualificationConsent.objects.filter(kind=ConsentKind.CANDIDATE_VISIBILITY).order_by("recorded_at", "pk"):
        given[row.worker_id] = row.given  # the latest record wins
    worker_ids = [w for w, ok in given.items() if ok]
    listed = set(EligibleWorker.objects.filter(programme=programme, worker__isnull=False)
                 .values_list("worker_id", flat=True))
    rows = (WorkerQualification.objects.filter(worker_id__in=worker_ids, worker__is_active=True,
                                               worker__role=Role.WORKER, worker__deleted_at__isnull=True)
            .exclude(worker_id__in=listed).select_related("worker__worker_profile", "speciality")
            .order_by("worker__date_joined", "pk"))
    if speciality is not None:
        rows = rows.filter(speciality=speciality)
    return list(rows)


def tick_candidates(programme, worker_ids, actor, ip=None):
    """Adds the ticked candidates to the programme's list through the existing eligible-worker service (hashed and
    matched as an import is), never around it. Only workers in the pool. Returns the workers added."""
    from programmes import services as programme_services
    pool = {q.worker_id: q.worker for q in candidate_pool(programme)}
    added = []
    for worker_id in worker_ids:
        worker = pool.get(worker_id)
        if worker is None:
            continue
        result = programme_services.add_eligible_worker(programme, worker.phone, reference="candidate", actor=actor,
                                                        ip=ip)
        if result.summary["matched"]:
            audit(actor, "candidate_ticked", "EligibleWorker", "", ip=ip, programme_id=programme.pk,
                  worker_id=str(worker.pk))
            added.append(worker)
    return added


def candidates_available(programme):
    """The pool is offered for placement programmes with a list (section 7)."""
    return enabled() and programme is not None and programme.kind == ProgrammeKind.PLACEMENT


# ── host kind ────────────────────────────────────────────────────────────────────

def set_host_kind(admin, business, kind, ip=None):
    if kind not in HostKind.values:
        raise ValueError("host_kind")
    before = business.host_kind
    if before == kind:
        return False
    business.host_kind = kind
    business.save(update_fields=["host_kind"])
    audit(admin, "business_host_kind_set", "BusinessProfile", business.pk, ip=ip, before=before, after=kind)
    return True


# ── specialities ─────────────────────────────────────────────────────────────────

def speciality_options(lang="ar", active_only=True):
    rows = Speciality.objects.filter(active=True) if active_only else Speciality.objects.all()
    return [{"value": s.code, "label": s.name_en if lang == "en" else s.name_ar} for s in rows]


def worker_qualification_for(user):
    """The qualification record of a worker user, or None (no row is created by a reader)."""
    return WorkerQualification.objects.filter(worker=user).select_related("speciality").first()


def placement_settings_json(programme):
    return {"kind": programme.kind, "kind_display": programme.get_kind_display(),
            "pay_period": programme.pay_period, "pay_period_display": programme.get_pay_period_display(),
            "pay_grace_days": programme.pay_grace_days, "absence_threshold_days": programme.absence_threshold_days,
            "daily_hours_cap": programme.daily_hours_cap, "weekly_hours_cap": programme.weekly_hours_cap,
            "retention_months": programme.retention_months}


def user_label(user):
    return getattr(getattr(user, "worker_profile", None), "full_name", "") or str(user.pk)


def worker_user(pk):
    return User.objects.filter(pk=pk, role=Role.WORKER).first()
