from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from fund import views as fund_views
from sms import views as sms_views
from yawmiyati import cycle_view, web

urlpatterns = [
    path("", web.home, name="home"),  # yawmiyati/web.py: the sign-in links; no /ops/ or /observer/
    path("api/v1/", include("yawmiyati.api_urls")),
    path("observer/", include("observers.urls")),
    path("org/", include("programmes.urls")),
    path("ops/", include("adminweb.urls")),  # the admin web panel (adminweb); not /admin/, the most scanned path
    path("hooks/chuffed/", fund_views.chuffed_webhook, name="chuffed-webhook"),
    path("hooks/chuffed", fund_views.chuffed_webhook),  # Chuffed posts without the slash and follows no redirect
    path("hooks/hotsms/dlr/", sms_views.hotsms_dlr, name="hotsms-dlr"),
    # The scheduler's call (yawmiyati/cycle_view.py): 404 without the shared secret; not part of the API.
    path("internal/cycle/", cycle_view.run_scheduled, name="internal-cycle"),
    path("donor/", include("fund.donor_urls")),
]

# The Django admin is for local development only. In production every admin task goes through the
# admin app's API, which checks roles and writes the audit log; the Django admin does neither.
# Deliberately not switchable by an environment variable.
if not settings.IS_PRODUCTION:
    urlpatterns.insert(0, path("django-admin/", admin.site.urls))

if settings.DEBUG:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
        path(
            "api/v1/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url_name="schema"),
            name="swagger-ui",
        ),
    ]
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler404 = "yawmiyati.error_views.not_found"
handler500 = "yawmiyati.error_views.server_error"
