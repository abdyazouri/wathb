"""Programme rules shared by the admin commands, the API and the /org/ pages. Every change is audited."""
import csv
import hashlib
import hmac
import io
import uuid

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Role, User
from accounts.utils import normalize_phone
from programmes.models import (
    EligibleWorker, Institution, InstitutionMember, Programme, ProgrammeBusiness, assign_pseudonym_and_save,
)

INSTITUTION_PHONE_PREFIX = "org-"


def audit(actor, action, model_name, object_id, ip=None, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=actor, action=action, model_name=model_name, object_id=str(object_id or ""),
                              details=details, ip_address=ip)


# ── phone fingerprints ───────────────────────────────────────────────────────────

def phone_hash(raw_phone):
    """HMAC-SHA256 of the normalised number (+970…) with ELIGIBILITY_HASH_KEY. Raises ValueError for a
    number that is not a Palestinian mobile, ImproperlyConfigured when the key is not set."""
    key = settings.ELIGIBILITY_HASH_KEY
    if not key:
        raise ImproperlyConfigured("ELIGIBILITY_HASH_KEY is not set.")
    phone = normalize_phone(raw_phone)
    return hmac.new(key.encode(), phone.encode(), hashlib.sha256).hexdigest()


# ── institutions and members ─────────────────────────────────────────────────────

def create_institution(*, name, kind, notes="", actor=None):
    institution = Institution.objects.create(name=name, kind=kind, notes=notes)
    audit(actor, "institution_created", "Institution", institution.pk, name=name, kind=kind)
    return institution


@transaction.atomic
def create_member(*, institution, name, email, role, language="ar", actor=None):
    """Returns (member, one-time set-password link). No password is ever set or shown."""
    from observers.tokens import set_password_link
    email = email.strip().lower()
    if User.objects.filter(email__iexact=email).exists():
        raise ValueError(f"An account with {email} already exists.")
    user = User(phone=INSTITUTION_PHONE_PREFIX + uuid.uuid4().hex[:11], email=email, role=Role.INSTITUTION,
                is_verified=False, is_staff=False)
    user.set_unusable_password()
    user.save()
    member = InstitutionMember.objects.create(user=user, institution=institution, role=role, display_name=name,
                                              language=language)
    audit(actor, "institution_member_created", "InstitutionMember", member.pk,
          institution_id=institution.pk, role=role)
    return member, set_password_link(user, "programmes:set-password")


@transaction.atomic
def create_programme(*, actor=None, **fields):
    programme = Programme(**fields)
    programme.full_clean()
    programme.save()
    audit(actor, "programme_created", "Programme", programme.pk, institution_id=programme.institution_id,
          name=programme.name, start_date=str(programme.start_date), end_date=str(programme.end_date),
          support_per_day=programme.support_per_day, support_cap_per_day=programme.support_cap_per_day,
          support_budget=programme.support_budget,
          weekly_days_cap_per_business=programme.weekly_days_cap_per_business)
    return programme


# ── businesses ───────────────────────────────────────────────────────────────────

def overlapping_membership(business, start, end, programme_end=None, exclude_pk=None):
    """Another programme membership of this business whose days overlap [start, end]."""
    for m in ProgrammeBusiness.objects.filter(business=business).exclude(pk=exclude_pk).select_related("programme"):
        if m.first_day <= end and start <= m.last_day:
            return m
    return None


@transaction.atomic
def add_business(programme, business, joined_on=None, actor=None):
    joined_on = joined_on or max(timezone.localdate(), programme.start_date)
    if business.verification_status != "APPROVED":
        raise ValueError("Only verified businesses can join a programme.")
    if not programme.start_date <= joined_on <= programme.end_date:
        raise ValueError("The joining date must be within the programme.")
    clash = overlapping_membership(business, max(joined_on, programme.start_date), programme.end_date)
    if clash:
        raise ValueError(f"This business is already in «{clash.programme.name}» in that period.")
    weekly_cap = business.capacity * programme.operating_days_per_week if business.capacity else None
    membership = ProgrammeBusiness.objects.create(programme=programme, business=business, joined_on=joined_on,
                                                  weekly_cap=weekly_cap)
    audit(actor, "programme_business_added", "ProgrammeBusiness", membership.pk,
          programme_id=programme.pk, business_id=business.pk, joined_on=str(joined_on), weekly_cap=weekly_cap)
    return membership


def programme_for(business, work_date):
    """The programme a business's work opportunity on work_date belongs to, or None."""
    for m in ProgrammeBusiness.objects.filter(business=business).select_related("programme"):
        if m.covers(work_date):
            return m.programme
    return None


# ── eligible workers ─────────────────────────────────────────────────────────────

def is_eligible(worker, programme_id):
    return EligibleWorker.objects.filter(programme_id=programme_id, worker=worker).exists()


def eligible_programme_ids(worker):
    return set(EligibleWorker.objects.filter(worker=worker).values_list("programme_id", flat=True))


class ImportResult:
    def __init__(self):
        self.added_matched = 0
        self.added_unregistered = 0
        self.already_listed = 0
        self.invalid_rows = []  # row numbers only: a phone is never echoed back

    @property
    def summary(self):
        return {"matched": self.added_matched, "not_registered_yet": self.added_unregistered,
                "already_listed": self.already_listed, "invalid_rows": self.invalid_rows}


@transaction.atomic
def import_workers(programme, csv_text, actor=None, ip=None):
    """CSV with the columns phone and ref. Each number is matched to a registered worker or kept only as
    its HMAC fingerprint. Phones are never stored, logged or returned."""
    result = ImportResult()
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    fields = {(f or "").strip().lower() for f in (reader.fieldnames or [])}
    if "phone" not in fields:
        raise ValueError("The CSV needs a «phone» column (and optionally «ref»).")
    for number, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        try:
            fingerprint = phone_hash(row.get("phone", ""))
            phone = normalize_phone(row.get("phone", ""))
        except ValueError:
            result.invalid_rows.append(number)
            continue
        if EligibleWorker.objects.filter(programme=programme, phone_hash=fingerprint).exists():
            result.already_listed += 1
            continue
        worker = User.objects.filter(phone=phone, role=Role.WORKER, deleted_at__isnull=True).first()
        if worker is not None and EligibleWorker.objects.filter(programme=programme, worker=worker).exists():
            result.already_listed += 1
            continue
        eligible = EligibleWorker(programme=programme, worker=worker, reference=row.get("ref", "")[:100],
                                  phone_hash=fingerprint, matched_at=timezone.now() if worker else None)
        assign_pseudonym_and_save(eligible)
        if worker:
            result.added_matched += 1
        else:
            result.added_unregistered += 1
    audit(actor, "eligible_workers_imported", "Programme", programme.pk, ip=ip, **result.summary)
    return result


def match_new_worker(user):
    """A worker who registers with a number on a programme list is linked to it (programmes.signals)."""
    if user.role != Role.WORKER or not settings.ELIGIBILITY_HASH_KEY:
        return 0
    try:
        fingerprint = phone_hash(user.phone)
    except (ValueError, ImproperlyConfigured):
        return 0
    matched = 0
    for eligible in EligibleWorker.objects.filter(phone_hash=fingerprint, worker__isnull=True):
        if EligibleWorker.objects.filter(programme_id=eligible.programme_id, worker=user).exists():
            continue
        eligible.worker = user
        eligible.matched_at = timezone.now()
        eligible.save(update_fields=["worker", "matched_at"])
        audit(None, "eligible_worker_matched", "EligibleWorker", eligible.pk, programme_id=eligible.programme_id)
        matched += 1
    return matched


def programmes_for_member(member):
    return Programme.objects.filter(institution=member.institution).order_by("-start_date", "name")


def worker_programme_filter(worker):
    """Q for work opportunities a worker may see: not in a programme, in an OPEN programme, or in a LIST
    programme they are on the list of."""
    from programmes.models import Eligibility
    return (Q(programme__isnull=True) | Q(programme__eligibility=Eligibility.OPEN)
            | Q(programme_id__in=eligible_programme_ids(worker)))


def supported_note(job):
    """The line the worker apps show on a supported opportunity of an OPEN programme, else None."""
    from programmes.models import Eligibility
    programme = job.programme
    if programme is None or programme.eligibility != Eligibility.OPEN:
        return None
    return f"هذه الفرصة مدعومة من {programme.institution.name}."
