"""Admin password reset and the user's own password change.

An admin gives a WORKER or BUSINESS a temporary password (shown to the admin once, never stored
in clear); every session of the user ends and the account is flagged, so the API accepts nothing
but choosing a new password until the user does. Both steps are written to the audit log
without the password.
"""
import secrets

from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from accounts.models import Role

# No look-alike characters (0/O, 1/I/L): the admin reads it to the user over the phone.
TEMP_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
TEMP_LENGTH = 10
RESETTABLE_ROLES = (Role.WORKER, Role.BUSINESS)


class PasswordChangeRequired(PermissionDenied):
    default_detail = "يجب اختيار كلمة مرور جديدة قبل المتابعة."
    error_code = "password_change_required"


def temporary_password():
    return "".join(secrets.choice(TEMP_ALPHABET) for _ in range(TEMP_LENGTH))


def reset_password_by_admin(admin, user, ip_address=None):
    """Returns the temporary password, to be shown once."""
    from audit.models import AuditEvent
    from accounts.deletion import _blacklist_refresh_tokens

    if user.role not in RESETTABLE_ROLES:
        raise ValueError("only workers and businesses")
    password = temporary_password()
    with transaction.atomic():
        user.set_password(password)
        user.must_change_password = True
        user.save(update_fields=["password", "must_change_password"])
        _blacklist_refresh_tokens(user)
        user.device_tokens.all().delete()
        AuditEvent.objects.create(actor=admin, action="password_reset_by_admin", model_name="User",
                                  object_id=str(user.pk), details={"role": user.role}, ip_address=ip_address)
    return password


def change_password(user, new_password, ip_address=None):
    from audit.models import AuditEvent

    forced = user.must_change_password
    with transaction.atomic():
        user.set_password(new_password)
        user.must_change_password = False
        user.save(update_fields=["password", "must_change_password"])
        AuditEvent.objects.create(actor=user, action="password_changed", model_name="User",
                                  object_id=str(user.pk), details={"forced": forced}, ip_address=ip_address)
