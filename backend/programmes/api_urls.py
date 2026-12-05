from django.urls import path

from programmes.api import SupportPaymentListView, SupportPaymentNotReceivedView, SupportPaymentRespondView

urlpatterns = [
    path("support-payments/", SupportPaymentListView.as_view(), name="support-payment-list"),
    path("support-payments/<int:pk>/confirm/", SupportPaymentRespondView.as_view(), name="support-payment-confirm"),
    path("support-payments/<int:pk>/not-received/", SupportPaymentNotReceivedView.as_view(),
         name="support-payment-not-received"),
]
