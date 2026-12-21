"""The admin web panel's optional second step: TOTP from any authenticator app, and single-use recovery codes.

- Standard TOTP (RFC 6238, pyotp's defaults): a 30-second step, 6 digits, SHA-1. The step before and the step after
  are accepted for clock drift. The time-step of every accepted code is kept (AdminTotp.last_counter), and a code at
  or before it is refused, so a code cannot be replayed, not even within its own 30 seconds. The check runs under a
  row lock, so two requests cannot both use one code.
- Enrolment: a secret is made, shown once as a QR code and as text, and the row becomes confirmed only after one
  correct code.
- Recovery codes: 8 at a time, 10 characters each, shown once and kept only as a keyed hash (salted_hmac with the
  server's SECRET_KEY: they are random, so no slow hash is needed). Each works once. New ones replace all the old ones.
- Nothing here logs the secret, a code or a recovery code.
"""
import base64
import hmac
import secrets
import unicodedata

import pyotp
import qrcode
import qrcode.image.svg
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from adminweb.models import AdminRecoveryCode, AdminTotp

ISSUER = "Wathb Ops"
DRIFT_STEPS = 1
RECOVERY_COUNT = 8
RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i
RECOVERY_LENGTH = 10
RECOVERY_SALT = "adminweb.recovery-code"


def _ascii(raw):
    """Arabic-Indic digits and spaces as people type them → ASCII, without spaces or dashes."""
    text = "".join(str(unicodedata.decimal(ch, ch)) for ch in str(raw or ""))
    return "".join(ch for ch in text if not ch.isspace() and ch != "-")


def clean_code(raw):
    """Six ASCII digits, or ""."""
    digits = _ascii(raw)
    return digits if len(digits) == 6 and digits.isascii() and digits.isdigit() else ""


def confirmed_totp(user):
    return AdminTotp.objects.filter(user=user, confirmed=True).first()


# ── enrolment ───────────────────────────────────────────────────────────────────

def start_enrolment(user, restart=False):
    """The unconfirmed row being enrolled (made now if none; a new secret when restart). None if already confirmed."""
    row = AdminTotp.objects.filter(user=user).first()
    if row is not None and row.confirmed:
        return None
    if row is None:
        return AdminTotp.objects.create(user=user, secret=pyotp.random_base32())
    if restart:
        row.secret, row.last_counter = pyotp.random_base32(), None
        row.save(update_fields=["secret", "last_counter"])
    return row


def provisioning_uri(row):
    return pyotp.TOTP(row.secret).provisioning_uri(name=row.user.phone, issuer_name=ISSUER)


def qr_data_uri(row):
    """The provisioning URI as an SVG QR code, inline (no file, no outside service)."""
    image = qrcode.make(provisioning_uri(row), image_factory=qrcode.image.svg.SvgPathImage, box_size=8, border=2)
    return "data:image/svg+xml;base64," + base64.b64encode(image.to_string()).decode()


def grouped_secret(row):
    """The secret in groups of four, easier to type into an app."""
    return " ".join(row.secret[i:i + 4] for i in range(0, len(row.secret), 4))


def confirm_enrolment(row, raw_code, now=None):
    """True, and the row confirmed, when the code verifies; False otherwise (the row stays unconfirmed)."""
    if not verify(row, raw_code, now):
        return False
    AdminTotp.objects.filter(pk=row.pk).update(confirmed=True, confirmed_at=now or timezone.now())
    return True


# ── verification ────────────────────────────────────────────────────────────────

def verify(row, raw_code, now=None):
    """A code for this step, the one before or the one after, never at or before the last accepted step."""
    code = clean_code(raw_code)
    if not code:
        return False
    moment = now or timezone.now()
    with transaction.atomic():
        locked = AdminTotp.objects.select_for_update().get(pk=row.pk)
        otp = pyotp.TOTP(locked.secret)
        current = otp.timecode(moment)
        for counter in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
            if locked.last_counter is not None and counter <= locked.last_counter:
                continue
            if hmac.compare_digest(otp.generate_otp(counter), code):
                locked.last_counter = counter
                locked.save(update_fields=["last_counter"])
                return True
    return False


# ── recovery codes ──────────────────────────────────────────────────────────────

def _hash(code):
    return salted_hmac(RECOVERY_SALT, _ascii(code).lower(), algorithm="sha256").hexdigest()


def new_recovery_codes(user):
    """RECOVERY_COUNT new codes, replacing every earlier one. Returns them as text, to be shown once."""
    codes = ["".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_LENGTH)) for _ in range(RECOVERY_COUNT)]
    with transaction.atomic():
        AdminRecoveryCode.objects.filter(user=user).delete()
        AdminRecoveryCode.objects.bulk_create([AdminRecoveryCode(user=user, code_hash=_hash(c)) for c in codes])
    return [f"{c[:5]}-{c[5:]}" for c in codes]


def use_recovery_code(user, raw):
    """The number of codes left after using this one, or None when it is not an unused code of this user."""
    if len(_ascii(raw)) != RECOVERY_LENGTH:
        return None
    wanted = _hash(raw)
    with transaction.atomic():
        rows = list(AdminRecoveryCode.objects.select_for_update().filter(user=user, used_at__isnull=True))
        match = next((r for r in rows if hmac.compare_digest(r.code_hash, wanted)), None)
        if match is None:
            return None
        match.used_at = timezone.now()
        match.save(update_fields=["used_at"])
    return len(rows) - 1


def remaining_recovery_codes(user):
    return AdminRecoveryCode.objects.filter(user=user, used_at__isnull=True).count()


def disable(user):
    with transaction.atomic():
        AdminRecoveryCode.objects.filter(user=user).delete()
        AdminTotp.objects.filter(user=user).delete()
