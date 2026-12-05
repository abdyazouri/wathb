"""URLs of the isolated /org/ demo (yawmiyati.settings.demo): nothing of the mobile API, Django admin or observer
pages exists here."""
from django.urls import include, path

from programmes import demo

urlpatterns = [
    path("", demo.root, name="demo-root"),
    path("robots.txt", demo.robots, name="robots"),
    path("api/v1/health/", include("yawmiyati.health_urls")),
    path("org/", include("programmes.urls")),
]

handler404 = "yawmiyati.error_views.not_found"
handler500 = "yawmiyati.error_views.server_error"
