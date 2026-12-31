from django.conf import settings
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from audit.models import AuditEvent
from audit.serializers import AuditEventSerializer
from yawmiyati.request_ip import client_ip, forwarded_chain


class AuditLogView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AuditEventSerializer
    filterset_fields = ["action", "model_name"]
    search_fields = ["action", "model_name", "object_id"]

    def get_queryset(self):
        from placements.client import audit_for_client
        return audit_for_client(AuditEvent.objects.select_related("actor").all(), self.request)  # placement events only for a client that knows placements


class RequestIpView(APIView):
    """GET (admin): how the server sees the admin's own request, to set TRUSTED_PROXY_HOPS: REMOTE_ADDR, the
    X-Forwarded-For entries, the hops and the address chosen. Only the caller's own request; nothing is stored."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response({"remote_addr": request.META.get("REMOTE_ADDR"), "x_forwarded_for": forwarded_chain(request),
                         "trusted_proxy_hops": settings.TRUSTED_PROXY_HOPS, "client_ip": client_ip(request)})
