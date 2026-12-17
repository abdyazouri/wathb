from django.urls import path, include
from yawmiyati.app_config_view import AppConfigView, AppRulesView

urlpatterns = [
    path("app/config/", AppConfigView.as_view(), name="app-config"),
    path("app/rules/", AppRulesView.as_view(), name="app-rules"),
    path("health/", include("yawmiyati.health_urls")),
    path("auth/", include("accounts.auth_urls")),
    path("workers/", include("accounts.worker_urls")),
    path("businesses/", include("businesses.urls")),
    path("jobs/", include("jobs.urls")),
    path("assignments/", include("assignments.urls")),
    path("wages/", include("wages.urls")),
    path("disputes/", include("disputes.urls")),
    path("funding/", include("funding.urls")),
    path("notifications/", include("notifications.urls")),
    path("moderation/", include("moderation.urls")),
    path("programmes/", include("programmes.api_urls")),
    path("org/", include("programmes.org_api_urls")),
    path("admin/", include("reporting.admin_urls")),
]
