import hashlib

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView

from accounts.sessions import app_refresh
from accounts.models import BusinessProfile, Role, User, WorkerProfile
from accounts.permissions import IsWorker, IsBusiness, IsAdminRole
from accounts.utils import normalize_phone
from accounts.serializers import (
    PhoneTokenObtainPairSerializer,
    RegisterSerializer,
    UserSerializer,
    WorkerProfileSerializer,
    AdminWorkerProfileSerializer,
    BusinessProfileSerializer,
    AdminBusinessProfileSerializer,
)
from notifications import welcome
from yawmiyati.pagination import WholeListPagination
from yawmiyati.request_ip import client_ip


class _LoginPerIPThrottle(SimpleRateThrottle):
    scope = "login_per_ip"

    def get_ident(self, request):
        # DRF's own get_ident keys on the whole X-Forwarded-For (no NUM_PROXIES), which the client can vary.
        return client_ip(request) or ""

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class _LoginPerPhoneThrottle(SimpleRateThrottle):
    scope = "login_per_phone"

    def get_cache_key(self, request, view):
        phone = str((request.data or {}).get("phone", ""))
        if not phone:
            return None
        try:  # one number however it is written (Arabic digits, spaces, dashes): one count
            phone = normalize_phone(phone)
        except ValueError:
            pass
        ident = hashlib.sha256(phone.encode()).hexdigest()[:32]
        return self.cache_format % {"scope": self.scope, "ident": ident}


class PhoneTokenObtainPairView(TokenObtainPairView):
    serializer_class = PhoneTokenObtainPairSerializer
    throttle_classes = [_LoginPerIPThrottle, _LoginPerPhoneThrottle]

    def get_throttles(self):
        from django.conf import settings
        # When tests set DEFAULT_THROTTLE_CLASSES = [] we honour that and skip throttling.
        drf_cfg = getattr(settings, "REST_FRAMEWORK", {})
        if drf_cfg.get("DEFAULT_THROTTLE_CLASSES") == []:
            return []
        return super().get_throttles()


class RegisterView(generics.CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():  # the phone_token is used only if the account is created
            user = serializer.save()
            if user.role == Role.WORKER:
                welcome.send(user)
        refresh = app_refresh(user)
        return Response(
            {
                "user": UserSerializer(user).data,
                "access": str(refresh.access_token),
                "refresh": str(refresh),
            },
            status=status.HTTP_201_CREATED,
        )


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        data = UserSerializer(user).data
        if user.role == Role.WORKER:
            try:
                data["profile"] = WorkerProfileSerializer(user.worker_profile).data
            except Exception:
                data["profile"] = None
        elif user.role == Role.BUSINESS:
            try:
                data["profile"] = BusinessProfileSerializer(user.business_profile).data
            except Exception:
                data["profile"] = None
        return Response(data)

    def patch(self, request):
        from accounts.utils import normalize_phone
        user = request.user
        allowed = {"phone"}
        updates = {k: v for k, v in request.data.items() if k in allowed}
        if "phone" in updates:
            try:
                updates["phone"] = normalize_phone(updates["phone"])
            except ValueError as exc:
                return Response({"phone": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
            if User.objects.filter(phone=updates["phone"]).exclude(pk=user.pk).exists():
                return Response({"phone": "رقم الهاتف هذا مسجّل مسبقاً."}, status=status.HTTP_400_BAD_REQUEST)
        if "phone" in updates and updates["phone"] != user.phone:
            updates["phone_verified_at"] = None  # a new number is not confirmed yet
        for field, value in updates.items():
            setattr(user, field, value)
        user.save(update_fields=list(updates.keys()))
        return Response(UserSerializer(user).data)


class WorkerProfileView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsWorker]
    serializer_class = WorkerProfileSerializer

    def get_object(self):
        return self.request.user.worker_profile


class BusinessProfileView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsBusiness]
    serializer_class = BusinessProfileSerializer

    def get_object(self):
        return self.request.user.business_profile


class AdminBusinessListView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminBusinessProfileSerializer
    pagination_class = WholeListPagination

    def get_queryset(self):
        from accounts.models import BusinessProfile
        qs = BusinessProfile.objects.select_related("user").order_by("-id")
        status_filter = self.request.query_params.get("verification_status")
        if status_filter:
            qs = qs.filter(verification_status=status_filter)
        return qs


def suspend_business(admin, bp, reason, **audit_details):
    """«إيقاف المنشأة» (also from a report): unverified, so it cannot publish."""
    bp.verification_status = "SUSPENDED"
    bp.suspension_reason = reason
    bp.save()
    bp.user.is_verified = False
    bp.user.save(update_fields=["is_verified"])
    _log_audit(admin, "business_suspended", "BusinessProfile", str(bp.pk), {"reason": reason, **audit_details})


def suspend_worker(admin, wp, **audit_details):
    """«إيقاف العامل» (also from a report): unverified, so he cannot apply."""
    wp.user.is_verified = False
    wp.user.save(update_fields=["is_verified"])
    _log_audit(admin, "worker_suspended", "WorkerProfile", str(wp.pk), audit_details or None)


def approve_business(admin, bp, reason=""):
    """«موافقة» or «إعادة التفعيل»: verified, so it can publish (the API and the admin web panel)."""
    bp.verification_status = "APPROVED"
    bp.verified_by = admin
    bp.verified_at = timezone.now()
    bp.suspension_reason = ""
    bp.save()
    bp.user.is_verified = True
    bp.user.save(update_fields=["is_verified"])
    _log_audit(admin, "business_approved", "BusinessProfile", str(bp.pk))


def reject_business(admin, bp, reason=""):
    bp.verification_status = "REJECTED"
    bp.suspension_reason = reason
    bp.save()
    _log_audit(admin, "business_rejected", "BusinessProfile", str(bp.pk), {"reason": reason})


# PATCH admin/businesses/<id>/verify/ {"action"}; suspend needs a reason (checked by the caller).
BUSINESS_ACTIONS = {"approve": approve_business, "reject": reject_business, "suspend": suspend_business}


def verify_worker(admin, wp):
    """«توثيق العامل» (the API and the admin web panel)."""
    wp.user.is_verified = True
    wp.user.save(update_fields=["is_verified"])
    _log_audit(admin, "worker_verified", "WorkerProfile", str(wp.pk))


class AdminBusinessVerifyView(APIView):
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def patch(self, request, pk):
        from accounts.models import BusinessProfile
        try:
            bp = BusinessProfile.objects.select_related("user").get(pk=pk)
        except BusinessProfile.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action")
        reason = request.data.get("reason", "")
        if action == "suspend" and not reason:
            return Response({"detail": "يجب ذكر سبب الإيقاف."}, status=status.HTTP_400_BAD_REQUEST)
        if action not in BUSINESS_ACTIONS:
            return Response({"detail": "الإجراء غير صالح. الخيارات: approve أو reject أو suspend."}, status=status.HTTP_400_BAD_REQUEST)
        BUSINESS_ACTIONS[action](request.user, bp, reason)
        return Response(AdminBusinessProfileSerializer(bp).data)


class AdminWorkerListView(generics.ListAPIView):
    permission_classes = [IsAdminRole]
    serializer_class = AdminWorkerProfileSerializer
    pagination_class = WholeListPagination

    def get_queryset(self):
        qs = WorkerProfile.objects.select_related("user").order_by("-id")
        is_verified = self.request.query_params.get("is_verified")
        if is_verified is not None:
            qs = qs.filter(user__is_verified=is_verified.lower() == "true")
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(user__phone__icontains=search) |
                Q(full_name__icontains=search)
            )
        return qs


class AdminWorkerVerifyView(APIView):
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def patch(self, request, pk):
        try:
            wp = WorkerProfile.objects.select_related("user").get(pk=pk)
        except WorkerProfile.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        action = request.data.get("action")

        if action == "verify":
            verify_worker(request.user, wp)
        elif action == "suspend":
            suspend_worker(request.user, wp)
        else:
            return Response(
                {"detail": "الإجراء غير صالح. الخيارات: verify أو suspend."},
                status=status.HTTP_400_BAD_REQUEST
            )

        return Response(AdminWorkerProfileSerializer(wp).data)


class _DeleteAccountThrottle(UserRateThrottle):
    scope = "delete_account"


class LogoutView(TokenBlacklistView):
    """POST {"refresh", "device_token"?}: blacklists the refresh token and stops push to this device —
    the given device token, or every device of the user when an older app sends none."""

    def post(self, request, *args, **kwargs):
        from rest_framework_simplejwt.settings import api_settings as jwt_settings
        from notifications.models import DeviceToken
        try:
            user_id = RefreshToken(request.data.get("refresh", "")).payload.get(jwt_settings.USER_ID_CLAIM)
        except Exception:
            user_id = None
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200 and user_id is not None:
            tokens = DeviceToken.objects.filter(user_id=user_id)
            device_token = str(request.data.get("device_token", "")).strip()
            (tokens.filter(token=device_token) if device_token else tokens).delete()
        return response


class _ChangePasswordThrottle(UserRateThrottle):
    scope = "change_password"


class ChangePasswordView(APIView):
    """POST {"current_password", "new_password"}: the user's own new password (also how a
    temporary password from an admin is replaced; this clears the flag)."""
    permission_classes = [IsAuthenticated]
    throttle_classes = [_ChangePasswordThrottle]

    def post(self, request):
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as DjangoValidationError
        from accounts.passwords import change_password

        user = request.user
        current = str(request.data.get("current_password", ""))
        new = str(request.data.get("new_password", ""))
        if not current or not user.check_password(current):
            raise ValidationError({"current_password": ["كلمة المرور الحالية غير صحيحة."]})
        if not new:
            raise ValidationError({"new_password": ["هذا الحقل مطلوب."]})
        if new == current:
            raise ValidationError({"new_password": ["اختر كلمة مرور مختلفة عن الحالية."]})
        try:
            validate_password(new, user=user)
        except DjangoValidationError as exc:
            raise ValidationError({"new_password": list(exc.messages)})
        change_password(user, new, ip_address=client_ip(request))
        return Response({"detail": "تم تغيير كلمة المرور."})


class ConsentView(APIView):
    """POST {"consent_version": <the current version>}: a signed-in worker or business accepts the
    current consent (the 18+ confirmation and the privacy policy). Records the version and date."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from audit.models import AuditEvent
        from accounts.consent import CONSENT_ROLES, CONSENT_VERSION

        user = request.user
        if user.role not in CONSENT_ROLES:
            raise ValidationError({"detail": "لا تحتاج هذه الحسابات إلى الموافقة."})
        if request.data.get("consent_version") != CONSENT_VERSION:
            raise ValidationError({"consent_version": [f"يجب الموافقة على الشروط الحالية (الإصدار {CONSENT_VERSION})."]})
        with transaction.atomic():
            user.consent_version = CONSENT_VERSION
            user.accepted_at = timezone.now()
            user.save(update_fields=["consent_version", "accepted_at"])
            AuditEvent.objects.create(actor=user, action="consent_accepted", model_name="User", object_id=str(user.pk),
                                      details={"version": CONSENT_VERSION}, ip_address=client_ip(request))
        return Response({"consent_version": user.consent_version, "accepted_at": user.accepted_at})


def _admin_reset_password(request, user):
    from accounts.passwords import reset_password_by_admin
    if not user.is_active:
        return Response({"detail": "الحساب غير نشط."}, status=status.HTTP_400_BAD_REQUEST)
    password = reset_password_by_admin(request.user, user, ip_address=client_ip(request))
    return Response({"temporary_password": password})


class AdminBusinessResetPasswordView(APIView):
    """POST: a temporary password for the business owner, shown to the admin once."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            bp = BusinessProfile.objects.select_related("user").get(pk=pk)
        except BusinessProfile.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        return _admin_reset_password(request, bp.user)


class AdminWorkerResetPasswordView(APIView):
    """POST: a temporary password for the worker, shown to the admin once."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        try:
            wp = WorkerProfile.objects.select_related("user").get(pk=pk)
        except WorkerProfile.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        return _admin_reset_password(request, wp.user)


class DeleteAccountView(APIView):
    """POST {"password": "..."} — anonymise and deactivate the caller's account.

    403 on a wrong password; 409 while assignments, wages or disputes are still
    open (a business must never escape unpaid wages); 204 on success.
    """
    permission_classes = [IsAuthenticated]
    throttle_classes = [_DeleteAccountThrottle]

    def post(self, request):
        from accounts.deletion import blockers_detail, delete_account

        password = request.data.get("password")
        if not password:
            raise ValidationError({"password": ["هذا الحقل مطلوب."]})
        if not request.user.check_password(password):
            return Response({"detail": "كلمة المرور غير صحيحة."}, status=status.HTTP_403_FORBIDDEN)

        blockers = delete_account(request.user)
        if blockers:
            return Response(
                {"detail": blockers_detail(blockers), "blockers": blockers},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


def _log_audit(actor, action, model_name, object_id, details=None):
    """Raises on failure, so the action it records rolls back with it."""
    from audit.models import AuditEvent
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        model_name=model_name,
        object_id=object_id,
        details=details or {},
    )
