"""Signing in to the admin web panel (/ops/).

- The admin role only, with the phone and password of the app. An admin who confirmed an authenticator (adminweb.totp)
  is then asked for its 6-digit code, or one of their recovery codes; otherwise the sign-in ends at the password. No
  SMS: the panel never sends one.
- The session is the server's: two keys of its own in Django's session, never django.contrib.auth's login, so the
  panel's cookie means nothing to /api/ (JWT), /org/ or /observer/. The session key changes after the password and
  again after the TOTP step. The panel's session ends after SESSION_SECONDS, and at once if the account stops being
  an active admin or its password changes.
- Failed passwords and failed TOTP or recovery codes are counted together, from the audit log: WINDOW_MAX within
  WINDOW, by phone or by address, refuse every attempt until the window moves on; LOCK_MAX within LOCK_WINDOW lock the
  phone's web sign-in for that long. The apps are not affected.
"""
import datetime
import time

from django.contrib.auth.hashers import make_password
from django.utils import timezone

from accounts.models import Role, User
from accounts.utils import normalize_phone, password_forms
from audit.models import AuditEvent
from yawmiyati.request_ip import client_ip

SESSION_SECONDS = 4 * 3600
PENDING_SECONDS = 10 * 60  # between the password and the TOTP code
WINDOW, WINDOW_MAX = datetime.timedelta(minutes=15), 5
LOCK_WINDOW, LOCK_MAX = datetime.timedelta(hours=24), 10
SIGNED_IN, PENDING = "adminweb", "adminweb_pending"
FAILED = "admin_web_login_failed"  # a wrong password
TOTP_FAILED = "admin_web_totp_failed"  # a wrong TOTP or recovery code
FAILURES = (FAILED, TOTP_FAILED)
MODEL = "AdminWeb"


def audit(request, action, actor=None, object_id="", **details):
    AuditEvent.objects.create(actor=actor, action=action, model_name=MODEL, object_id=str(object_id)[:100],
                              details=details, ip_address=client_ip(request))


def phone_key(raw):
    """The phone as stored (E.164), or what was typed when it is not a number: failures count against it either way."""
    try:
        return normalize_phone(str(raw or ""))
    except ValueError:
        return str(raw or "").strip()[:20]


def blocked(phone, ip):
    """"locked" (too many failures for this phone in LOCK_WINDOW), "busy" (too many in WINDOW for the phone or the
    address), or None."""
    now = timezone.now()
    failures = AuditEvent.objects.filter(action__in=FAILURES)
    if phone and failures.filter(details__phone=phone, timestamp__gte=now - LOCK_WINDOW).count() >= LOCK_MAX:
        return "locked"
    recent = failures.filter(timestamp__gte=now - WINDOW)
    if phone and recent.filter(details__phone=phone).count() >= WINDOW_MAX:
        return "busy"
    if ip and recent.filter(ip_address=ip).count() >= WINDOW_MAX:
        return "busy"
    return None


def check_password(phone, password):
    """The active admin with this phone and password, or None (also for any other role)."""
    user = User.objects.filter(phone=phone).first() if phone and password else None
    if user is None:
        for form in password_forms(password or "x"):  # as many hashes as a wrong password, so the timing says nothing
            make_password(form)
        return None
    if user.is_active and user.role == Role.ADMIN and user.check_password(password):
        return user
    return None


def _valid(request, key, seconds):
    data = request.session.get(key)
    if not isinstance(data, dict) or time.time() - data.get("at", 0) > seconds:
        request.session.pop(key, None)
        return None
    user = User.objects.filter(pk=data.get("user"), role=Role.ADMIN, is_active=True).first()
    if user is None or user.get_session_auth_hash() != data.get("auth"):
        request.session.pop(key, None)
        return None
    return user


def start_pending(request, user):
    """The password was right; the TOTP code comes next. Nothing is open yet."""
    request.session.pop(SIGNED_IN, None)
    request.session.cycle_key()
    request.session[PENDING] = {"user": str(user.pk), "at": time.time(), "auth": user.get_session_auth_hash()}


def pending_user(request):
    return _valid(request, PENDING, PENDING_SECONDS)


def sign_in(request, user):
    request.session.pop(PENDING, None)
    request.session.cycle_key()
    request.session[SIGNED_IN] = {"user": str(user.pk), "at": time.time(), "auth": user.get_session_auth_hash()}
    request.session.set_expiry(SESSION_SECONDS)


def current_admin(request):
    return _valid(request, SIGNED_IN, SESSION_SECONDS)


def sign_out(request):
    for key in (SIGNED_IN, PENDING):
        request.session.pop(key, None)
    request.session.cycle_key()
