import uuid
import os
from django.db import models
from django.conf import settings
from jobs.models import Currency, PaymentMethod  # noqa: F401 — re-exported for wages domain


class WageObligationStatus(models.TextChoices):
    PENDING = "PENDING", "قيد الانتظار"
    DUE = "DUE", "مستحق"
    DECLARED = "DECLARED", "تم الإعلان عن الدفع"
    AWAITING_ACK = "AWAITING_ACK", "بانتظار إقرار العامل"
    UNDER_REVIEW = "UNDER_REVIEW", "قيد المراجعة"
    DISPUTED = "DISPUTED", "متنازَع عليه"
    VERIFIED_PAID = "VERIFIED_PAID", "مدفوع ومؤكَّد"
    REJECTED = "REJECTED", "رُفض إعلان الدفع"
    CANCELLED = "CANCELLED", "ملغى"


class PaymentDeclarationStatus(models.TextChoices):
    SUBMITTED = "SUBMITTED", "بانتظار إقرار العامل"
    ACKNOWLEDGED = "ACKNOWLEDGED", "أقرّ به العامل"
    DISPUTED = "DISPUTED", "اعترض عليه العامل"
    VERIFIED = "VERIFIED", "تحقّق منه المشرف"
    REJECTED = "REJECTED", "رفضه المشرف"


class ProofLevel(models.TextChoices):
    """How a VERIFIED_PAID wage was proven paid. Set by the server when the wage reaches VERIFIED_PAID,
    empty before. Only WORKER_ACK makes a «verified day» for an institution programme."""
    WORKER_ACK = "WORKER_ACK", "أقرّ العامل بنفسه"
    ADMIN_PHONE = "ADMIN_PHONE", "تأكيد المشرف باتصال هاتفي"
    DISPUTE_RESOLVED = "DISPUTE_RESOLVED", "حُسم اعتراض"
    PROVIDER_CONFIRMED = "PROVIDER_CONFIRMED", "تحويل أكّده المزوّد ولم يعترض العامل خلال ٢٤ ساعة"
    UNKNOWN = "UNKNOWN", "غير معروف (أجر قديم)"


class WageObligation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.OneToOneField(
        "assignments.Assignment",
        on_delete=models.PROTECT,
        related_name="wage_obligation",
    )
    amount = models.PositiveBigIntegerField(help_text="Amount in minor currency units")
    currency = models.CharField(max_length=3, choices=Currency.choices)
    due_date = models.DateField()
    status = models.CharField(
        max_length=20,
        choices=WageObligationStatus.choices,
        default=WageObligationStatus.PENDING,
    )
    proof_level = models.CharField(max_length=20, choices=ProofLevel.choices, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def mark_verified_paid(self, proof_level):
        """The only way a wage becomes VERIFIED_PAID: the status and how it was proven, saved together."""
        self.status = WageObligationStatus.VERIFIED_PAID
        self.proof_level = proof_level
        self.save(update_fields=["status", "proof_level", "updated_at"])

    def __str__(self):
        return f"Wage {self.amount} {self.currency} — {self.assignment} ({self.status})"


def _evidence_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"evidence/{instance.declaration.id}/{uuid.uuid4()}{ext}"


class PaymentDeclaration(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wage_obligation = models.ForeignKey(
        WageObligation,
        on_delete=models.PROTECT,
        related_name="declarations",
    )
    declared_amount = models.PositiveBigIntegerField(help_text="Amount in minor currency units")
    currency = models.CharField(max_length=3, choices=Currency.choices)
    payment_date = models.DateField()
    payment_method = models.CharField(max_length=30, choices=PaymentMethod.choices)
    transaction_reference = models.CharField(max_length=200, blank=True)
    # The wallet the business says it paid: the assignment's frozen wage wallet (empty on older rows).
    payee_wallet = models.CharField(max_length=20, blank=True, default="", db_default="")
    # True when the payment provider itself confirmed the transfer (automatic mode).
    # Only these are acknowledged automatically after 24 hours; manual declarations
    # keep the worker's acknowledgement as the proof.
    provider_confirmed = models.BooleanField(default=False)
    declared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payment_declarations",
    )
    declared_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=PaymentDeclarationStatus.choices,
        default=PaymentDeclarationStatus.SUBMITTED,
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reviewed_declarations",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-declared_at"]

    def __str__(self):
        return f"Declaration {self.declared_amount} {self.currency} by {self.declared_by.email} ({self.status})"


class PaymentEvidence(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    declaration = models.ForeignKey(PaymentDeclaration, on_delete=models.PROTECT, related_name="evidence_files")
    file = models.FileField(upload_to=_evidence_upload_path)
    original_filename = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    file_size = models.PositiveBigIntegerField()
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_evidence",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Evidence: {self.original_filename} for {self.declaration}"


class PaymentAttemptStatus(models.TextChoices):
    INITIATED = "INITIATED", "بانتظار الرمز"
    SUCCEEDED = "SUCCEEDED", "تم التحويل"
    FAILED = "FAILED", "فشل"
    UNKNOWN = "UNKNOWN", "قيد التحقق"


OPEN_ATTEMPT_STATUSES = (PaymentAttemptStatus.INITIATED, PaymentAttemptStatus.UNKNOWN)


class PaymentAttempt(models.Model):
    """One automatic transfer attempt (automatic mode). The one-time code is never stored."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wage_obligation = models.ForeignKey(WageObligation, on_delete=models.PROTECT, related_name="payment_attempts")
    provider = models.CharField(max_length=30)
    idempotency_key = models.CharField(max_length=100, unique=True)
    amount = models.PositiveBigIntegerField(help_text="Integer agorot, from the agreed terms")
    currency = models.CharField(max_length=3, choices=Currency.choices)
    payer_wallet = models.CharField(max_length=20)
    payee_wallet = models.CharField(max_length=20)
    initiated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="payment_attempts")
    status = models.CharField(max_length=20, choices=PaymentAttemptStatus.choices, default=PaymentAttemptStatus.INITIATED)
    provider_reference = models.CharField(max_length=200, blank=True)
    failure_code = models.CharField(max_length=50, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    code_sent_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # At most one attempt in flight per wage …
            models.UniqueConstraint(
                fields=["wage_obligation"],
                condition=models.Q(status__in=["INITIATED", "UNKNOWN"]),
                name="one_open_payment_attempt_per_wage",
            ),
            # … and a wage is never transferred twice by the provider.
            models.UniqueConstraint(
                fields=["wage_obligation"],
                condition=models.Q(status="SUCCEEDED"),
                name="one_successful_payment_per_wage",
            ),
        ]
