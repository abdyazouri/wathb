from django.urls import Resolver404, resolve
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication

from accounts.models import Role
from accounts.passwords import PasswordChangeRequired

# What a user with a temporary password may still call: read who they are, choose the new
# password, and keep push registered. (Sign-in, sign-out, token refresh and config need no token.)
ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED = {"auth-me", "auth-change-password", "notification-devices"}


class AppJWTAuthentication(JWTAuthentication):
    """JWT for the mobile apps. An observer token is refused (403) on every API endpoint:
    observers only use the read-only web dashboard. A user with a temporary password gets 403
    password_change_required everywhere except ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED."""

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None and result[0].must_change_password:
            try:
                url_name = resolve(request.path_info).url_name
            except Resolver404:
                url_name = None
            if url_name not in ALLOWED_WHILE_PASSWORD_CHANGE_REQUIRED:
                raise PasswordChangeRequired()
        return result

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        if user.role == Role.OBSERVER:
            raise PermissionDenied("هذا الحساب للقراءة فقط عبر لوحة المتابعة.")
        return user
