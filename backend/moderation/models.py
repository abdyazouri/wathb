"""Reports and blocks (Google Play User Generated Content policy).

A worker reports a work opportunity or blocks its business; a business reports an applicant and may
block him in the same step (never on its own, so blocking cannot become a hidden preference list).
A block works both ways (moderation/blocking.py) and never touches work already agreed.
Reports and blocks by test accounts are test data too (is_test).
"""
import uuid

from django.conf import settings
from django.db import models


class ReportReason(models.TextChoices):
    OFFENSIVE = "OFFENSIVE", "محتوى مسيء أو غير لائق"
    FAKE_OR_SCAM = "FAKE_OR_SCAM", "فرصة وهمية أو احتيال"
    TERMS_MISMATCH = "TERMS_MISMATCH", "شروط أو أجر يخالف ما اتُّفق عليه"
    HARASSMENT = "HARASSMENT", "تحرّش أو سلوك مسيء"
    OTHER = "OTHER", "أخرى"


class ReportTarget(models.TextChoices):
    JOB = "JOB", "فرصة عمل"
    WORKER = "WORKER", "عامل"


class ReportStatus(models.TextChoices):
    OPEN = "OPEN", "مفتوح"
    DISMISSED = "DISMISSED", "رُفض البلاغ"
    ACTIONED = "ACTIONED", "اتُّخذ إجراء"


class ReportAction(models.TextChoices):
    DISMISS = "dismiss", "رفض البلاغ"
    CANCEL_JOB = "cancel_job", "إلغاء فرصة العمل"
    SUSPEND_BUSINESS = "suspend_business", "إيقاف المنشأة"
    DEACTIVATE_WORKER = "deactivate_worker", "إيقاف العامل"


NOTE_MAX_LENGTH = 500


class Report(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    reporter = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reports_made")
    target_type = models.CharField(max_length=10, choices=ReportTarget.choices)
    # The reported user: the business's user for an opportunity, the applicant for a worker report.
    target_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="reports_received")
    # The opportunity reported, or the one the reported worker applied to.
    job = models.ForeignKey("jobs.JobListing", on_delete=models.PROTECT, related_name="reports")
    reason = models.CharField(max_length=20, choices=ReportReason.choices)
    note = models.TextField(blank=True, max_length=NOTE_MAX_LENGTH)
    blocked = models.BooleanField(default=False)  # the business also chose «لا أريد طلبات من هذا العامل»
    is_test = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=ReportStatus.choices, default=ReportStatus.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name="reports_resolved")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_action = models.CharField(max_length=20, choices=ReportAction.choices, blank=True)
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]


class Block(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    blocker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_made")
    blocked = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="blocks_received")
    report = models.ForeignKey(Report, on_delete=models.SET_NULL, null=True, blank=True, related_name="blocks")
    is_test = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block_pair")]
