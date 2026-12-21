"""«الأمان» in the admin web panel: the signed-in admin's own authenticator (adminweb.totp).

- Enrolment: a QR code and the secret as text; it is confirmed only after one correct 6-digit code. On confirming, 8
  recovery codes are shown, once, on that answer only (never stored in the session, never logged).
- New recovery codes: with the current password; every older code stops working. Shown once.
- Turning it off: with the current password and either a current code or a recovery code.
- A wrong password or code here counts toward the sign-in limits (adminweb.auth), as at sign-in, and the limits are
  checked first. Nothing here logs the secret, a code or a recovery code.
"""
from django.shortcuts import render
from django.urls import reverse

from adminweb import auth, totp
from adminweb.confirm import done
from adminweb.views import panel_page
from yawmiyati.request_ip import client_ip


def _blocked(request, admin, ctx):
    state = auth.blocked(admin.phone, client_ip(request))
    if state:
        ctx["error"] = ctx["t"]["login_locked" if state == "locked" else "login_busy"]
    return state


def _wrong_password(request, admin, ctx):
    auth.audit(request, auth.FAILED, actor=admin, object_id=admin.pk, phone=admin.phone, stage="security_password")
    ctx["error"] = ctx["t"]["password_wrong"]


def _context(admin, ctx):
    row = totp.confirmed_totp(admin)
    ctx.update(totp_on=row is not None,
               confirmed_at=ctx["fmt"].date(row.confirmed_at.date()) if row and row.confirmed_at else "",
               remaining=ctx["fmt"].n(totp.remaining_recovery_codes(admin)) if row else "")
    return ctx


@panel_page("security")
def security(request, admin, ctx):
    """The authenticator's state, and enrolling one."""
    t = ctx["t"]
    ctx.update(error=None, recovery_codes=None, enrolling=None)
    if totp.confirmed_totp(admin) is None:
        row = totp.start_enrolment(admin, restart=request.method == "POST" and request.POST.get("action") == "restart")
        if request.method == "POST" and request.POST.get("action") == "confirm" and not _blocked(request, admin, ctx):
            if totp.confirm_enrolment(row, request.POST.get("code")):
                auth.audit(request, "admin_web_totp_enrolled", actor=admin, object_id=admin.pk)
                ctx["recovery_codes"] = totp.new_recovery_codes(admin)  # this answer only
                return render(request, "adminweb/security.html", _context(admin, ctx))
            auth.audit(request, auth.TOTP_FAILED, actor=admin, object_id=admin.pk, phone=admin.phone, stage="enrolment")
            ctx["error"] = t["totp_wrong"]
        ctx["enrolling"] = {"qr": totp.qr_data_uri(row), "secret": totp.grouped_secret(row)}
    return render(request, "adminweb/security.html", _context(admin, ctx), status=400 if ctx["error"] else 200)


@panel_page("security_recovery", section="security")
def recovery_codes(request, admin, ctx):
    """New recovery codes, with the current password."""
    ctx.update(error=None, recovery_codes=None, enrolling=None, page_mode="recovery")
    if totp.confirmed_totp(admin) is None:
        return done(request, reverse("adminweb:security"), ctx["t"]["totp_not_on"], "warn")
    if request.method == "POST" and not _blocked(request, admin, ctx):
        if not admin.check_password(request.POST.get("password", "")):
            _wrong_password(request, admin, ctx)
        else:
            ctx["recovery_codes"] = totp.new_recovery_codes(admin)  # this answer only
            auth.audit(request, "admin_web_recovery_codes_regenerated", actor=admin, object_id=admin.pk)
    return render(request, "adminweb/security.html", _context(admin, ctx), status=400 if ctx["error"] else 200)


@panel_page("security_disable", section="security")
def disable(request, admin, ctx):
    """Turning the authenticator off: the current password and a current code or a recovery code."""
    t = ctx["t"]
    ctx.update(error=None, recovery_codes=None, enrolling=None, page_mode="disable")
    row = totp.confirmed_totp(admin)
    if row is None:
        return done(request, reverse("adminweb:security"), t["totp_not_on"], "warn")
    if request.method == "POST" and not _blocked(request, admin, ctx):
        if not admin.check_password(request.POST.get("password", "")):
            _wrong_password(request, admin, ctx)
        else:
            used = None
            if request.POST.get("recovery_code"):
                if totp.use_recovery_code(admin, request.POST["recovery_code"]) is not None:
                    used = "recovery_code"
                    auth.audit(request, "admin_web_recovery_code_used", actor=admin, object_id=admin.pk,
                               remaining=totp.remaining_recovery_codes(admin), purpose="disable")
            elif totp.verify(row, request.POST.get("code")):
                used = "totp"
            if used is None:
                auth.audit(request, auth.TOTP_FAILED, actor=admin, object_id=admin.pk, phone=admin.phone,
                           stage="disable")
                ctx["error"] = t["totp_or_recovery_wrong"]
            else:
                totp.disable(admin)
                auth.audit(request, "admin_web_totp_disabled", actor=admin, object_id=admin.pk, confirmed_with=used)
                return done(request, reverse("adminweb:security"), t["totp_disabled_done"])
    return render(request, "adminweb/security.html", _context(admin, ctx), status=400 if ctx["error"] else 200)
