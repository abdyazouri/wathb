"""URLs of the isolated demo service (yawmiyati.settings.demo): the /org/ pages and the mobile API for the iPhone
demo build. Django admin and the observer pages do not exist here."""
from django.urls import include, path

from fund import views as fund_views
from sms import views as sms_views
from programmes import demo
from yawmiyati import web

urlpatterns = [
    path("", web.home, name="home"),  # the same home page as the real service
    path("robots.txt", demo.robots, name="robots"),
    path("api/v1/", include("yawmiyati.api_urls")),
    path("org/", include("programmes.urls")),
    path("hooks/chuffed/", fund_views.chuffed_webhook, name="chuffed-webhook"),
    path("hooks/chuffed", fund_views.chuffed_webhook),  # Chuffed posts without the slash and follows no redirect
    path("hooks/hotsms/dlr/", sms_views.hotsms_dlr, name="hotsms-dlr"),
    path("donor/", include("fund.donor_urls")),
]

handler404 = "yawmiyati.error_views.not_found"
handler500 = "yawmiyati.error_views.server_error"
