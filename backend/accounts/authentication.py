from django.urls import Resolver404, resolve
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

from accounts import sessions
from accounts.consent import ConsentRequired, consent_required
from accounts.models import Role
from accounts.passwords import PasswordChangeRequired

# What a user with a temporary password may still call: read who they are, choose the new
# password, and keep push registered. (Sign-in, sign-out, token refresh and config need no token.)
ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED = {"auth-me", "auth-change-password", "notification-devices"}
# What a worker or business who has not accepted the current consent may still call: read who they
# are, accept it, keep push registered, or delete the account instead.
ALLOWED_WHILE_CONSENT_REQUIRED = {"auth-me", "auth-consent", "notification-devices", "auth-delete-account"}


class AppJWTAuthentication(JWTAuthentication):
    """JWT for the mobile apps. An observer token is refused (403) on every API endpoint:
    observers only use the read-only web dashboard. A user with a temporary password gets 403
    password_change_required everywhere except ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED, then a worker
    or business with an outdated consent gets 403 consent_required except ALLOWED_WHILE_CONSENT_REQUIRED."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is None:
            return result
        user = result[0]
        if user.must_change_password:
            if self._url_name(request) not in ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED:
                raise PasswordChangeRequired()
        elif consent_required(user):
            if self._url_name(request) not in ALLOWED_WHILE_CONSENT_REQUIRED:
                raise ConsentRequired()
        return result

    @staticmethod
    def _url_name(request):
        try:
            return resolve(request.path_info).url_name
        except Resolver404:
            return None

    def get_user(self, validated_token):
        user = super().get_user(validated_token)  # the one query: the user record
        if not sessions.current(validated_token, user):  # sessions ended since it was issued (end_sessions)
            raise InvalidToken("انتهت الجلسة. سجّل الدخول من جديد.")
        if user.role == Role.OBSERVER:
            raise PermissionDenied("هذا الحساب للقراءة فقط عبر لوحة المتابعة.")
        if user.role == Role.INSTITUTION:
            raise PermissionDenied("هذا الحساب يعمل على صفحات حساب المؤسسة فقط.")
        return user
