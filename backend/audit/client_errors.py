"""Answers the apps could not read, reported by the apps (no personal data), for the admin to search by code."""
import datetime
import re

from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from audit.models import ClientError

KEEP = datetime.timedelta(days=30)
MERGE = datetime.timedelta(hours=1)
CODE = re.compile(r"^[IA]-[0-9A-F]{6}$")
PLATFORMS = ("ios", "android")
UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
NUMBER = re.compile(r"(?<=/)\d+(?=/|$)")
PHONE = re.compile(r"\+?\d{8,}")


def clean_endpoint(value):
    """IDs and query strings out: «wages/3f…/payment/?x=1» → «wages/:id/payment/»."""
    text = str(value or "").split("?")[0].strip()[:200]
    return NUMBER.sub(":id", UUID.sub(":id", text))


def clean_text(value, limit):
    return PHONE.sub("…", UUID.sub(":id", str(value or "").strip()))[:limit]


class ReportThrottle(SimpleRateThrottle):
    """At most 30 reports an hour from one address (the address is used for counting only, never stored)."""
    scope = "client_errors"
    rate = "30/hour"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class ReportView(APIView):
    """POST app/errors/ {"code", "path", "endpoint", "platform", "app_version"} → 204."""
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = [ReportThrottle]

    def post(self, request):
        d = request.data if isinstance(request.data, dict) else {}
        code = str(d.get("code") or "").strip().upper()
        platform = str(d.get("platform") or "").strip().lower()
        if not CODE.match(code) or platform not in PLATFORMS:
            return Response({"detail": "بلاغ غير صالح."}, status=status.HTTP_400_BAD_REQUEST)
        version = clean_text(d.get("app_version"), 30)
        now = timezone.now()
        with transaction.atomic():
            row = ClientError.objects.select_for_update().filter(code=code, platform=platform, app_version=version,
                                                                 last_seen__gte=now - MERGE).first()
            if row:
                row.count += 1
                row.last_seen = now
                row.save(update_fields=["count", "last_seen"])
            else:
                ClientError.objects.create(code=code, platform=platform, app_version=version,
                                           path=clean_text(d.get("path"), 500),
                                           endpoint=clean_endpoint(d.get("endpoint")))
        return Response(status=status.HTTP_204_NO_CONTENT)


def error_json(e):
    return {"id": e.pk, "code": e.code, "path": e.path, "endpoint": e.endpoint, "platform": e.platform,
            "app_version": e.app_version, "count": e.count, "first_seen": e.first_seen.isoformat(),
            "last_seen": e.last_seen.isoformat()}


class AdminListView(APIView):
    """GET admin/app-errors/?code=I-3F9A2C (part of a code is enough): the latest 200, newest first."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        rows = ClientError.objects.all()
        code = str(request.query_params.get("code") or "").strip().upper()
        if code:
            rows = rows.filter(code__icontains=code)
        return Response([error_json(e) for e in rows[:200]])


def purge(now=None):
    """Reports older than 30 days are deleted (from the scheduled cycle)."""
    now = now or timezone.now()
    return ClientError.objects.filter(last_seen__lt=now - KEEP).delete()[0]
