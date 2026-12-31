from django.urls import path

from placements import portal
from programmes import views

app_name = "programmes"

urlpatterns = [
    path("", views.home, name="dashboard"),
    path("welcome/", views.welcome, name="welcome"),
    path("sample/", views.sample_entry, name="sample"),  # demo service only (404 elsewhere)
    path("businesses/", views.businesses, name="businesses"),
    path("workers/", views.workers, name="workers"),
    path("days/", views.days, name="days"),
    path("statements/", views.statements, name="statements"),
    path("statements/payments.csv", views.statement_payments_csv, name="statement-payments-csv"),
    path("statements/unmatched.csv", views.statement_reconciliation_csv, name="statement-unmatched-csv"),
    path("balance/", views.balance, name="balance"),
    path("balance.csv", views.balance_csv, name="balance-csv"),
    path("reports/", views.reports, name="reports"),
    path("reports/summary.csv", views.report_summary_csv, name="report-summary-csv"),
    path("reports/days.csv", views.report_days_csv, name="report-days-csv"),
    path("reports/print/", views.report_print, name="report-print"),
    path("settings/", views.settings_page, name="settings"),
    # Placements (docs/PLACEMENTS.md): 404 while PLACEMENTS_ENABLED is off.
    path("workers/<int:pk>/qualification/", portal.qualification, name="qualification"),
    path("workers/<int:pk>/qualification/document/", portal.qualification_document, name="qualification-document"),
    path("candidates/", portal.candidates, name="candidates"),
    path("placements/", portal.placements_page, name="placements"),
    path("placements/<int:pk>/", portal.placement_detail, name="placement-detail"),
    path("placements/statement/", portal.period_statement, name="period-statement"),
    path("placements/statement.csv", portal.period_statement_csv, name="period-statement-csv"),
    path("placements/requests/", portal.termination_requests, name="termination-requests"),
    path("placements/extensions/", portal.extension_requests, name="extension-requests"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("set-password/<str:uidb64>/<str:token>/", views.set_password_view, name="set-password"),
    path("assets/<str:name>", views.asset, name="asset"),
]
