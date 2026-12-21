"""Asking before an action that cannot simply be undone (adminweb.people, adminweb.fund).

The question is rendered with a one-time token kept in the session for exactly what was asked (the action and every
value in it); the confirmation must bring it back. A refresh, a second press or other values find no token, and
nothing happens. After an action the page redirects with a one-time message (FLASH)."""
import secrets

from django.shortcuts import redirect

from adminweb.views import FLASH

CONFIRMS = "adminweb_confirm"
KEEP = 20


def ask(request, what):
    """A token for one confirmation of `what` (e.g. "worker:12:suspend"); the last KEEP are kept."""
    held = dict(list(request.session.get(CONFIRMS, {}).items())[-(KEEP - 1):])
    token = secrets.token_urlsafe(16)
    held[token] = what
    request.session[CONFIRMS] = held
    return token


def confirmed(request, what):
    """True once for a token issued for exactly `what`."""
    held = dict(request.session.get(CONFIRMS, {}))
    token = request.POST.get("token", "")
    if held.get(token) != what:
        return False
    del held[token]
    request.session[CONFIRMS] = held
    return True


def done(request, url, text, kind="ok"):
    request.session[FLASH] = {"kind": kind, "text": text}
    return redirect(url)
