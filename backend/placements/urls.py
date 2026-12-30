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
]
