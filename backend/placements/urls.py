from django.urls import path

from placements import placement_api as pa
from placements.api import SpecialityListView

urlpatterns = [
    path("specialities/", SpecialityListView.as_view(), name="placements-specialities"),
    # phase 2 (docs/PLACEMENTS.md, section 8); every route answers 404 while PLACEMENTS_ENABLED is off
    path("placements/", pa.PlacementListView.as_view(), name="placements-list"),
    path("placements/<int:pk>/", pa.PlacementDetailView.as_view(), name="placements-detail"),
    path("placements/<int:pk>/publish/", pa.PlacementPublishView.as_view(), name="placements-publish"),
    path("placements/<int:pk>/cancel/", pa.PlacementCancelView.as_view(), name="placements-cancel"),
    path("placements/<int:pk>/apply/", pa.PlacementApplyView.as_view(), name="placements-apply"),
    path("placements/<int:pk>/applications/", pa.PlacementApplicationsView.as_view(), name="placements-applications"),
    path("placements/<int:pk>/applications/<int:app_id>/offer/", pa.ApplicationActionView.as_view(action="offer"),
         name="placements-offer"),
    path("placements/<int:pk>/applications/<int:app_id>/reject/", pa.ApplicationActionView.as_view(action="reject"),
         name="placements-reject"),
    path("placements/<int:pk>/applications/<int:app_id>/withdraw/", pa.ApplicationActionView.as_view(action="withdraw"),
         name="placements-withdraw"),
    path("placements/<int:pk>/seats/", pa.PlacementSeatsView.as_view(), name="placements-seats"),
    path("seats/", pa.SeatListView.as_view(), name="placements-seat-list"),
    path("seats/<int:pk>/", pa.SeatDetailView.as_view(), name="placements-seat-detail"),
    path("seats/<int:pk>/days/", pa.SeatDaysView.as_view(), name="placements-seat-days"),
    path("seats/<int:pk>/accept/", pa.SeatAcceptView.as_view(), name="placements-seat-accept"),
    path("seats/<int:pk>/decline/", pa.SeatDeclineView.as_view(), name="placements-seat-decline"),
    # phase 3 (section 9)
    path("seats/<int:pk>/absences/", pa.SeatAbsencesView.as_view(), name="placements-seat-absences"),
    path("seats/<int:pk>/withdraw/", pa.SeatWithdrawView.as_view(), name="placements-seat-withdraw"),
    path("seats/<int:pk>/termination-requests/", pa.SeatTerminationRequestsView.as_view(),
         name="placements-seat-termination-requests"),
    path("absences/<int:pk>/excuse/", pa.AbsenceExcuseView.as_view(), name="placements-absence-excuse"),
    # phase 4 (section 10)
    path("period-pays/", pa.PeriodPayListView.as_view(), name="placements-period-pays"),
    path("period-pays/<int:pk>/", pa.PeriodPayDetailView.as_view(), name="placements-period-pay"),
    path("period-pays/<int:pk>/declare/", pa.PeriodPayDeclareView.as_view(), name="placements-period-pay-declare"),
    path("period-pays/<int:pk>/confirm/", pa.PeriodPayConfirmView.as_view(), name="placements-period-pay-confirm"),
    path("period-pays/<int:pk>/report/", pa.PeriodPayReportView.as_view(), name="placements-period-pay-report"),
    path("period-pays/<int:pk>/settle/", pa.PeriodPaySettleView.as_view(), name="placements-period-pay-settle"),
    # phase 5 (section 11)
    path("period-pays/<int:pk>/extension/", pa.PeriodPayExtensionView.as_view(), name="placements-period-pay-extension"),
    path("extension-requests/", pa.ExtensionRequestListView.as_view(), name="placements-extension-requests"),
    path("extension-requests/<int:pk>/", pa.ExtensionRequestDetailView.as_view(), name="placements-extension-request"),
    path("extension-requests/<int:pk>/approve/", pa.ExtensionAdminDecisionView.as_view(approve=True),
         name="placements-extension-approve"),
    path("extension-requests/<int:pk>/reroute/", pa.ExtensionAdminDecisionView.as_view(approve=False),
         name="placements-extension-reroute"),
]
