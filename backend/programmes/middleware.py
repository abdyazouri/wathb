import time

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from accounts.models import Role

PREFIX = "/org/"
HOME = "/"
SAMPLE_SESSION_KEY = "org_sample"  # programmes.views.SAMPLE_SESSION_KEY


class InstitutionAccessMiddleware:
    """Server-side limits for institution members, on every request (like ObserverAccessMiddleware):

    - An inactive member, or a session older than OBSERVER_SESSION_SECONDS, is signed out.
    - Outside /org/ (the API, the observer dashboard, Django admin) a member gets 403, except the home page "/": a
      signed-in member goes to /org/, and one whose session ended is signed out and sees the home page.
    - A sample session (/org/sample/, demo only) only reads: every POST is 403.
    - Every /org/ page carries X-Robots-Tag: noindex. Which page a role may open is checked in the views.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        on_org = request.path.startswith(PREFIX)
        on_home = request.path == HOME
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.role == Role.INSTITUTION:
            member = getattr(user, "institution_member", None)
            started = request.session.get("org_login_at", 0)
            if member is None or not member.is_usable or time.time() - started > settings.OBSERVER_SESSION_SECONDS:
                logout(request)
                if on_org:
                    return redirect("programmes:login")
                if on_home:
                    return self.get_response(request)
                return HttpResponseForbidden("Institution accounts work on the /org/ pages only.")
            if on_home:
                return redirect(PREFIX)
            if not on_org:
                return HttpResponseForbidden("Institution accounts work on the /org/ pages only.")
            if request.session.get(SAMPLE_SESSION_KEY) and request.method not in ("GET", "HEAD"):
                return HttpResponseForbidden("The sample is read-only.")
        response = self.get_response(request)
        if on_org:
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
