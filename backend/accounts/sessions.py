"""Which app tokens still open the account.

Every app token carries the user's session_version (claim SESSION_CLAIM). accounts.passwords.end_sessions raises the
version, so every token issued before stops at its next request, an access token included (otherwise it would keep
working until it expires). The check is one integer comparison on the user record the authentication already loads:
no extra query. A token with no claim (issued before this existed) counts as version 0.
"""
from rest_framework_simplejwt.tokens import RefreshToken

SESSION_CLAIM = "sv"


def stamp(token, user):
    token[SESSION_CLAIM] = user.session_version
    return token


def app_refresh(user):
    """A refresh token for the apps (its access tokens copy the claim, as do rotated refresh tokens)."""
    return stamp(RefreshToken.for_user(user), user)


def current(validated_token, user):
    return validated_token.get(SESSION_CLAIM, 0) == user.session_version
