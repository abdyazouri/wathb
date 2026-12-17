from django.urls import path

from reserve import admin_api as v

urlpatterns = [
    path("rules/", v.RulesView.as_view(), name="reserve-rules"),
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
urlpatterns += [
    path("refunds/", v.RefundsView.as_view(), name="reserve-refunds"),
    path("refunds/<int:pk>/sent/", v.RefundActionView.as_view(action="sent"), name="reserve-refund-sent"),
    path("refunds/<int:pk>/cancel/", v.RefundActionView.as_view(action="cancel"), name="reserve-refund-cancel"),
]
urlpatterns += [
    path("accounts/", v.MoneyAccountsView.as_view(), name="reserve-money-accounts"),
    path("reconciliation/", v.ReconciliationView.as_view(), name="reserve-reconciliation"),
    path("operating/", v.OperatingView.as_view(), name="reserve-operating"),
]
urlpatterns += [
    path("weeks/", v.WeeksView.as_view(), name="reserve-weeks"),
]
urlpatterns += [
    path("payouts/batch/<slug:key>/", v.PayoutProviderActionView.as_view(), name="reserve-payout-batch-action"),
    path("payouts/<int:pk>/actions/<slug:key>/", v.PayoutProviderActionView.as_view(), name="reserve-payout-action"),
]
