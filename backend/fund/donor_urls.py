"""/donor/ — the donor portal (fund/web.py)."""
from django.urls import path

from fund import web

app_name = "fund-donor"

urlpatterns = [
    path("", web.portal_view, name="portal"),
    path("login/", web.login_view, name="login"),
    path("logout/", web.logout_view, name="logout"),
    path("choose/", web.choose_view, name="choose"),
    path("manifest.webmanifest", web.manifest_view, name="manifest"),
    path("assets/<str:name>", web.asset_view, name="asset"),
]
