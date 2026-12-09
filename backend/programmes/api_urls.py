from django.urls import path

from fund import business_api as fund_business
from programmes.api import SupportPaymentListView, SupportPaymentNotReceivedView, SupportPaymentRespondView

urlpatterns = [
    path("support-payments/", SupportPaymentListView.as_view(), name="support-payment-list"),
    path("support-payments/<int:pk>/confirm/", SupportPaymentRespondView.as_view(), name="support-payment-confirm"),
    path("support-payments/<int:pk>/not-received/", SupportPaymentNotReceivedView.as_view(),
         name="support-payment-not-received"),
    # The Wathb fund's daily support (fund/business_api.py)
    path("daily-support/", fund_business.DailySupportListView.as_view(), name="daily-support-list"),
    path("daily-support/<int:pk>/confirm/", fund_business.DailySupportRespondView.as_view(),
         name="daily-support-confirm"),
    path("daily-support/<int:pk>/not-received/", fund_business.DailySupportNotReceivedView.as_view(),
         name="daily-support-not-received"),
]
