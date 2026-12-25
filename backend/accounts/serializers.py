from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from accounts.consent import CONSENT_VERSION, consent_required
from accounts.models import User, WorkerProfile, BusinessProfile, Role, WEB_ONLY_ROLES


def _normalize(phone: str) -> str:
    from accounts.utils import normalize_phone
    try:
        return normalize_phone(phone)
    except ValueError as exc:
        raise serializers.ValidationError(str(exc)) from exc


class PhoneTokenObtainPairSerializer(TokenObtainPairSerializer):
    """JWT login serializer that normalizes the phone before authenticate()."""

    @classmethod
    def get_token(cls, user):
        from accounts.sessions import stamp
        return stamp(super().get_token(user), user)

    def validate(self, attrs):
        raw = attrs.get(self.username_field, "")
        if raw:
            try:
                attrs[self.username_field] = _normalize(raw)
            except serializers.ValidationError:
                pass  # let authenticate() fail naturally → 401
        data = super().validate(attrs)
        # Observers and institution members use the web only, never the mobile apps.
        if self.user.role in WEB_ONLY_ROLES:
            raise AuthenticationFailed("بيانات الدخول غير صحيحة.")
        return data


def registered_phone():
    """Registration with a number that has an account: back to sign-in, and to «نسيت كلمة السر؟» only while codes
    can be sent (without them there is no SMS reset)."""
    from sms import codes
    text = "لهذا الرقم حساب في وَثْب. ارجع إلى شاشة الدخول"
    return f"{text}، وإن نسيت كلمة السر فاضغط «نسيت كلمة السر؟»." if codes.available() else f"{text}."


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, validators=[validate_password])
    consent_version = serializers.IntegerField(write_only=True)
    full_name = serializers.CharField(write_only=True, required=False)
    legal_name = serializers.CharField(write_only=True, required=False)
    contact_name = serializers.CharField(write_only=True, required=False)
    contact_phone = serializers.CharField(write_only=True, required=False)
    # A phone_token from /auth/phone/verify/ (REGISTER) for this phone: sets phone_verified_at. Required only when
    # SMS_PHONE_VERIFICATION_REQUIRED (with SMS_OTP_ENABLED); today's apps send none.
    phone_token = serializers.CharField(write_only=True, required=False, allow_blank=True)

    class Meta:
        model = User
        fields = [
            "phone", "email", "password", "role", "consent_version",
            "full_name", "legal_name", "contact_name", "contact_phone", "phone_token",
        ]
        # Uniqueness is checked in validate_phone/validate_email with Arabic messages;
        # the auto-generated validators would say "User with this email already exists."
        extra_kwargs = {
            "phone": {"validators": []},
            "email": {"required": False, "allow_null": True, "validators": []},
        }

    def validate_phone(self, value):
        normalized = _normalize(value)
        if User.objects.filter(phone=normalized).exists():
            raise serializers.ValidationError(registered_phone())
        return normalized

    def validate_email(self, value):
        if value == "":
            return None
        if value and User.objects.filter(email=value).exists():
            raise serializers.ValidationError("البريد الإلكتروني هذا مسجّل مسبقاً.")
        return value

    def validate_consent_version(self, value):
        # Until the release-day switch (settings.CONSENT_REQUIRED_VERSION) older apps may still send v1.
        if not settings.CONSENT_REQUIRED_VERSION <= value <= CONSENT_VERSION:
            raise serializers.ValidationError(
                f"يجب الموافقة على الشروط الحالية (الإصدار {CONSENT_VERSION})."
            )
        return value

    def validate(self, attrs):
        role = attrs.get("role")
        if role == Role.WORKER and not attrs.get("full_name"):
            raise serializers.ValidationError({"full_name": "الاسم الكامل مطلوب للعمال."})
        if role == Role.BUSINESS and not attrs.get("legal_name"):
            raise serializers.ValidationError({"legal_name": "الاسم التجاري مطلوب للمنشآت."})
        if role == Role.BUSINESS and not attrs.get("contact_name"):
            raise serializers.ValidationError({"contact_name": "اسم المسؤول مطلوب للمنشآت."})
        if role == Role.BUSINESS and not attrs.get("contact_phone"):
            raise serializers.ValidationError({"contact_phone": "هاتف المسؤول مطلوب للمنشآت."})
        if role not in (Role.WORKER, Role.BUSINESS):
            raise serializers.ValidationError(
                {"role": "التسجيل متاح للعمال والمنشآت فقط."}
            )
        from sms import codes
        from sms.models import CodePurpose
        token = attrs.get("phone_token") or ""
        if token:
            try:
                codes.check_token(token, attrs.get("phone"), CodePurpose.REGISTER)
            except codes.CodeError as exc:
                raise serializers.ValidationError({"phone_token": exc.detail})
        elif codes.verification_required():
            raise serializers.ValidationError({"phone_token": "أكّد رقم هاتفك برمز يصلك في رسالة نصية قبل التسجيل."})
        return attrs

    def create(self, validated_data):
        full_name = validated_data.pop("full_name", "")
        legal_name = validated_data.pop("legal_name", "")
        contact_name = validated_data.pop("contact_name", "")
        contact_phone = validated_data.pop("contact_phone", "")
        password = validated_data.pop("password")
        email = validated_data.pop("email", None) or None
        consent_version = validated_data.pop("consent_version")  # already validated; stored explicitly below
        phone_token = validated_data.pop("phone_token", "")

        user = User(**validated_data)
        user.email = email
        user.consent_version = consent_version
        user.accepted_at = timezone.now()
        if phone_token:  # used once, here (the view runs in one transaction)
            from sms import codes
            from sms.models import CodePurpose
            try:
                codes.check_token(phone_token, user.phone, CodePurpose.REGISTER, consume=True)
            except codes.CodeError as exc:
                raise serializers.ValidationError({"phone_token": exc.detail})
            user.phone_verified_at = timezone.now()
        user.set_password(password)
        user.save()

        if user.role == Role.WORKER:
            WorkerProfile.objects.create(user=user, full_name=full_name)
        elif user.role == Role.BUSINESS:
            BusinessProfile.objects.create(
                user=user,
                legal_name=legal_name,
                contact_name=contact_name,
                contact_phone=contact_phone,
            )
        return user


class UserSerializer(serializers.ModelSerializer):
    # The apps open the consent screen when true (the server answers 403 consent_required meanwhile).
    consent_required = serializers.SerializerMethodField()
    # The number was confirmed with a code sent by SMS.
    phone_verified = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "phone", "email", "role", "is_verified", "date_joined",
                  "consent_version", "accepted_at", "must_change_password", "consent_required", "phone_verified"]
        read_only_fields = ["id", "role", "is_verified", "date_joined",
                            "consent_version", "accepted_at", "must_change_password"]

    def get_consent_required(self, user):
        return consent_required(user)

    def get_phone_verified(self, user):
        return user.phone_verified_at is not None


class WorkerProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True, allow_null=True, default=None)
    is_verified = serializers.BooleanField(source="user.is_verified", read_only=True)

    class Meta:
        model = WorkerProfile
        fields = [
            "id", "phone", "email", "is_verified",
            "full_name", "location_city", "location_region",
            "skills", "experience_summary", "is_available",
        ]
        read_only_fields = ["id", "phone", "email", "is_verified"]


class AdminWorkerProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True, allow_null=True, default=None)
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    is_verified = serializers.BooleanField(source="user.is_verified", read_only=True)

    class Meta:
        model = WorkerProfile
        fields = [
            "id", "user_id", "phone", "email", "is_verified",
            "full_name", "location_city", "location_region",
            "skills", "experience_summary", "is_available",
        ]
        read_only_fields = fields


class BusinessProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True, allow_null=True, default=None)

    class Meta:
        model = BusinessProfile
        fields = [
            "id", "phone", "email",
            "legal_name", "trade_name", "registration_number",
            "location_address", "location_city",
            "contact_name", "contact_phone",
            "verification_status", "jawwal_pay_wallet",
        ]
        read_only_fields = ["id", "phone", "email", "verification_status"]

    def validate_jawwal_pay_wallet(self, value):
        value = (value or "").strip()
        if not value:
            return ""  # unlink
        from accounts.utils import normalize_phone
        try:
            return normalize_phone(value)
        except ValueError as e:
            raise serializers.ValidationError(f"رقم محفظة Jawwal Pay غير صالح: {e}")

    def update(self, instance, validated_data):
        old_wallet = instance.jawwal_pay_wallet
        instance = super().update(instance, validated_data)
        if instance.jawwal_pay_wallet != old_wallet:
            from audit.models import AuditEvent
            mask = lambda w: f"…{w[-4:]}" if w else ""  # noqa: E731
            AuditEvent.objects.create(
                actor=instance.user, action="business_wallet_changed", model_name="BusinessProfile",
                object_id=str(instance.pk), details={"from": mask(old_wallet), "to": mask(instance.jawwal_pay_wallet)},
            )
        return instance


class AdminBusinessProfileSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(source="user.phone", read_only=True)
    email = serializers.EmailField(source="user.email", read_only=True, allow_null=True, default=None)
    user_id = serializers.UUIDField(source="user.id", read_only=True)

    class Meta:
        model = BusinessProfile
        fields = [
            "id", "user_id", "phone", "email",
            "legal_name", "trade_name", "registration_number",
            "location_address", "location_city",
            "contact_name", "contact_phone",
            "verification_status", "verified_at", "suspension_reason",
            "category", "capacity", "public_name_consent", "support_wallet", "support_wallet_provider",
        ]
        # These change only through PATCH admin/businesses/<id>/programme-profile/ (audited; the wallet unlogged).
        read_only_fields = ["id", "user_id", "phone", "email", "category", "capacity", "public_name_consent",
                            "support_wallet", "support_wallet_provider"]
