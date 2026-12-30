from django.urls import path

from placements.api import SpecialityListView

urlpatterns = [
    path("specialities/", SpecialityListView.as_view(), name="placements-specialities"),
]
