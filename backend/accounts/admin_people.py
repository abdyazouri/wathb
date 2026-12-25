"""Creating and changing workers and businesses as an admin (the admin web panel, «الناس»).

- Creating an account gives it a temporary password through accounts.passwords.reset_password_by_admin, the same
  code as the reset button: shown to the admin once, never stored in clear, must_change_password set. The person
  accepts the terms in the app at the first sign-in (consent_version is left empty, so the app asks).
- Editing changes the profile's details only. Verification, suspension and their reasons keep their own actions; a
  worker's wage wallet keeps its own audited path (the worker in the app, or the admin per assignment);
  national_id_hash is never read or written here.
- Every create and edit writes one audit event with each changed field's old and new value. Phones and wallets
  (phone, contact_phone, jawwal_pay_wallet, support_wallet) appear by their last four digits only.
- A phone is the account's identity. Changing it: the number must be free (the clash is named); the SMS
  confirmation is cleared (the next code goes to the new number); a business's contact phone follows when it was the
  same number; a worker's assignments keep the wallet frozen on them: an older assignment with no wallet recorded
  (which read the registered phone) is pinned to the old number first, so nothing already accepted moves; and
  every app session ends (passwords.end_sessions), since the old SIM may now be someone else's. A programme
  eligible list waiting for the new number is offered, never linked automatically: the admin ticks each one
  (programmes.services.link_listings_by_admin, its own audit event). phone_change_effects says all of this before
  saving.
- The business support wallet is one rule for the admin API and the panel (clean_support_wallet): a Palestinian
  mobile number stored as E.164, with its provider.
- The test flag (accounts.test_data) changes only while the account has no real records: an assignment, a payment
  or a statement line. Flipping it otherwise would add records to, or take them from, the pilot summary and the
  observer dashboard.
- Nothing here deletes an account (accounts.deletion keeps its own path).
"""
from django.db import transaction

from accounts import wage_wallet
from accounts.models import BusinessProfile, Role, User, WalletProvider, WorkerProfile
from accounts.passwords import end_sessions, reset_password_by_admin
from accounts.utils import normalize_phone, tidy_phone
from notifications import welcome

WORKER_FIELDS = ("full_name", "location_city", "location_region", "skills", "experience_summary", "is_available")
BUSINESS_FIELDS = ("legal_name", "trade_name", "registration_number", "location_address", "location_city",
                   "contact_name", "contact_phone", "category", "capacity")
BUSINESS_EDIT_FIELDS = BUSINESS_FIELDS + ("public_name_consent", "jawwal_pay_wallet", "support_wallet",
                                          "support_wallet_provider")
NUMBERS = ("phone", "contact_phone", "jawwal_pay_wallet", "support_wallet")  # audited by their last four digits


# Where the Wathb Fund pays a business its support share: a Palestinian mobile number at one of these. The admin
# API (programme-profile) and the admin web panel both go through clean_support_wallet, so one cannot store what
# the other refuses. A bank account would be its own field with its own type, never this one: the transfer code
# reads it as a phone number.
SUPPORT_PROVIDERS = (*WalletProvider.values, "OTHER")  # «أخرى», as both apps offer


class SupportWalletError(ValueError):
    def __init__(self, field, code):
        super().__init__(code)
        self.field, self.code = field, code


SUPPORT_WALLET_MESSAGES = {
    "wallet": "رقم محفظة حصة الدعم ليس رقم جوال فلسطينيًا صحيحًا (059 أو 056).",
    "provider": "اختر جهة محفظة حصة الدعم: JAWWAL_PAY أو PALPAY أو BANK_OF_PALESTINE أو OTHER.",
    "provider_required": "اختر جهة محفظة حصة الدعم.",
}


def clean_support_wallet(wallet, provider):
    """The pair as it will be stored: (E.164 number, provider), or ("", "") for none. Raises SupportWalletError."""
    text = tidy_phone(wallet)
    if not text:
        return "", ""
    try:
        number = normalize_phone(text)
    except ValueError:
        raise SupportWalletError("support_wallet", "wallet")
    provider = str(provider or "").strip()
    if not provider:
        raise SupportWalletError("support_wallet_provider", "provider_required")
    if provider not in SUPPORT_PROVIDERS:
        raise SupportWalletError("support_wallet_provider", "provider")
    return number, provider


class PhoneTaken(ValueError):
    def __init__(self, other):
        super().__init__("phone_taken")
        self.other = other  # the User who has the number


def last4(value):
    return f"…{value[-4:]}" if value else ""


def _shown(field, value):
    if field in NUMBERS:
        return last4(value or "")
    return "" if value is None else str(value)


def _changes(obj, values):
    return {f: [_shown(f, getattr(obj, f)), _shown(f, v)] for f, v in values.items() if getattr(obj, f) != v}


def _audit(actor, action, model_name, pk, ip, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=actor, action=action, model_name=model_name, object_id=str(pk),
                              details=details, ip_address=ip)


def phone_owner(phone, exclude=None):
    qs = User.objects.filter(phone=phone)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.select_related("worker_profile", "business_profile").first()


def _new_user(phone, role):
    phone = normalize_phone(phone)
    other = phone_owner(phone)
    if other is not None:
        raise PhoneTaken(other)
    user = User(phone=phone, role=role)
    user.set_unusable_password()  # replaced at once by the temporary password
    user.save()
    return user


@transaction.atomic
def create_worker(admin, phone, values, ip=None):
    """Returns (profile, temporary password). Raises ValueError (an invalid phone, with the Arabic reason) or
    PhoneTaken."""
    user = _new_user(phone, Role.WORKER)
    profile = WorkerProfile.objects.create(user=user, **{f: values[f] for f in WORKER_FIELDS if f in values})
    _audit(admin, "worker_created_by_admin", "WorkerProfile", profile.pk, ip, user_id=str(user.pk),
           changes={"phone": ["", last4(user.phone)], **{f: ["", _shown(f, getattr(profile, f))]
                                                          for f in WORKER_FIELDS if f in values}})
    welcome.send(user)
    return profile, reset_password_by_admin(admin, user, ip_address=ip)


@transaction.atomic
def create_business(admin, phone, values, ip=None):
    """Returns (profile, temporary password). Raises ValueError or PhoneTaken."""
    user = _new_user(phone, Role.BUSINESS)
    profile = BusinessProfile.objects.create(user=user, **{f: values[f] for f in BUSINESS_FIELDS if f in values})
    _audit(admin, "business_created_by_admin", "BusinessProfile", profile.pk, ip, user_id=str(user.pk),
           changes={"phone": ["", last4(user.phone)], **{f: ["", _shown(f, getattr(profile, f))]
                                                          for f in BUSINESS_FIELDS if f in values}})
    return profile, reset_password_by_admin(admin, user, ip_address=ip)


def _update(admin, profile, values, allowed, action, ip):
    values = {f: v for f, v in values.items() if f in allowed}
    changes = _changes(profile, values)
    if changes:
        for f, v in values.items():
            setattr(profile, f, v)
        profile.save(update_fields=[f for f in values if f in changes])
        _audit(admin, action, type(profile).__name__, profile.pk, ip, changes=changes)
    return changes


def update_worker(admin, profile, values, ip=None):
    """The worker's details (WORKER_FIELDS). Returns the changes ({field: [old, new]})."""
    return _update(admin, profile, values, WORKER_FIELDS, "worker_updated_by_admin", ip)


def update_business(admin, profile, values, ip=None):
    """The business's details (BUSINESS_EDIT_FIELDS); wallets audited by their last four digits."""
    return _update(admin, profile, values, BUSINESS_EDIT_FIELDS, "business_updated_by_admin", ip)


# ── the phone ────────────────────────────────────────────────────────────────────

def _accepted(user):
    """The worker's assignments past acceptance (an offer still open freezes its wallet when accepted; a declined one
    never pays)."""
    from assignments.models import Assignment
    return Assignment.objects.filter(worker=user).exclude(status__in=("OFFERED", "DECLINED"))


def _unpinned(user):
    """Those with no wallet recorded: they read the registered phone (wage_wallet.frozen)."""
    return _accepted(user).filter(payee_wallet="")


def _same_number(raw, phone):
    try:
        return normalize_phone(raw or "") == phone
    except ValueError:
        return False


def phone_change_effects(user, new_phone):
    """What changing the number does, said before saving. Raises ValueError or PhoneTaken."""
    new_phone = normalize_phone(new_phone)
    if new_phone == user.phone:
        raise ValueError("same")
    other = phone_owner(new_phone, exclude=user)
    if other is not None:
        raise PhoneTaken(other)
    effects = {"new_phone": new_phone, "old_phone": user.phone, "verified": bool(user.phone_verified_at)}
    if user.role == Role.WORKER:
        profile = user.worker_profile
        effects["wallet_empty"] = not profile.wage_wallet
        effects["wallet"] = (wage_wallet.provider_name(profile.wage_wallet_provider), profile.wage_wallet)
        effects["assignments"] = _accepted(user).count()
        effects["pinned"] = _unpinned(user).count()
        # Lists waiting for the new number: offered, never linked unless the admin ticks them (link_listings).
        from programmes.services import unmatched_listings
        effects["listings"] = [{"id": e.pk, "programme": e.programme.name, "institution": e.programme.institution.name}
                               for e in unmatched_listings(user, new_phone)]
    else:
        effects["contact_follows"] = _same_number(user.business_profile.contact_phone, user.phone)
    return effects


@transaction.atomic
def change_phone(admin, user, new_phone, ip=None, link_listings=()):
    """Raises ValueError or PhoneTaken. Every app session ends. For a worker, the eligible-list rows in
    link_listings (ids the admin ticked, among those phone_change_effects offered) are linked, each its own audit
    event. Returns the effects (as phone_change_effects) with "linked": the programme names linked."""
    user = User.objects.select_for_update().get(pk=user.pk)
    effects = phone_change_effects(user, new_phone)
    old, new = effects["old_phone"], effects["new_phone"]
    details = {"role": user.role, "changes": {"phone": [last4(old), last4(new)]}}
    if user.role == Role.WORKER:
        # Pinned first: what each assignment pays to stays the number it was accepted with.
        pinned = _unpinned(user).update(payee_wallet=old, payee_wallet_provider=WalletProvider.JAWWAL_PAY)
        details.update(assignments_pinned=pinned, wage_wallet_empty=effects["wallet_empty"])
    elif effects["contact_follows"]:
        business = user.business_profile
        business.contact_phone = new
        business.save(update_fields=["contact_phone"])
        details["changes"]["contact_phone"] = [last4(old), last4(new)]
    user.phone, user.phone_verified_at = new, None
    user.save(update_fields=["phone", "phone_verified_at"])
    end_sessions(user)  # whoever holds the old SIM's sessions is signed out
    details["sessions_ended"] = True
    _audit(admin, "phone_changed_by_admin", "User", user.pk, ip, **details)
    effects["linked"] = []
    if user.role == Role.WORKER and link_listings:
        from programmes.services import link_listings_by_admin
        effects["linked"] = [e.programme.name for e in link_listings_by_admin(admin, user, link_listings, ip=ip)]
    return effects


# ── the test flag ────────────────────────────────────────────────────────────────

def test_flag_blockers(profile):
    """The real records that keep the flag as it is: "assignments", "payments", "statement_lines"."""
    from assignments.models import Assignment
    from wages.models import WageObligation
    found = []
    if isinstance(profile, WorkerProfile):
        if Assignment.objects.filter(worker=profile.user).exists():
            found.append("assignments")
        if WageObligation.objects.filter(assignment__worker=profile.user).exists():
            found.append("payments")
        return found
    from fund.models import DailyPayment
    from programmes.models import StatementLine
    from reserve.models import ReserveEntry
    if Assignment.objects.filter(job__business=profile).exists():
        found.append("assignments")
    if (WageObligation.objects.filter(assignment__job__business=profile).exists()
            or DailyPayment.objects.filter(business=profile).exists()
            or ReserveEntry.objects.filter(account__business=profile).exists()):
        found.append("payments")
    if StatementLine.objects.filter(business=profile).exists():
        found.append("statement_lines")
    return found


@transaction.atomic
def set_test_flag(admin, profile, is_test, ip=None):
    """Raises ValueError(blockers) when the account has real records."""
    profile = type(profile).objects.select_for_update().get(pk=profile.pk)
    if profile.is_test == is_test:
        return False
    blockers = test_flag_blockers(profile)
    if blockers:
        raise ValueError(blockers)
    profile.is_test = is_test
    profile.save(update_fields=["is_test"])
    _audit(admin, "test_flag_set_by_admin", type(profile).__name__, profile.pk, ip,
           changes={"is_test": [str(not is_test), str(is_test)]})
    return True


# ── deleting an empty account ────────────────────────────────────────────────────

def delete_blockers(profile):
    """Why this account cannot be deleted, as codes (empty: it can): verified; or any assignment, wage, statement
    line, eligible-list link, donation (a donor with the account's email), job listing or job application. The
    database protects the last two as well."""
    from assignments.models import Assignment
    from fund.models import Donation
    from jobs.models import JobApplication, JobListing
    from programmes.models import EligibleWorker, StatementLine
    from wages.models import WageObligation
    user = profile.user
    worker = isinstance(profile, WorkerProfile)
    party = {"worker": user} if worker else {"job__business": profile}
    found = []
    if user.is_verified:
        found.append("verified")
    if Assignment.objects.filter(**party).exists():
        found.append("assignments")
    if WageObligation.objects.filter(**{f"assignment__{k}": v for k, v in party.items()}).exists():
        found.append("wages")
    if not worker and StatementLine.objects.filter(business=profile).exists():
        found.append("statement_lines")
    if worker and EligibleWorker.objects.filter(worker=user).exists():
        found.append("eligible_links")
    if user.email and Donation.objects.filter(donor__email__iexact=user.email).exists():
        found.append("donations")
    if not worker and JobListing.objects.filter(business=profile).exists():
        found.append("job_listings")
    if worker and JobApplication.objects.filter(worker=user).exists():
        found.append("applications")
    return found


class DeleteRefused(ValueError):
    def __init__(self, reasons, model=""):
        super().__init__(reasons)
        self.reasons, self.model = reasons, model


@transaction.atomic
def delete_account(admin, profile, ip=None):
    """Deletes the account (the user and its profile) when delete_blockers() finds nothing; otherwise raises
    DeleteRefused naming why. A link the checks above did not foresee is refused by the database (PROTECT) and
    named too. Audited with the name and the phone's last four digits."""
    from django.db.models import ProtectedError
    profile = type(profile).objects.select_for_update().select_related("user").get(pk=profile.pk)
    reasons = delete_blockers(profile)
    if reasons:
        raise DeleteRefused(reasons)
    user = profile.user
    worker = isinstance(profile, WorkerProfile)
    details = {"role": user.role, "user_id": str(user.pk), "name": profile.full_name if worker else profile.legal_name,
               "phone_last4": last4(user.phone)}
    try:
        with transaction.atomic():
            user.delete()
    except ProtectedError as exc:
        model = next(iter(exc.protected_objects))._meta.verbose_name_plural if exc.protected_objects else ""
        raise DeleteRefused(["other_records"], str(model))
    _audit(admin, "worker_deleted_by_admin" if worker else "business_deleted_by_admin", type(profile).__name__,
           profile.pk, ip, **details)
    return details
