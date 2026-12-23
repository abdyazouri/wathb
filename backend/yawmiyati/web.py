"""The site's own web pages (templates in programmes/templates/web/, the /org/ look): the home page at "/", and the
branded 404 and 500 for web paths (yawmiyati.error_views decides which paths get them).

- Home: Arabic by default, English with ?lang=en. Links to the institutions' sign-in and the donor portal, and to the
  public site. GET and HEAD only.
- 404 and 500: both languages, Arabic first, one button home. The same bytes for every path, so a 404 says nothing
  about which addresses exist. They are rendered with no request: no database, no session, no context processor,
  nothing from the request, so the 500 still renders when the database is down.
- All three: noindex (meta and X-Robots-Tag) and a Content-Security-Policy that allows only this site's styles, fonts
  and images (no scripts, no frames, no forms).
"""
import logging

from django.http import HttpResponseNotFound, HttpResponseServerError
from django.shortcuts import render
from django.template import loader
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)

# Written out in web/base.html, so the error pages need no URL lookup; the tests check they match programmes:asset.
ASSETS = ("/org/assets/fonts.css", "/org/assets/wathb-mark-on-dark.svg")
CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")

TEXT = {
    "ar": {"dir": "rtl", "name": "وَثْب", "line": "تطبيق يربط عمال اليومية بالمنشآت الصغيرة في غزة، ويوثّق كل يوم عمل.",
           "org": "دخول المؤسسات", "donor": "بوابة المتبرع", "about": "عن وَثْب"},
    "en": {"dir": "ltr", "name": "Wathb",
           "line": "An app that connects day workers with small businesses in Gaza and records every day of work.",
           "org": "Institution sign-in", "donor": "Donor portal", "about": "About Wathb"},
}


def _headers(response):
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Content-Security-Policy"] = CSP
    return response


@require_safe
def home(request):
    lang = request.GET.get("lang") if request.GET.get("lang") in TEXT else "ar"
    t = TEXT[lang]
    return _headers(render(request, "web/home.html", {"t": t, "lang": lang, "dir": t["dir"]}))


def not_found_page():
    return _headers(HttpResponseNotFound(loader.get_template("web/404.html").render()))


def server_error_page():
    try:
        body = loader.get_template("web/500.html").render()
    except Exception:  # the error page must never fail in turn: Django's own plain text then
        logger.exception("The 500 page did not render")
        return HttpResponseServerError("<h1>Server Error (500)</h1>")
    return _headers(HttpResponseServerError(body))
