from django.urls import path

from moderation.views import BlockDeleteView, BlockListCreateView, ReportCreateView

urlpatterns = [
    path("reports/", ReportCreateView.as_view(), name="report-create"),
    path("blocks/", BlockListCreateView.as_view(), name="block-list"),
    path("blocks/<uuid:pk>/", BlockDeleteView.as_view(), name="block-delete"),
]
