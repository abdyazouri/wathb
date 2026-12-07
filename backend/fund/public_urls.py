"""/fund/ — the public fund page and the Chuffed return page (fund/web.py)."""
from django.urls import path

from fund import web

app_name = "fund-public"

urlpatterns = [
    path("", web.fund_page, name="page"),
    path("thanks/", web.thanks_page, name="thanks"),
]
