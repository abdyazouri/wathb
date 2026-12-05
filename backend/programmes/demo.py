"""The isolated demo of the /org/ pages (settings.DEMO_MODE, yawmiyati.settings.demo only)."""
from django.conf import settings
from django.core.handlers.exception import response_for_exception
from django.http import Http404, HttpResponse
from django.shortcuts import redirect

BANNER = "حساب عرض ببيانات تجريبية، وليس حسابًا حقيقيًا"
ALLOWED_PREFIXES = ("/org/", "/api/v1/health/")
ALLOWED_PATHS = ("/", "/robots.txt")


class DemoModeMiddleware:
    """Serves only what the /org/ pages need, the health check and robots.txt; everything else (the mobile
    API, Django admin, the observer pages) is 404, signed in or not. No page may be indexed."""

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
    """Template context: the banner on every /org/ page, the sign-in page included."""
    on = getattr(settings, "DEMO_MODE", False)
    return {"demo_mode": on, "demo_banner": BANNER if on else ""}


def root(request):
    return redirect("programmes:login")


def robots(request):
    return HttpResponse("User-agent: *\nDisallow: /\n", content_type="text/plain")
