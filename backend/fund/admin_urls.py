"""/api/v1/admin/fund/ — the Wathb Fund (fund/admin_api.py)."""
from django.urls import path

from fund import admin_api as v

urlpatterns = [
    path("campaigns/", v.CampaignListView.as_view(), name="fund-campaigns"),
    path("campaigns/<int:pk>/status/", v.CampaignStatusView.as_view(), name="fund-campaign-status"),
    path("donations/", v.DonationListView.as_view(), name="fund-donations"),
    path("donations/import/", v.DonationImportView.as_view(), name="fund-donations-import"),
    path("donations/<int:pk>/category/", v.DonationCategoryView.as_view(), name="fund-donation-category"),
    path("donations/<int:pk>/new-reference/", v.DonationNewReferenceView.as_view(), name="fund-donation-new-reference"),
    path("transfers/", v.TransferListView.as_view(), name="fund-transfers"),
    path("pools/", v.PoolsView.as_view(), name="fund-pools"),
    path("outbox/", v.OutboxView.as_view(), name="fund-outbox"),
    path("settings/", v.FundSettingsView.as_view(), name="fund-settings"),
    path("demo/simulate-donation/", v.DemoSimulateDonationView.as_view(), name="fund-demo-simulate-donation"),
]
