from django.urls import path

from fund import business_api as fund_business
from reserve import business_api as reserve_business
from programmes.api import SupportPaymentListView, SupportPaymentNotReceivedView, SupportPaymentRespondView

urlpatterns = [
    path("support-payments/", SupportPaymentListView.as_view(), name="support-payment-list"),
    path("support-payments/<int:pk>/confirm/", SupportPaymentRespondView.as_view(), name="support-payment-confirm"),
    path("support-payments/<int:pk>/not-received/", SupportPaymentNotReceivedView.as_view(),
         name="support-payment-not-received"),
    # «الرصيد المحجوز» (reserve/business_api.py)
    path("reserve/", reserve_business.ReserveView.as_view(), name="reserve"),
    path("reserve/notify-transfer/", reserve_business.NotifyTransferView.as_view(), name="reserve-notify-transfer"),
    path("reserve/refund/", reserve_business.RefundRequestView.as_view(), name="reserve-refund"),
    # The Wathb fund's daily support (fund/business_api.py)
    path("daily-support/", fund_business.DailySupportListView.as_view(), name="daily-support-list"),
    path("daily-support/<int:pk>/confirm/", fund_business.DailySupportRespondView.as_view(),
         name="daily-support-confirm"),
    path("daily-support/<int:pk>/not-received/", fund_business.DailySupportNotReceivedView.as_view(),
         name="daily-support-not-received"),
]
