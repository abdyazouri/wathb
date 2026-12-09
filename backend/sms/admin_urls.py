"""/api/v1/admin/sms/ — SMS through HotSMS (sms/admin_api.py)."""
from django.urls import path

from sms import admin_api as v

urlpatterns = [
    path("summary/", v.SummaryView.as_view(), name="sms-summary"),
    path("messages/", v.MessagesView.as_view(), name="sms-messages"),
    path("messages/<int:pk>/resend/", v.ResendView.as_view(), name="sms-message-resend"),
    path("test/", v.TestView.as_view(), name="sms-test"),
    path("preview/", v.PreviewView.as_view(), name="sms-preview"),
    path("webhook/connect/", v.WebhookConnectView.as_view(), name="sms-webhook-connect"),
    path("webhook/deliveries/", v.DeliveriesView.as_view(), name="sms-webhook-deliveries"),
]
