"""/api/v1/org/ — the institution API (programmes/org_api.py). Nothing else in the API accepts these tokens."""
from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from programmes import org_api

urlpatterns = [
    path("auth/login/", org_api.OrgLoginView.as_view(), name="org-login"),
    path("auth/refresh/", TokenRefreshView.as_view(), name="org-token-refresh"),
    path("auth/logout/", org_api.OrgLogoutView.as_view(), name="org-logout"),
    path("me/", org_api.OrgMeView.as_view(), name="org-me"),
    path("programmes/<int:pk>/summary/", org_api.OrgSummaryView.as_view(), name="org-programme-summary"),
    path("programmes/<int:pk>/businesses/", org_api.OrgBusinessesView.as_view(), name="org-programme-businesses"),
    path("programmes/<int:pk>/placements/", org_api.OrgPlacementsView.as_view(), name="org-programme-placements"),
    path("programmes/<int:pk>/termination-requests/", org_api.OrgTerminationRequestsView.as_view(),
         name="org-programme-termination-requests"),
    path("programmes/<int:pk>/period-pays/", org_api.OrgPeriodPaysView.as_view(), name="org-programme-period-pays"),
    path("programmes/<int:pk>/extension-requests/", org_api.OrgExtensionRequestsView.as_view(),
         name="org-programme-extension-requests"),
    path("extension-requests/<int:pk>/approve/", org_api.OrgExtensionDecisionView.as_view(approve=True),
         name="org-extension-approve"),
    path("extension-requests/<int:pk>/refuse/", org_api.OrgExtensionDecisionView.as_view(approve=False),
         name="org-extension-refuse"),
    path("termination-requests/<int:pk>/approve/", org_api.OrgTerminationDecisionView.as_view(approve=True),
         name="org-termination-approve"),
    path("termination-requests/<int:pk>/refuse/", org_api.OrgTerminationDecisionView.as_view(approve=False),
         name="org-termination-refuse"),
    path("programmes/<int:pk>/days/", org_api.OrgDaysView.as_view(), name="org-programme-days"),
    path("programmes/<int:pk>/statements/", org_api.OrgStatementsView.as_view(), name="org-programme-statements"),
    path("programmes/<int:pk>/reports/", org_api.OrgReportsView.as_view(), name="org-programme-reports"),
    path("statement-lines/<str:line>/payment/", org_api.OrgPaymentView.as_view(), name="org-statement-line-payment"),
]
