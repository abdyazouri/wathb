from django.urls import path

from reserve import admin_api as v

urlpatterns = [
    path("topups/", v.TopUpsView.as_view(), name="reserve-topups"),
    path("topups/<int:pk>/void/", v.TopUpVoidView.as_view(), name="reserve-topup-void"),
    path("claims/<int:pk>/reject/", v.ClaimRejectView.as_view(), name="reserve-claim-reject"),
]
urlpatterns += [
    path("payouts/", v.PayoutsView.as_view(), name="reserve-payouts"),
    path("payouts/<int:pk>/sent/", v.PayoutActionView.as_view(action="sent"), name="reserve-payout-sent"),
    path("payouts/<int:pk>/failed/", v.PayoutActionView.as_view(action="failed"), name="reserve-payout-failed"),
]
urlpatterns += [
    path("payouts/<int:pk>/decide/", v.PayoutDecideView.as_view(), name="reserve-payout-decide"),
]
