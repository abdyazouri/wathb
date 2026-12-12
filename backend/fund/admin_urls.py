"""/api/v1/admin/fund/ — the Wathb Fund (fund/admin_api.py)."""
from django.urls import path

from fund import admin_api as v

urlpatterns = [
    path("campaigns/", v.CampaignListView.as_view(), name="fund-campaigns"),
    path("campaigns/<int:pk>/status/", v.CampaignStatusView.as_view(), name="fund-campaign-status"),
    path("donations/", v.DonationListView.as_view(), name="fund-donations"),
    path("donations/direct/", v.DirectDonationView.as_view(), name="fund-donations-direct"),
    path("donations/import/", v.DonationImportView.as_view(), name="fund-donations-import"),
    path("donations/<int:pk>/reverse/", v.DonationReverseView.as_view(), name="fund-donation-reverse"),
    path("donations/<int:pk>/category/", v.DonationCategoryView.as_view(), name="fund-donation-category"),
    path("donations/<int:pk>/new-reference/", v.DonationNewReferenceView.as_view(), name="fund-donation-new-reference"),
    path("transfers/", v.TransferListView.as_view(), name="fund-transfers"),
    path("pools/", v.PoolsView.as_view(), name="fund-pools"),
    path("outbox/", v.OutboxView.as_view(), name="fund-outbox"),
    path("outbox/sending/", v.OutboxSendingView.as_view(), name="fund-outbox-sending"),
    path("outbox/test/", v.OutboxTestView.as_view(), name="fund-outbox-test"),
    path("outbox/<int:pk>/resend/", v.OutboxResendView.as_view(), name="fund-outbox-resend"),
    path("settings/", v.FundSettingsView.as_view(), name="fund-settings"),
    path("demo/simulate-donation/", v.DemoSimulateDonationView.as_view(), name="fund-demo-simulate-donation"),
    path("check/preview/", v.CheckPreviewView.as_view(), name="fund-check-preview"),
    path("check/history/", v.CheckHistoryView.as_view(), name="fund-check-history"),
    path("check/run/", v.CheckRunView.as_view(), name="fund-check-run"),
    path("programmes/<int:pk>/", v.FundProgrammeView.as_view(), name="fund-programme"),
    path("weeks/<int:pk>/", v.FundWeekView.as_view(), name="fund-week"),
    path("weeks/<int:pk>/settle-now/", v.SettleNowView.as_view(), name="fund-week-settle-now"),
    path("daily/", v.DailyListView.as_view(), name="fund-daily"),
    path("daily/pay/", v.DailyPayView.as_view(), name="fund-daily-pay"),
    path("daily/ready.csv", v.DailyReadyFileView.as_view(), name="fund-daily-ready-file"),
    path("daily/payments/<int:pk>/resolve/", v.DailyResolveView.as_view(), name="fund-daily-resolve"),
    path("daily/absent/", v.DailyAbsentView.as_view(), name="fund-daily-absent"),
]
