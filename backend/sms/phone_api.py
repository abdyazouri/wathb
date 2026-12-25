"""Phone codes and password reset by SMS (/api/v1/auth/phone/…, /api/v1/auth/password/reset/), sms.codes.

- send-code / verify, without login: REGISTER and RESET_PASSWORD.
- me/send-code / me/verify: the signed-in user confirms their own number (VERIFY_PHONE → phone_verified_at).
- password/reset: workers and businesses only (accounts.passwords.RESETTABLE_ROLES). An admin or observer account
  can never be reset by SMS, so a stolen SIM opens no admin account.
While SMS_OTP_ENABLED is false (or SMS sending is not configured) they answer 503.
"""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.passwords import RESETTABLE_ROLES
from accounts.test_data import is_test_user
from accounts.utils import normalize_phone
from observers.audit import client_ip
from sms import codes
from sms.models import CodePurpose

PUBLIC_PURPOSES = (CodePurpose.REGISTER, CodePurpose.RESET_PASSWORD)
SENT = "أرسلنا رمزًا إلى رقمك."
RESET_SENT = "إذا كان الرقم مسجلاً سيصله رمز."
RESET_FAILED = "تعذّر تغيير كلمة المرور. اطلب رمزًا جديدًا."
# REGISTER for a number that has an account: what to do instead (people asked here for a code they meant for a reset).
REGISTERED = ("لهذا الرقم حساب في وَثْب، لذلك لا نرسل رمزًا هنا. ارجع إلى شاشة الدخول، وإن نسيت كلمة السر فاضغط "
              "«نسيت كلمة السر؟».")


def _disabled():
    return Response(codes.CodeError("disabled").body(), status=status.HTTP_503_SERVICE_UNAVAILABLE)


def _error(exc):
    return Response(exc.body(), status=exc.status)


def _bad(field, detail):
    return Response({"error": field, "detail": detail, field: [detail]}, status=status.HTTP_400_BAD_REQUEST)


def _sent(detail, resend_after=None):
    return Response({"detail": detail, "resend_after": resend_after or int(codes.COOLDOWN.total_seconds()),
                     "expires_in": int(codes.TTL.total_seconds())})


def _phone_and_purpose(data):
    try:
        phone = normalize_phone(str(data.get("phone") or ""))
    except ValueError as exc:
        return None, None, _bad("phone", str(exc))
    purpose = data.get("purpose")
    if purpose not in PUBLIC_PURPOSES:
        return None, None, _bad("purpose", "نوع الرمز غير معروف.")
    return phone, purpose, None


def resettable_user(phone):
    """The worker or business that may reset its password by SMS, or None (unknown, admin, observer, test,
    inactive or deleted)."""
    user = User.objects.filter(phone=phone, role__in=RESETTABLE_ROLES, is_active=True, deleted_at__isnull=True) \
        .select_related("worker_profile", "business_profile").first()
    return None if user is None or is_test_user(user) else user


class PublicView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []  # a stale token in the header must not get in the way


class SendCodeView(PublicView):
    """POST {phone, purpose}. REGISTER: refused when the phone has an account (REGISTERED).

    RESET_PASSWORD: the same generic answer, sent only to a resettable account; unknown, admin, observer and test
    numbers get it too, with no SMS. The limits are told as REGISTER tells them, so nobody waits for a code that is
    not coming: hourly, daily and ip answer 429 with retry_after, the same for a number with an account and one
    without; busy answers 503 as before. The cooldown stays the generic 200 (the code from less than a minute ago
    still works), with resend_after the seconds left. Accepted: a code whose SMS failed does not count toward the
    hourly and daily limits (a silent code does), so after a HotSMS failure the limit can come later for a number
    with an account; REGISTER already tells whether a number has one."""

    def post(self, request):
        if not codes.available():
            return _disabled()
        phone, purpose, error = _phone_and_purpose(request.data)
        if error:
            return error
        ip = client_ip(request)
        if purpose == CodePurpose.RESET_PASSWORD:
            user = resettable_user(phone)
            try:
                codes.issue(phone, purpose, ip=ip, user=user, send=user is not None, background=True)
            except codes.CodeError as exc:
                if exc.code != "cooldown":  # busy, hourly, daily, ip
                    return _error(exc)
                return _sent(RESET_SENT, resend_after=exc.retry_after)
            return _sent(RESET_SENT)
        if User.objects.filter(phone=phone).exists():
            return _bad("phone", REGISTERED)
        try:
            codes.issue(phone, purpose, ip=ip)
        except codes.CodeError as exc:
            return _error(exc)
        return _sent(SENT)


class VerifyCodeView(PublicView):
    """POST {phone, purpose, code} → {phone_token} (15 minutes, single use). REGISTER for a number that has an
    account: REGISTERED, before the code is looked at (no attempt counted)."""

    def post(self, request):
        if not codes.available():
            return _disabled()
        phone, purpose, error = _phone_and_purpose(request.data)
        if error:
            return error
        if purpose == CodePurpose.REGISTER and User.objects.filter(phone=phone).exists():
            return _bad("phone", REGISTERED)
        try:
            row = codes.verify(phone, purpose, request.data.get("code"), ip=client_ip(request))
        except codes.CodeError as exc:
            return _error(exc)
        return Response({"phone_token": codes.token_for(row), "expires_in": codes.TOKEN_AGE})


class MeSendCodeView(APIView):
    """POST — a code to the signed-in user's own registered number (VERIFY_PHONE)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if not codes.available():
            return _disabled()
        user = request.user
        if user.phone_verified_at:
            return _bad("phone", "رقمك مؤكَّد.")
        try:
            codes.issue(user.phone, CodePurpose.VERIFY_PHONE, ip=client_ip(request), user=user)
        except codes.CodeError as exc:
            return _error(exc)
        return _sent(SENT)


class MeVerifyView(APIView):
    """POST {code} — the right code sets phone_verified_at."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from accounts.serializers import UserSerializer
        if not codes.available():
            return _disabled()
        user = request.user
        ip = client_ip(request)
        try:
            row = codes.verify(user.phone, CodePurpose.VERIFY_PHONE, request.data.get("code"), user=user, ip=ip)
        except codes.CodeError as exc:
            return _error(exc)
        user.phone_verified_at = timezone.now()
        user.save(update_fields=["phone_verified_at"])
        codes.audit("phone_verified", row, ip, actor=user)
        return Response(UserSerializer(user).data)


class PasswordResetView(PublicView):
    """POST {phone, phone_token, new_password}. Workers and businesses only."""

    def post(self, request):
        from accounts.passwords import reset_password_by_sms
        if not codes.available():
            return _disabled()
        try:
            phone = normalize_phone(str(request.data.get("phone") or ""))
        except ValueError as exc:
            return _bad("phone", str(exc))
        token = request.data.get("phone_token")
        try:
            codes.check_token(token, phone, CodePurpose.RESET_PASSWORD)
        except codes.CodeError as exc:
            return _error(exc)
        user = resettable_user(phone)
        if user is None:
            return _bad("phone_token", RESET_FAILED)
        new = str(request.data.get("new_password") or "")
        if not new:
            return _bad("new_password", "هذا الحقل مطلوب.")
        try:
            validate_password(new, user=user)
        except DjangoValidationError as exc:
            return Response({"error": "new_password", "detail": exc.messages[0], "new_password": list(exc.messages)},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            with transaction.atomic():
                row = codes.check_token(token, phone, CodePurpose.RESET_PASSWORD, consume=True)
                reset_password_by_sms(user, new, ip_address=client_ip(request), code=row)
        except codes.CodeError as exc:
            return _error(exc)
        return Response({"detail": "تم تغيير كلمة المرور. سجّل الدخول بها."})
