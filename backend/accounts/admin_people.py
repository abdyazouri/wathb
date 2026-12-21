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
  same number; and a worker's assignments keep the wallet frozen on them: an older assignment with no wallet
  recorded (which read the registered phone) is pinned to the old number first, so nothing already accepted moves.
  phone_change_effects says all of this before saving.
- The test flag (accounts.test_data) changes only while the account has no real records: an assignment, a payment
  or a statement line. Flipping it otherwise would add records to, or take them from, the pilot summary and the
  observer dashboard.
- Nothing here deletes an account (accounts.deletion keeps its own path).
"""
from django.db import transaction

from accounts import wage_wallet
from accounts.models import BusinessProfile, Role, User, WalletProvider, WorkerProfile
from accounts.passwords import reset_password_by_admin
from accounts.utils import normalize_phone

WORKER_FIELDS = ("full_name", "location_city", "location_region", "skills", "experience_summary", "is_available")
BUSINESS_FIELDS = ("legal_name", "trade_name", "registration_number", "location_address", "location_city",
                   "contact_name", "contact_phone", "category", "capacity")
BUSINESS_EDIT_FIELDS = BUSINESS_FIELDS + ("public_name_consent", "jawwal_pay_wallet", "support_wallet",
                                          "support_wallet_provider")
NUMBERS = ("phone", "contact_phone", "jawwal_pay_wallet", "support_wallet")  # audited by their last four digits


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
    else:
        effects["contact_follows"] = _same_number(user.business_profile.contact_phone, user.phone)
    return effects


@transaction.atomic
def change_phone(admin, user, new_phone, ip=None):
    """Raises ValueError or PhoneTaken. Returns the effects (as phone_change_effects)."""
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
    _audit(admin, "phone_changed_by_admin", "User", user.pk, ip, **details)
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
