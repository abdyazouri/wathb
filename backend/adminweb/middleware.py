PREFIX = "/admin/"


class AdminWebMiddleware:
    """Every /admin/ answer: never indexed, never cached (every worker, business and shekel is on these pages), never
    framed, no referrer to other sites. Who may open a page is checked in the views (adminweb.views.panel_page)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith(PREFIX):
            response["X-Robots-Tag"] = "noindex, nofollow"
            response["Cache-Control"] = "no-store"
            response["X-Frame-Options"] = "DENY"
            response["Referrer-Policy"] = "same-origin"
        return response
