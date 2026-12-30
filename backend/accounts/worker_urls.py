from django.urls import path
from accounts.views import WorkerProfileView
from accounts.wage_wallet_api import WageWalletSendCodeView, WageWalletView
from jobs.views import WorkerApplicationListView
from placements.api import QualificationConsentView, QualificationDocumentView, QualificationView

urlpatterns = [
    path("profile/", WorkerProfileView.as_view(), name="worker-profile"),
    # Placements (docs/PLACEMENTS.md): 404 while PLACEMENTS_ENABLED is off.
    path("qualification/", QualificationView.as_view(), name="worker-qualification"),
    path("qualification/consents/", QualificationConsentView.as_view(), name="worker-qualification-consents"),
    path("qualification/document/", QualificationDocumentView.as_view(), name="worker-qualification-document"),
    path("wage-wallet/", WageWalletView.as_view(), name="worker-wage-wallet"),
    path("wage-wallet/send-code/", WageWalletSendCodeView.as_view(), name="worker-wage-wallet-send-code"),
    path("applications/", WorkerApplicationListView.as_view(), name="worker-applications"),
]
