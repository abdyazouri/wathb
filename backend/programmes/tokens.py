"""Tokens of institution members: the one-time set-password link and the API's refresh token.

- Set-password link: the observers' token (48 hours, dead once the password is set) plus the member's
  link_issued_at, so issuing a new link invalidates every earlier unused one.
- Refresh token: 24 hours for INSTITUTION users, renewed on each rotation (with blacklisting, as today);
  other roles keep SIMPLE_JWT's lifetime. Applies on every refresh route (SIMPLE_JWT TOKEN_REFRESH_SERIALIZER).
"""
import datetime

from django.utils import timezone
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from observers.tokens import ObserverPasswordTokenGenerator, set_password_link

INSTITUTION_REFRESH_LIFETIME = datetime.timedelta(hours=24)


class InstitutionPasswordTokenGenerator(ObserverPasswordTokenGenerator):
    key_salt = "programmes.tokens.InstitutionPasswordTokenGenerator"

    def _make_hash_value(self, user, timestamp):
        member = getattr(user, "institution_member", None)
        issued = member.link_issued_at.isoformat() if member is not None and member.link_issued_at else ""
        return super()._make_hash_value(user, timestamp) + issued


institution_password_token = InstitutionPasswordTokenGenerator()


def new_link(member):
    """A fresh one-time link for the member; every earlier unused link stops working. Never log it."""
    member.link_issued_at = timezone.now()
    member.save(update_fields=["link_issued_at"])
    member.user.institution_member = member
    return set_password_link(member.user, "programmes:set-password", institution_password_token)


def institution_refresh(user):
    refresh = RefreshToken.for_user(user)
    refresh.set_exp(lifetime=INSTITUTION_REFRESH_LIFETIME)
    _record_expiry(refresh)
    return refresh


def _record_expiry(refresh):
    try:
        from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
    except ImportError:
        return
    OutstandingToken.objects.filter(jti=refresh[api_settings.JTI_CLAIM]).update(
        expires_at=datetime.datetime.fromtimestamp(refresh["exp"], tz=datetime.timezone.utc))


class RoleAwareTokenRefreshSerializer(TokenRefreshSerializer):
    """As SIMPLE_JWT's, but a rotated refresh token of an INSTITUTION user lives 24 hours."""

    def validate(self, attrs):
        data = super().validate(attrs)
        if "refresh" in data:
            from accounts.models import Role, User
            refresh = RefreshToken(data["refresh"])
            user_id = refresh.get(api_settings.USER_ID_CLAIM)
            if User.objects.filter(pk=user_id, role=Role.INSTITUTION).exists():
                refresh.set_exp(lifetime=INSTITUTION_REFRESH_LIFETIME)
                data["refresh"] = str(refresh)
        return data
