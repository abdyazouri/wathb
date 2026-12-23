"""The errors Django raises outside DRF (unknown URL, server error), chosen by the path's shape only, never by
whether the address exists, so a hidden or forbidden address (/ops/…, /internal/cycle/) answers exactly like one that
never existed:

- /api/: Arabic JSON, as the apps expect.
- Machine and file paths (/hooks/, /internal/, /static/, /media/, any …/assets/…, or a last part with a dot such as
  favicon.ico or a .csv): Django's own small pages, as before.
- Every other web path: the branded pages (yawmiyati.web), in both languages.
"""
from django.http import JsonResponse
from django.views import defaults

from yawmiyati import web

SMALL_PREFIXES = ("/hooks/", "/internal/", "/static/", "/media/")


def _is_api(request):
    return request.path.startswith("/api/")


def _is_small(path):
    return path.startswith(SMALL_PREFIXES) or "/assets/" in path or "." in path.rsplit("/", 1)[-1]


def not_found(request, exception=None):
    if _is_api(request):
        return JsonResponse({"error": "error", "detail": "غير موجود."}, status=404)
    if _is_small(request.path):
        return defaults.page_not_found(request, exception)
    return web.not_found_page()


def server_error(request):
    if _is_api(request):
        return JsonResponse(
            {"error": "error", "detail": "حدث خطأ في الخادم. الرجاء المحاولة لاحقاً."},
            status=500,
        )
    if _is_small(request.path):
        return defaults.server_error(request)
    return web.server_error_page()
