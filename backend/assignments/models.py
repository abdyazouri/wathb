import uuid
from django.db import models
from django.conf import settings


class AssignmentStatus(models.TextChoices):
    OFFERED = "OFFERED", "معروضة"
    ACCEPTED = "ACCEPTED", "مقبولة"
    DECLINED = "DECLINED", "مرفوضة"
    ACTIVE = "ACTIVE", "نشطة"
    COMPLETED = "COMPLETED", "مكتملة"
    CANCELLED = "CANCELLED", "ملغاة"


class AttendanceStatus(models.TextChoices):
    SUBMITTED = "SUBMITTED", "بانتظار التأكيد"
    CONFIRMED = "CONFIRMED", "مؤكَّد"
    DISPUTED = "DISPUTED", "معترَض عليه"
    CANCELLED = "CANCELLED", "ملغى"


class CompletionStatus(models.TextChoices):
    SUBMITTED = "SUBMITTED", "بانتظار التأكيد"
    CONFIRMED = "CONFIRMED", "مؤكَّد"
    DISPUTED = "DISPUTED", "معترَض عليه"


class Assignment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    job = models.ForeignKey("jobs.JobListing", on_delete=models.PROTECT, related_name="assignments")
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    application = models.OneToOneField(
        "jobs.JobApplication",
        on_delete=models.PROTECT,
        related_name="assignment",
    )
    terms_snapshot = models.JSONField(help_text="Immutable snapshot of job terms at acceptance time")
    # The worker's wage wallet when they accepted (accounts.wage_wallet.frozen). Empty on older rows: the worker's
    # registered phone at Jawwal Pay, as before.
    payee_wallet = models.CharField(max_length=20, blank=True, default="", db_default="")
    payee_wallet_provider = models.CharField(max_length=30, blank=True, default="", db_default="")
    status = models.CharField(
        max_length=20,
        choices=AssignmentStatus.choices,
        default=AssignmentStatus.OFFERED,
    )
    offered_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True)

    class Meta:
        unique_together = [("job", "worker")]
        ordering = ["-offered_at"]

    def __str__(self):
        return f"Assignment: {self.worker.email} — {self.job.title} ({self.status})"


class AttendanceRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.ForeignKey(Assignment, on_delete=models.PROTECT, related_name="attendance_records")
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_attendance",
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    work_date = models.DateField()
    check_in_time = models.TimeField(null=True, blank=True)
    check_out_time = models.TimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=AttendanceStatus.choices,
        default=AttendanceStatus.SUBMITTED,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="confirmed_attendance",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"Attendance: {self.assignment} on {self.work_date} ({self.status})"


class CompletionRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    assignment = models.OneToOneField(
        Assignment,
        on_delete=models.PROTECT,
        related_name="completion_record",
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_completions",
    )
    submitted_at = models.DateTimeField(auto_now_add=True)
    hours_worked = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    status = models.CharField(
        max_length=20,
        choices=CompletionStatus.choices,
        default=CompletionStatus.SUBMITTED,
    )
    confirmed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="confirmed_completions",
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"Completion: {self.assignment} ({self.status})"
