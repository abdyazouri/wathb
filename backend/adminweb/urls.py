from django.urls import path

from django.views.generic import RedirectView

from adminweb import (fund, institutions, people, people_edit, programme_people, programmes, programmes_edit, security,
                      views)

app_name = "adminweb"

urlpatterns = [
    path("", views.overview, name="overview"),
    path("login/", views.login_view, name="login"),
    path("login/totp/", views.totp_view, name="totp"),
    path("security/", security.security, name="security"),
    path("security/recovery-codes/", security.recovery_codes, name="security-recovery-codes"),
    path("security/disable/", security.disable, name="security-disable"),
    path("logout/", views.logout_view, name="logout"),
    path("people/", RedirectView.as_view(pattern_name="adminweb:workers"), name="people"),
    path("people/workers/", people.workers, name="workers"),
    path("people/workers/new/", people_edit.worker_new, name="worker-new"),
    path("people/workers/<int:pk>/", people.worker, name="worker"),
    path("people/workers/<int:pk>/edit/", people_edit.worker_edit, name="worker-edit"),
    path("people/businesses/", people.businesses, name="businesses"),
    path("people/businesses/new/", people_edit.business_new, name="business-new"),
    path("people/businesses/<int:pk>/", people.business, name="business"),
    path("people/businesses/<int:pk>/edit/", people_edit.business_edit, name="business-edit"),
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
    path("programmes/", programmes.programmes, name="programmes"),
    path("programmes/new/", programmes_edit.create, name="programme-new"),
    path("programmes/<int:pk>/", programmes.programme, name="programme"),
    path("programmes/<int:pk>/edit/", programmes_edit.edit, name="programme-edit"),
    path("programmes/<int:pk>/businesses/", programme_people.businesses, name="programme-businesses"),
    path("programmes/<int:pk>/eligible/", programme_people.eligible, name="programme-eligible"),
    path("programmes/daily/", programmes.daily_payments, name="daily"),
    path("programmes/daily/ready.csv", programmes.daily_ready_file, name="daily-ready-file"),
    path("institutions/", institutions.institutions, name="institutions"),
    path("institutions/<int:pk>/", institutions.institution, name="institution"),
    path("observers/", institutions.observers, name="observers"),
    path("reports/pilot-summary/", views.pilot_summary, name="pilot-summary"),
    path("reports/pilot-summary/export/", views.pilot_summary_export, name="pilot-summary-export"),
    path("audit-log/", views.audit_log, name="audit-log"),
]
