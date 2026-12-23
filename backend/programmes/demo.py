"""The isolated demo service (settings.DEMO_MODE, yawmiyati.settings.demo only): the /org/ pages and the mobile
API (/api/v1/) for the «وَثْب تجريبي» iPhone build, on fictional data."""
from django.conf import settings
from django.core.handlers.exception import response_for_exception
from django.http import Http404, HttpResponse

BANNER = "حساب عرض ببيانات تجريبية، وليس حسابًا حقيقيًا"
ALLOWED_PREFIXES = ("/org/", "/api/v1/", "/hooks/", "/donor/")
ALLOWED_PATHS = ("/", "/robots.txt")


class DemoModeMiddleware:
    """Serves only the /org/ pages, the mobile API (/api/v1/) and robots.txt; everything else (Django admin,
    the observer pages) is 404, signed in or not. No page may be indexed."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if getattr(settings, "DEMO_MODE", False) and path not in ALLOWED_PATHS and not path.startswith(ALLOWED_PREFIXES):
            response = response_for_exception(request, Http404())  # the usual 404 page
        else:
            response = self.get_response(request)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response


def demo_mode(request):
    """Template context: the banner on every /org/ page, the sign-in page included; in a sample session
    (/org/sample/) the sample's banner instead, with the way back to the real account (ORG_ACCOUNT_URL)."""
    on = getattr(settings, "DEMO_MODE", False)
    session = getattr(request, "session", None)
    sample = bool(on and session is not None and session.get("org_sample"))
    account = getattr(settings, "ORG_ACCOUNT_URL", "").rstrip("/")
    return {"demo_mode": on, "demo_banner": BANNER if on else "", "sample_session": sample,
            "account_url": f"{account}/org/" if sample else ""}


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
