from django.urls import path

from reserve import admin_api as v

urlpatterns = [
    path("topups/", v.TopUpsView.as_view(), name="reserve-topups"),
    path("topups/<int:pk>/void/", v.TopUpVoidView.as_view(), name="reserve-topup-void"),
    path("claims/<int:pk>/reject/", v.ClaimRejectView.as_view(), name="reserve-claim-reject"),
]
