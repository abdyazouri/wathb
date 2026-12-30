from django.urls import path, include
from reporting.views import PilotSummaryView, PilotSummaryExportView, ReconciliationExportView, ReconciliationView
from accounts.views import (
    AdminBusinessListView, AdminBusinessResetPasswordView, AdminBusinessVerifyView, AdminWorkerListView,
    AdminWorkerResetPasswordView, AdminWorkerVerifyView,
)
from accounts.wage_wallet_api import AdminPayableAssignmentsView, AdminPayeeWalletView
from audit.views import AuditLogView, RequestIpView
from disputes.urls import admin_urlpatterns as dispute_admin_urls
from funding.urls import admin_urlpatterns as funding_admin_urls
from wages.views import AdminStaleWageListView, AdminUnpaidWageListView
from audit.client_errors import AdminListView as ClientErrorListView
from jobs.admin_categories import CategoriesView, CategoryDetailView
from placements.admin_api import SpecialitiesView, SpecialityDetailView
from jobs.views import AdminApplicationActionView, AdminBusinessJobsView, AdminJobApplicationsView, AdminJobPublishView
from moderation.views import AdminReportListView, AdminReportResolveView
from notifications.announcements import AdminAnnouncementView
from programmes.api import AdminSupportPaymentIssuesView, AdminSupportPaymentResolveView
from programmes import admin_api as programmes_admin
from programmes import wathb_api

urlpatterns = [
    path("businesses/", AdminBusinessListView.as_view(), name="admin-business-list"),
    path("businesses/<int:pk>/verify/", AdminBusinessVerifyView.as_view(), name="admin-business-verify"),
    path("workers/", AdminWorkerListView.as_view(), name="admin-worker-list"),
    path("workers/<int:pk>/verify/", AdminWorkerVerifyView.as_view(), name="admin-worker-verify"),
    path("businesses/<int:pk>/reset-password/", AdminBusinessResetPasswordView.as_view(),
         name="admin-business-reset-password"),
    path("workers/<int:pk>/reset-password/", AdminWorkerResetPasswordView.as_view(), name="admin-worker-reset-password"),
    path("audit-log/", AuditLogView.as_view(), name="admin-audit-log"),
    path("request-ip/", RequestIpView.as_view(), name="admin-request-ip"),
    path("assignments/<uuid:pk>/payee-wallet/", AdminPayeeWalletView.as_view(), name="admin-payee-wallet"),
    path("workers/<int:pk>/payable-assignments/", AdminPayableAssignmentsView.as_view(),
         name="admin-worker-payable-assignments"),
    path("reports/pilot-summary/", PilotSummaryView.as_view(), name="admin-pilot-summary"),
    path("reports/pilot-summary/export/", PilotSummaryExportView.as_view(), name="admin-pilot-summary-export"),
    path("reconciliation/", ReconciliationView.as_view(), name="admin-reconciliation"),
    path("reconciliation/export/", ReconciliationExportView.as_view(), name="admin-reconciliation-export"),
    path("disputes/stale-wages/", AdminStaleWageListView.as_view(), name="admin-stale-wages"),
    path("disputes/unpaid-wages/", AdminUnpaidWageListView.as_view(), name="admin-unpaid-wages"),
    path("observers/", include("observers.api_urls")),
    path("reserve/", include("reserve.admin_urls")),
    path("categories/", CategoriesView.as_view(), name="admin-categories"),
    path("specialities/", SpecialitiesView.as_view(), name="admin-specialities"),
    path("specialities/<int:pk>/", SpecialityDetailView.as_view(), name="admin-speciality"),
    path("app-errors/", ClientErrorListView.as_view(), name="admin-app-errors"),
    path("categories/<int:pk>/", CategoryDetailView.as_view(), name="admin-category"),
    path("jobs/<uuid:pk>/publish/", AdminJobPublishView.as_view(), name="admin-job-publish"),
    path("jobs/<uuid:pk>/applications/", AdminJobApplicationsView.as_view(), name="admin-job-applications"),
    path("jobs/<uuid:pk>/applications/<uuid:app_id>/", AdminApplicationActionView.as_view(),
         name="admin-application-action"),
    path("businesses/<int:pk>/jobs/", AdminBusinessJobsView.as_view(), name="admin-business-jobs"),
    path("reports/", AdminReportListView.as_view(), name="admin-report-list"),
    path("reports/<uuid:pk>/resolve/", AdminReportResolveView.as_view(), name="admin-report-resolve"),
    path("announcements/", AdminAnnouncementView.as_view(), name="admin-announcements"),
    path("support-payments/", AdminSupportPaymentIssuesView.as_view(), name="admin-support-payments"),
    path("support-payments/<int:pk>/resolve/", AdminSupportPaymentResolveView.as_view(),
         name="admin-support-payment-resolve"),
    # Institution programmes (programmes/admin_api.py)
    path("institutions/", programmes_admin.InstitutionListView.as_view(), name="admin-institutions"),
    path("institutions/<int:pk>/", programmes_admin.InstitutionDetailView.as_view(), name="admin-institution"),
    path("institutions/<int:pk>/members/", programmes_admin.MemberCreateView.as_view(),
         name="admin-institution-members"),
    path("institutions/<int:pk>/members/<int:mid>/new-link/", programmes_admin.MemberNewLinkView.as_view(),
         name="admin-institution-member-new-link"),
    path("businesses/<int:pk>/programme-profile/", programmes_admin.BusinessProgrammeProfileView.as_view(),
         name="admin-business-programme-profile"),
    path("programmes/", programmes_admin.ProgrammeListView.as_view(), name="admin-programmes"),
    path("programmes/suggested-businesses/", programmes_admin.SuggestedBusinessesForNewView.as_view(),
         name="admin-programme-suggestions-new"),
    path("programmes/<int:pk>/", programmes_admin.ProgrammeDetailView.as_view(), name="admin-programme"),
    path("programmes/<int:pk>/suggested-businesses/", programmes_admin.SuggestedBusinessesView.as_view(),
         name="admin-programme-suggested-businesses"),
    path("programmes/<int:pk>/businesses/", programmes_admin.ProgrammeBusinessesView.as_view(),
         name="admin-programme-businesses"),
    path("programmes/<int:pk>/businesses/<int:pb_id>/payout-consent/", programmes_admin.PayoutConsentView.as_view(),
         name="admin-payout-consent"),
    path("programmes/<int:pk>/businesses/<int:pb_id>/payout-consent/withdraw/",
         programmes_admin.PayoutConsentView.as_view(withdraw=True), name="admin-payout-consent-withdraw"),
    path("programmes/<int:pk>/businesses/<int:pb_id>/leave/", programmes_admin.ProgrammeBusinessLeaveView.as_view(),
         name="admin-programme-business-leave"),
    path("programmes/<int:pk>/cancel/", programmes_admin.ProgrammeCancelView.as_view(),
         name="admin-programme-cancel"),
    path("programmes/<int:pk>/money/", wathb_api.MoneyView.as_view(), name="admin-programme-money"),
    path("programmes/<int:pk>/money/incoming/", wathb_api.MoneyActionView.as_view(action="incoming"),
         name="admin-programme-money-incoming"),
    path("programmes/<int:pk>/money/returns/", wathb_api.MoneyActionView.as_view(action="returns"),
         name="admin-programme-money-returns"),
    path("programmes/<int:pk>/money/keep-for-next/", wathb_api.MoneyActionView.as_view(action="keep"),
         name="admin-programme-money-keep"),
    path("programmes/<int:pk>/money/carry/", wathb_api.MoneyActionView.as_view(action="carry"),
         name="admin-programme-money-carry"),
    path("programmes/<int:pk>/money/cancel/", wathb_api.MoneyActionView.as_view(action="cancel"),
         name="admin-programme-money-cancel"),
    path("programmes/<int:pk>/money/entries/<int:entry>/void/", wathb_api.MoneyActionView.as_view(action="void"),
         name="admin-programme-money-void"),
    path("programmes/<int:pk>/summary/", programmes_admin.ProgrammeSummaryView.as_view(),
         name="admin-programme-summary"),
    path("demo/simulate-week/", programmes_admin.DemoSimulateWeekView.as_view(), name="admin-demo-simulate-week"),
    path("fund/", include("fund.admin_urls")),
    path("sms/", include("sms.admin_urls")),
] + dispute_admin_urls + funding_admin_urls

# The demo service only: walking a «وَثْب يدفع عنكم» programme's reserve cycle. Not routed at all elsewhere.
from django.conf import settings as _settings  # noqa: E402

if getattr(_settings, "DEMO_MODE", False):
    from reserve.admin_api import DemoClockView  # noqa: E402
    urlpatterns += [path("demo/reserve-clock/", DemoClockView.as_view(), name="admin-demo-reserve-clock")]
