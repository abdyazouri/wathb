"""«إرسال إشعار» in the admin's «أدوات الإدارة»: a notification from the admin to a group of users.

Each recipient gets an ordinary in-app Notification (type ADMIN_ANNOUNCEMENT), which is also pushed to
their phones (notifications.signals); the push shows the admin's title and text as written. No app
update is needed: the apps show any notification type.

Audiences: the test accounts (is_test: the Google Play review and closed-test accounts), all workers,
all businesses, everyone, or a list of phone numbers. Only active, undeleted workers and businesses
receive it. A preview (``"preview": true``) returns the number of recipients without sending.
Sent announcements are kept in the audit log, which is also the history the tab shows.
"""
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role, User
from accounts.permissions import IsAdminRole
from accounts.utils import normalize_phone
from notifications.models import Notification, NotificationType

ACTION = "announcement_sent"
HISTORY_SIZE = 20
MAX_PHONES = 200


class Audience:
    TESTERS = "TESTERS"
    WORKERS = "WORKERS"
    BUSINESSES = "BUSINESSES"
    ALL = "ALL"
    PHONES = "PHONES"
    CHOICES = [TESTERS, WORKERS, BUSINESSES, ALL, PHONES]


class AnnouncementSerializer(serializers.Serializer):
    # Blank is allowed only in a preview (the count is shown while the admin is still writing).
    title = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    body = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    audience = serializers.ChoiceField(choices=Audience.CHOICES, error_messages={"invalid_choice": "اختر المستلمين."})
    phones = serializers.ListField(child=serializers.CharField(max_length=30), required=False, default=list,
                                   max_length=MAX_PHONES)
    preview = serializers.BooleanField(required=False, default=False)

    def validate(self, data):
        errors = {}
        if data["audience"] == Audience.PHONES and not data["phones"]:
            errors["phones"] = "أدخل رقم هاتف واحدًا على الأقل."
        if not data["preview"]:
            if not data["title"]:
                errors["title"] = "اكتب عنوان الإشعار."
            if not data["body"]:
                errors["body"] = "اكتب نص الإشعار."
        if errors:
            raise serializers.ValidationError(errors)
        return data


def recipients(audience, phones=()):
    """(the users who receive it, the entered numbers that match no worker or business)."""
    users = User.objects.filter(is_active=True, deleted_at__isnull=True, role__in=[Role.WORKER, Role.BUSINESS])
    unknown = []
    if audience == Audience.TESTERS:
        users = users.filter(Q(worker_profile__is_test=True) | Q(business_profile__is_test=True))
    elif audience == Audience.WORKERS:
        users = users.filter(role=Role.WORKER)
    elif audience == Audience.BUSINESSES:
        users = users.filter(role=Role.BUSINESS)
    elif audience == Audience.PHONES:
        wanted = {}
        for raw in phones:
            try:
                wanted[normalize_phone(raw)] = raw.strip()
            except ValueError:
                unknown.append(raw.strip())
        users = users.filter(phone__in=wanted)
        found = set(users.values_list("phone", flat=True))
        unknown += [raw for phone, raw in wanted.items() if phone not in found]
    return users.distinct().order_by("pk"), unknown


class AdminAnnouncementView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        """The latest announcements, newest first."""
        from audit.models import AuditEvent
        events = AuditEvent.objects.filter(action=ACTION).order_by("-timestamp")[:HISTORY_SIZE]
        return Response([{
            "id": str(e.pk), "sent_at": e.timestamp, "title": e.details.get("title", ""),
            "body": e.details.get("body", ""), "audience": e.details.get("audience", ""),
            "recipients": e.details.get("recipients", 0),
        } for e in events])

    def post(self, request):
        from audit.models import AuditEvent
        serializer = AnnouncementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        users, unknown = recipients(data["audience"], data["phones"])
        count = users.count()
        if data["preview"]:
            return Response({"recipients": count, "unknown_phones": unknown})
        if count == 0:
            return Response({"detail": "لا يوجد مستلمون لهذا الإشعار.", "unknown_phones": unknown},
                            status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            # One by one, so each is pushed (the push is queued by the post_save signal).
            for user in users:
                Notification.objects.create(recipient=user, notification_type=NotificationType.ADMIN_ANNOUNCEMENT,
                                            title=data["title"], body=data["body"])
            AuditEvent.objects.create(
                actor=request.user, action=ACTION, model_name="Notification", object_id="",
                details={"title": data["title"], "body": data["body"], "audience": data["audience"],
                         "recipients": count})
        return Response({"sent": count, "unknown_phones": unknown}, status=status.HTTP_201_CREATED)
