from django.urls import path

from django.views.generic import RedirectView

from adminweb import fund, people, views

app_name = "adminweb"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("login/", views.login_view, name="login"),
    path("login/code/", views.code_view, name="code"),
    path("logout/", views.logout_view, name="logout"),
    path("people/", RedirectView.as_view(pattern_name="adminweb:workers"), name="people"),
    path("people/workers/", people.workers, name="workers"),
    path("people/workers/<int:pk>/", people.worker, name="worker"),
    path("people/businesses/", people.businesses, name="businesses"),
    path("people/businesses/<int:pk>/", people.business, name="business"),
    path("fund/", RedirectView.as_view(pattern_name="adminweb:fund-campaigns"), name="fund"),
    path("fund/campaigns/", fund.campaigns, name="fund-campaigns"),
    path("fund/donations/", fund.donations, name="fund-donations"),
    path("fund/donations/direct/", fund.direct, name="fund-direct"),
    path("fund/donations/<int:pk>/", fund.donation, name="fund-donation"),
    path("fund/transfers/", fund.transfers, name="fund-transfers"),
    path("fund/pools/", fund.pools, name="fund-pools"),
    path("fund/check/", fund.check, name="fund-check"),
    path("fund/outbox/", fund.outbox, name="fund-outbox"),
    path("fund/settings/", fund.fund_settings, name="fund-settings"),
    path("fund/donations/import/", views.donations_import, name="donations-import"),
    path("reports/pilot-summary/", views.pilot_summary, name="pilot-summary"),
    path("reports/pilot-summary/export/", views.pilot_summary_export, name="pilot-summary-export"),
    path("audit-log/", views.audit_log, name="audit-log"),
]
