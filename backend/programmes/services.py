"""Programme rules shared by the admin commands, the API and the /org/ pages. Every change is audited."""
import csv
import datetime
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
from accounts.utils import normalize_phone, tidy_phone
from programmes.models import (
    EligibleWorker, Institution, InstitutionKind, InstitutionMember, Programme, ProgrammeBusiness,
    assign_pseudonym_and_save,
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
def issue_member_link(member, actor=None, ip=None):
    """A fresh one-time set-password link (48 hours) for an institution member; earlier unused ones stop working.
    Returned once, never logged (the API and the admin web panel)."""
    from programmes.tokens import new_link
    link = new_link(member)
    audit(actor, "institution_member_link_issued", "InstitutionMember", member.pk, ip=ip,
          institution_id=member.institution_id)
    return link


class FundInstitutionError(ValueError):
    """A «صندوق وَثْب» institution takes no members: the /org/ pages are written for an institution's own programmes,
    not the fund's."""

    def __init__(self):
        super().__init__("A Wathb Fund institution takes no members: the /org/ pages do not show the fund's "
                         "programmes correctly.")


FUND_NO_MEMBERS = "مؤسسة «صندوق وَثْب» لا تقبل أعضاء، لأن صفحات حساب المؤسسة لا تعرض برامج الصندوق كما هي."


def create_member(*, institution, name, email, role, language="ar", actor=None):
    """Returns (member, one-time set-password link). No password is ever set or shown. Refuses a «صندوق وَثْب»
    institution (FundInstitutionError); members that already exist are left as they are."""
    if institution.kind == InstitutionKind.WATHB_FUND:
        raise FundInstitutionError()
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
    from programmes.tokens import new_link
    return member, new_link(member)


@transaction.atomic
def create_programme(*, actor=None, **fields):
    programme = Programme(**fields)
    programme.full_clean()
    programme.save()
    audit(actor, "programme_created", "Programme", programme.pk, institution_id=programme.institution_id,
          name=programme.name, start_date=str(programme.start_date), end_date=str(programme.end_date),
          support_per_day=programme.support_per_day, support_cap_per_day=programme.support_cap_per_day,
          support_budget=programme.support_budget,
          weekly_days_cap_per_business=programme.weekly_days_cap_per_business, payer=programme.payer)
    return programme


# ── businesses ───────────────────────────────────────────────────────────────────

def overlapping_membership(business, start, end, programme_end=None, exclude_pk=None):
    """Another programme membership of this business whose days overlap [start, end]. A cancelled programme holds no
    days."""
    for m in ProgrammeBusiness.objects.filter(business=business, programme__cancelled_on__isnull=True).exclude(
            pk=exclude_pk).select_related("programme"):
        if m.first_day <= end and start <= m.last_day:
            return m
    return None


@transaction.atomic
def add_business(programme, business, joined_on=None, actor=None):
    if programme.cancelled_on or Programme.objects.filter(pk=programme.pk, cancelled_on__isnull=False).exists():
        raise ValueError(CANCEL_ERRORS["already_cancelled"])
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
    relink_open_jobs(business, actor, reason="business_joined")
    return membership


@transaction.atomic
def leave_business(membership, left_on, actor=None, ip=None):
    """The business leaves on left_on. Its opportunities in the programme dated after that day lose the support,
    unless a worker has been accepted: those stay supported until their task ends."""
    membership.left_on = left_on
    membership.save(update_fields=["left_on"])
    audit(actor, "programme_business_left", "ProgrammeBusiness", membership.pk, ip=ip,
          programme_id=membership.programme_id, business_id=membership.business_id, left_on=str(left_on))
    from assignments.models import AssignmentStatus
    from jobs.models import ApplicationStatus, JobListing
    accepted = (Q(applications__status=ApplicationStatus.ACCEPTED)
                | Q(assignments__status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE,
                                             AssignmentStatus.COMPLETED]))
    jobs = (JobListing.objects.filter(business=membership.business, programme=membership.programme,
                                      work_date__gt=left_on).exclude(accepted).distinct())
    for job in jobs:
        _set_job_programme(job, None, actor, reason="business_left")
    return membership


def _set_job_programme(job, programme, actor, reason):
    previous = job.programme_id
    job.programme = programme
    job.save(update_fields=["programme"])
    if programme is not None:
        audit(actor, "job_programme_linked", "JobListing", job.pk, programme_id=programme.pk, reason=reason,
              previous_programme_id=previous)
    else:
        audit(actor, "job_programme_unlinked", "JobListing", job.pk, programme_id=previous, reason=reason)


def relink_open_jobs(business, actor=None, reason=""):
    """Published opportunities of the business with no application yet follow its programme memberships: linked
    when their work date falls inside a programme, unlinked otherwise. Opportunities with applicants stay as they
    are. Every change is audited."""
    from jobs.models import JobListing, JobListingStatus
    changed = 0
    for job in JobListing.objects.filter(business=business, status=JobListingStatus.PUBLISHED,
                                         applications__isnull=True).select_related("business"):
        programme = programme_for(business, job.work_date, job=job)
        if job.programme_id != (programme.pk if programme else None):
            _set_job_programme(job, programme, actor, reason)
            changed += 1
    return changed


# ── cancelling before the start ──────────────────────────────────────────────────

class CancelError(Exception):
    pass


CANCEL_ERRORS = {
    "started": "بدأ البرنامج، فلا يُلغى. يمكن إنهاؤه بتقديم تاريخ النهاية.",
    "already_cancelled": "أُلغي البرنامج من قبل.",
}


def can_cancel(programme, today=None):
    """Any programme, before its start date and only once."""
    return programme.cancelled_on is None and (today or timezone.localdate()) < programme.start_date


def cancel_programme(programme, actor, note="", ip=None, check=None):
    """Cancelled before its start (any funding path and payer): cancelled_on is today, every membership ends today
    (services.leave_business, so it never overlaps another programme), and the businesses' open opportunities follow
    their memberships again (relink_open_jobs: a cancelled programme is never linked). Audited with who and why.
    check(programme) runs on the locked row first (the WATHB money rules). Money is untouched here: a «وَثْب يدفع
    عنكم» balance follows programmes.wathb (nothing supported, the whole amount back within 14 days)."""
    with transaction.atomic():
        programme = Programme.objects.select_for_update().select_related("institution").get(pk=programme.pk)
        if check is not None:
            check(programme)
        if programme.cancelled_on:
            raise CancelError("already_cancelled")
        today = timezone.localdate()
        if today >= programme.start_date:
            raise CancelError("started")
        programme.cancelled_on = today
        programme.save(update_fields=["cancelled_on"])
        memberships = list(programme.memberships.select_related("business"))
        ended = [m for m in memberships if m.left_on is None or m.left_on > today]
        audit(actor, "programme_cancelled", "Programme", programme.pk, ip=ip, note=(note or "")[:300],
              funding_path=programme.funding_path, payer=programme.payer, memberships_ended=len(ended))
        for m in ended:
            leave_business(m, today, actor=actor, ip=ip)
        for m in memberships:
            relink_open_jobs(m.business, actor, reason="programme_cancelled")
    return programme


def programme_for(business, work_date, job=None):
    """The programme a business's work opportunity on work_date belongs to, or None. A FUND programme supports
    only its operating days in the weeks the fund's weekly check activated (fund.ProgrammeWeek). A «وَثْب يدفع عنكم»
    programme supports only its operating days from the day it was funded, and only while the money not yet committed
    covers the opportunity (programmes.wathb.can_link): we never promise support that is not there. In a week under
    the reserved wage balance, reserve.linking decides (a funded seat, the reference wage, the capacity). A programme
    cancelled before its start is never linked."""
    from reserve import linking
    decided = linking.decide(business, work_date, job)
    if decided is not None:
        return None if decided == linking.NO else decided
    for m in ProgrammeBusiness.objects.filter(business=business, programme__cancelled_on__isnull=True).select_related(
            "programme__institution"):
        if m.covers(work_date):
            from programmes import payout
            from programmes.models import FundingPath
            if payout.wathb_pays(m.programme):
                from fund.daily import operating_day
                from programmes import wathb
                if not operating_day(m.programme, work_date):
                    return None
                if job is None:
                    from jobs.models import JobListing
                    job = JobListing(business=business, work_date=work_date, num_workers_needed=1)
                return m.programme if wathb.can_link(m.programme, job) else None
            if m.programme.funding_path == FundingPath.FUND:
                from fund.models import ProgrammeWeek
                from programmes.ledger import week_start
                start = week_start(work_date)
                if (work_date - start).days >= m.programme.operating_days_per_week:
                    return None  # only the operating days (the first N from Saturday), which the reserve covers
                if not ProgrammeWeek.objects.filter(programme=m.programme, week_start=start).exists():
                    return None
            return m.programme
    return None


# ── eligible workers ─────────────────────────────────────────────────────────────

def is_eligible(worker, programme_id):
    return EligibleWorker.objects.filter(programme_id=programme_id, worker=worker, via_task=False).exists()


def eligible_programme_ids(worker):
    return set(EligibleWorker.objects.filter(worker=worker, via_task=False).values_list("programme_id", flat=True))


def ensure_pseudonym(programme, worker):
    """OPEN programmes: a worker gets a pseudonym («عامل N», random and fixed within the programme, as on the
    list) at their first accepted task. The row is marked via_task: it never makes anyone eligible and is not
    counted as listed. Returns the new row, or None when the worker already has one."""
    if EligibleWorker.objects.filter(programme=programme, worker=worker).exists():
        return None
    try:
        fingerprint = phone_hash(worker.phone)
    except (ValueError, ImproperlyConfigured):
        fingerprint = hashlib.sha256(f"wathb-worker:{worker.pk}".encode()).hexdigest()  # no phone involved
    eligible = EligibleWorker.objects.filter(programme=programme, phone_hash=fingerprint, worker__isnull=True).first()
    if eligible is not None:  # on the list, not linked yet
        eligible.worker, eligible.matched_at = worker, timezone.now()
        eligible.save(update_fields=["worker", "matched_at"])
    else:
        eligible = assign_pseudonym_and_save(EligibleWorker(programme=programme, worker=worker, phone_hash=fingerprint,
                                                            matched_at=timezone.now(), via_task=True))
    audit(None, "programme_pseudonym_assigned", "EligibleWorker", eligible.pk, programme_id=programme.pk,
          via_task=eligible.via_task)
    return eligible


class ImportResult:
    def __init__(self):
        self.added_matched = 0
        self.added_unregistered = 0
        self.already_listed = 0
        self.invalid_rows = []  # row numbers only: a phone is never echoed back
        self.cleaned = 0  # accepted rows whose number needed tidy_phone (spaces, dashes, Arabic digits)

    @property
    def summary(self):
        return {"matched": self.added_matched, "not_registered_yet": self.added_unregistered,
                "already_listed": self.already_listed, "invalid_rows": self.invalid_rows, "cleaned": self.cleaned}


@transaction.atomic
def import_workers(programme, csv_text, actor=None, ip=None):
    """CSV with the columns phone and ref. Each number is matched to a registered worker or kept only as
    its HMAC fingerprint. Phones are never stored, logged or returned. A number written with spaces, dashes or
    Arabic digits is read through tidy_phone and counted (cleaned); one still not a Palestinian mobile after
    that is refused by its row number."""
    result = ImportResult()
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("﻿")))
    fields = {(f or "").strip().lower() for f in (reader.fieldnames or [])}
    if "phone" not in fields:
        raise ValueError("The CSV needs a «phone» column (and optionally «ref»).")
    for number, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        written = row.get("phone", "")
        plain = tidy_phone(written)
        try:
            fingerprint = phone_hash(plain)
            phone = normalize_phone(plain)
        except ValueError:
            result.invalid_rows.append(number)
            continue
        if plain != written:
            result.cleaned += 1
        worker = User.objects.filter(phone=phone, role=Role.WORKER, deleted_at__isnull=True).first()
        existing = EligibleWorker.objects.filter(Q(phone_hash=fingerprint) | Q(worker=worker) if worker else
                                                 Q(phone_hash=fingerprint), programme=programme).first()
        if existing is not None and existing.via_task:
            # Had a pseudonym from an OPEN programme's task: now on the list, same pseudonym.
            existing.via_task, existing.reference = False, row.get("ref", "")[:100]
            existing.save(update_fields=["via_task", "reference"])
            result.added_matched += 1
            continue
        if existing is not None:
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


def unmatched_listings(user, phone):
    """The eligible-list rows waiting for this number (not linked to anyone yet), in programmes the worker is not
    already on, oldest programme first."""
    if user.role != Role.WORKER or not settings.ELIGIBILITY_HASH_KEY:
        return []
    try:
        fingerprint = phone_hash(phone)
    except (ValueError, ImproperlyConfigured):
        return []
    rows = (EligibleWorker.objects.filter(phone_hash=fingerprint, worker__isnull=True)
            .exclude(programme__eligible_workers__worker=user)
            .select_related("programme__institution").order_by("programme__start_date", "pk"))
    seen, out = set(), []
    for eligible in rows:
        if eligible.programme_id not in seen:  # one row per programme
            seen.add(eligible.programme_id)
            out.append(eligible)
    return out


def _link(eligible, user):
    eligible.worker = user
    eligible.matched_at = timezone.now()
    eligible.save(update_fields=["worker", "matched_at"])


def match_new_worker(user):
    """A worker who registers with a number on a programme list is linked to it (programmes.signals): the worker
    typed the number themself."""
    matched = 0
    for eligible in unmatched_listings(user, user.phone):
        _link(eligible, user)
        audit(None, "eligible_worker_matched", "EligibleWorker", eligible.pk, programme_id=eligible.programme_id)
        matched += 1
    return matched


def link_listings_by_admin(admin, user, eligible_ids, ip=None):
    """After an admin changed the worker's number: link the rows the admin ticked, and only those still waiting for
    the worker's (new) number. Never automatic: an admin typed the number, so each link is the admin's own choice,
    audited as its own event. Returns the rows linked."""
    wanted = {int(i) for i in eligible_ids if str(i).isdigit()}
    linked = []
    for eligible in unmatched_listings(user, user.phone):
        if eligible.pk in wanted:
            _link(eligible, user)
            audit(admin, "eligible_worker_linked_by_admin", "EligibleWorker", eligible.pk, ip=ip,
                  programme_id=eligible.programme_id, worker_id=str(user.pk))
            linked.append(eligible)
    return linked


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


# ── changing institutions, members and eligible workers (the admin web panel) ────

INSTITUTION_FIELDS = ("name", "kind", "notes")
MEMBER_FIELDS = ("role", "display_name", "language")


def _changes(obj, values):
    return {k: [str(getattr(obj, k)), str(v)] for k, v in values.items() if getattr(obj, k) != v}


def update_institution(institution, values, actor=None, ip=None):
    """name, kind, notes. The kind does not change once the institution has a programme (a fund programme's path
    follows it). Returns the changes; raises ValueError("kind_locked")."""
    if "kind" in values and values["kind"] != institution.kind and institution.programmes.exists():
        raise ValueError("kind_locked")
    changes = _changes(institution, values)
    for k, v in values.items():
        setattr(institution, k, v)
    institution.save()
    if changes:
        audit(actor, "institution_updated", "Institution", institution.pk, ip=ip, changes=changes)
    return changes


def institution_delete_blocker(institution):
    """Why the institution cannot be deleted (the database protects these), or None."""
    if institution.programmes.exists():
        return "programmes"
    if institution.members.exists():
        return "members"
    if institution.campaigns.exists():
        return "campaigns"
    return None


def delete_institution(institution, actor=None, ip=None):
    blocker = institution_delete_blocker(institution)
    if blocker:
        raise ValueError(blocker)
    pk, name = institution.pk, institution.name
    institution.delete()
    audit(actor, "institution_deleted", "Institution", pk, ip=ip, name=name)


def update_member(member, values, actor=None, ip=None):
    """role, display_name, language. Returns the changes."""
    changes = _changes(member, values)
    for k, v in values.items():
        setattr(member, k, v)
    member.save(update_fields=list(values) or None)
    if changes:
        audit(actor, "institution_member_updated", "InstitutionMember", member.pk, ip=ip,
              institution_id=member.institution_id, changes=changes)
    return changes


def remove_member(member, actor=None, ip=None):
    """The member's account stops working at once (signed out on the next request; no new link opens it). The
    record stays, so the audit trail still names who did what."""
    member.user.is_active = False
    member.user.save(update_fields=["is_active"])
    audit(actor, "institution_member_removed", "InstitutionMember", member.pk, ip=ip,
          institution_id=member.institution_id)


class _Rollback(Exception):
    pass


def preview_import(programme, csv_text):
    """What import_workers would do with this CSV, computed by running it and rolling everything back: the same
    hashing, matching and counting, nothing kept. Raises ValueError as import_workers does."""
    holder = {}
    try:
        with transaction.atomic():
            holder["result"] = import_workers(programme, csv_text)
            raise _Rollback
    except _Rollback:
        pass
    return holder["result"]


def add_eligible_worker(programme, phone, reference="", actor=None, ip=None):
    """One worker by phone: import_workers with one row, so the number is tidied, hashed and matched exactly as an
    import does. Returns the ImportResult (its invalid_rows non-empty when the number is not a Palestinian mobile)."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["phone", "ref"])
    writer.writerow([phone, reference])
    return import_workers(programme, out.getvalue(), actor=actor, ip=ip)


def remove_eligible_worker(eligible, actor=None, ip=None):
    """Only one not matched to a registered worker yet (and not given a pseudonym by a task). Raises
    ValueError("matched")."""
    if eligible.worker_id is not None or eligible.via_task:
        raise ValueError("matched")
    pk, programme_id, reference = eligible.pk, eligible.programme_id, eligible.reference
    eligible.delete()
    audit(actor, "eligible_worker_removed", "EligibleWorker", pk, ip=ip, programme_id=programme_id,
          reference=reference)
