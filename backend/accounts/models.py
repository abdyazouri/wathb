import uuid
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models


class Role(models.TextChoices):
    WORKER = "WORKER", "عامل"
    BUSINESS = "BUSINESS", "منشأة"
    FUNDER = "FUNDER", "جهة مموِّلة"
    ADMIN = "ADMIN", "مشرف"
    # Read-only web dashboard (observers app); never signs in to the mobile apps.
    OBSERVER = "OBSERVER", "مراقب"
    # «حساب المؤسسة» on the web (programmes app, /org/); never signs in to the mobile apps.
    INSTITUTION = "INSTITUTION", "مؤسسة"


# Web-only accounts: the mobile apps and the API refuse them.
WEB_ONLY_ROLES = (Role.OBSERVER, Role.INSTITUTION)


class UserManager(BaseUserManager):
    def create_user(self, phone, password=None, **extra_fields):
        from accounts.utils import normalize_phone
        if not phone:
            raise ValueError("رقم الهاتف مطلوب.")
        try:
            phone = normalize_phone(phone)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        user = self.model(phone=phone, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, phone, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Role.ADMIN)
        extra_fields.setdefault("is_verified", True)
        return self.create_user(phone, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone = models.CharField(max_length=20, unique=True)
    email = models.EmailField(unique=True, null=True, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices)
    is_verified = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(auto_now_add=True)
    consent_version = models.IntegerField(null=True, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    # Set when an admin gives a temporary password; the API refuses everything except choosing
    # a new one until the user does (accounts.authentication).
    must_change_password = models.BooleanField(default=False)
    # Set when the user entered a code sent by SMS to this number (sms.codes); cleared when the number changes.
    phone_verified_at = models.DateTimeField(null=True, blank=True)
    # Raised by accounts.passwords.end_sessions; app tokens carry it (accounts.sessions.SESSION_CLAIM) and one with
    # an older value is refused at once (accounts.authentication), not only when its 15 minutes run out.
    session_version = models.PositiveIntegerField(default=0, db_default=0)

    USERNAME_FIELD = "phone"
    REQUIRED_FIELDS = ["role"]

    objects = UserManager()

    class Meta:
        verbose_name = "User"
        verbose_name_plural = "Users"

    def __str__(self):
        return f"{self.phone} ({self.role})"

    def set_password(self, raw_password):
        """Saved with its digits as 0-9, so ٢٠٢٧, ۲۰۲۷ and 2027 are the same password. None: unusable."""
        from accounts.utils import latin_digits
        super().set_password(None if raw_password is None else latin_digits(raw_password))

    def check_password(self, raw_password):
        """Every check (app, /ops/, /org/, /observer/, the wage wallet…): the password with its digits as 0-9, then
        as typed, then with Arabic-Indic digits (accounts.utils.password_forms), since a password saved before
        set_password read digits as 0-9 may hold either. An older form that matches is not saved again."""
        from django.contrib.auth.hashers import check_password
        from accounts.utils import password_forms
        if raw_password is None:
            return super().check_password(raw_password)
        first, *older = password_forms(str(raw_password))
        return super().check_password(first) or any(check_password(form, self.password) for form in older)


class VerificationStatus(models.TextChoices):
    PENDING = "PENDING", "قيد المراجعة"
    APPROVED = "APPROVED", "موثَّقة"
    REJECTED = "REJECTED", "مرفوضة"
    SUSPENDED = "SUSPENDED", "موقوفة"


class WalletProvider(models.TextChoices):
    """Where a worker receives wages: each takes a Palestinian mobile number (the same values as
    jobs.PaymentMethod). The names the apps show are accounts.wage_wallet.APP_NAMES."""
    JAWWAL_PAY = "JAWWAL_PAY", "جوال باي"
    PALPAY = "PALPAY", "بال باي"
    BANK_OF_PALESTINE = "BANK_OF_PALESTINE", "بنك فلسطين"


class WorkerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="worker_profile")
    # Test data (e.g. the Google Play review worker): see accounts/test_data.py.
    is_test = models.BooleanField(default=False)
    full_name = models.CharField(max_length=200)
    location_city = models.CharField(max_length=100, blank=True)
    location_region = models.CharField(max_length=100, blank=True)
    skills = models.TextField(blank=True)
    experience_summary = models.TextField(blank=True)
    national_id_hash = models.CharField(max_length=64, blank=True)
    is_available = models.BooleanField(default=True)
    # «محفظة استلام الأجر» (accounts.wage_wallet): the provider and an E.164 mobile number; an empty wage_wallet is
    # the registered phone. Frozen on each assignment when the worker accepts it. Changed only behind
    # WAGE_WALLET_CHOICE_ENABLED, with an SMS code to the registered number (or the password when codes are off).
    wage_wallet_provider = models.CharField(max_length=30, choices=WalletProvider.choices,
                                            default=WalletProvider.JAWWAL_PAY, db_default=WalletProvider.JAWWAL_PAY)
    wage_wallet = models.CharField(max_length=20, blank=True, default="", db_default="",
                                   help_text="E.164; empty: the registered phone.")

    def set_national_id(self, raw_id: str) -> None:
        from accounts.utils import hash_national_id
        self.national_id_hash = hash_national_id(raw_id)

    def __str__(self):
        return f"Worker: {self.full_name}"


class HostKind(models.TextChoices):
    """What kind of body a business is, as a host of placements (docs/PLACEMENTS.md, section 6). Set by the Wathb
    admin when verifying the account; shown in the institution portal; changes no permission."""
    PRIVATE_BUSINESS = "PRIVATE_BUSINESS", "منشأة خاصة"
    COMPANY = "COMPANY", "شركة"
    PROFESSIONAL_OFFICE = "PROFESSIONAL_OFFICE", "مكتب مهني"
    ASSOCIATION = "ASSOCIATION", "جمعية"
    MUNICIPALITY = "MUNICIPALITY", "بلدية"
    PUBLIC_BODY = "PUBLIC_BODY", "جهة حكومية"
    OTHER = "OTHER", "أخرى"


class BusinessProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="business_profile")
    # Test data (e.g. the Google Play review business): see accounts/test_data.py.
    is_test = models.BooleanField(default=False)
    legal_name = models.CharField(max_length=300)
    trade_name = models.CharField(max_length=300, blank=True)
    registration_number = models.CharField(max_length=100, blank=True)
    location_address = models.TextField(blank=True)
    location_city = models.CharField(max_length=100, blank=True)
    contact_name = models.CharField(max_length=200)
    contact_phone = models.CharField(max_length=30)
    verification_status = models.CharField(
        max_length=20,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
    )
    verified_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="verified_businesses",
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.TextField(blank=True)
    # The business's Jawwal Pay wallet (E.164). Needed for automatic transfers.
    jawwal_pay_wallet = models.CharField(max_length=20, blank=True)
    # For institution programmes; only the admin sets them (admin programme-profile endpoint).
    category = models.CharField(max_length=20, blank=True, help_text="A JobCategory value.")
    capacity = models.PositiveIntegerField(null=True, blank=True, help_text="Wathb workers per day.")
    # The kind of host (placements, docs/PLACEMENTS.md section 6). Every row before it was added is PRIVATE_BUSINESS.
    host_kind = models.CharField(max_length=20, choices=HostKind.choices, default=HostKind.PRIVATE_BUSINESS,
                                 db_default=HostKind.PRIVATE_BUSINESS)
    # The donor portal shows the business's name only with this (set by the admin); otherwise «Construction
    # business 2».
    public_name_consent = models.BooleanField(default=False)
    # Where the Wathb Fund pays the business owner its daily support share (admin only; never shown to donors or
    # institutions, never in reports or logs).
    support_wallet = models.CharField(max_length=30, blank=True)
    support_wallet_provider = models.CharField(max_length=30, blank=True)

    def __str__(self):
        return f"Business: {self.legal_name}"
