from django.urls import path
from accounts.views import WorkerProfileView
from accounts.wage_wallet_api import WageWalletSendCodeView, WageWalletView
from jobs.views import WorkerApplicationListView

urlpatterns = [
    path("profile/", WorkerProfileView.as_view(), name="worker-profile"),
    path("wage-wallet/", WageWalletView.as_view(), name="worker-wage-wallet"),
    path("wage-wallet/send-code/", WageWalletSendCodeView.as_view(), name="worker-wage-wallet-send-code"),
    path("applications/", WorkerApplicationListView.as_view(), name="worker-applications"),
]
