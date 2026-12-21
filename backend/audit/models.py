import uuid
from django.db import models
from django.conf import settings


class AuditEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=100)
    model_name = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100)
    details = models.JSONField(default=dict)
    timestamp = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        verbose_name = "Audit Event"
        verbose_name_plural = "Audit Events"

    def save(self, *args, **kwargs):
        if self.pk and AuditEvent.objects.filter(pk=self.pk).exists():
            raise ValueError("AuditEvent records are immutable and cannot be modified.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("AuditEvent records cannot be deleted.")

    def __str__(self):
        return f"{self.action} on {self.model_name}/{self.object_id}"


class ClientError(models.Model):
    """An answer an app could not read, reported by the app itself (POST /api/v1/app/errors/): the short code the user
    sees, the endpoint and key path, the platform and app version. No personal data (no user, no IP, IDs in the
    endpoint replaced). The same code from the same version within an hour counts on one row. Deleted after 30 days
    (yawmiyati.cycle)."""

    code = models.CharField(max_length=12, db_index=True)
    path = models.CharField(max_length=500)
    endpoint = models.CharField(max_length=200)
    platform = models.CharField(max_length=10)
    app_version = models.CharField(max_length=30)
    count = models.PositiveIntegerField(default=1)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-last_seen"]


class SchedulerHeartbeat(models.Model):
    """One row per trigger of the cycle (yawmiyati.cycle: "run_cycle" scheduled, "app_config" on demand), written at the
    start and the end of every run, whether or not it did anything, so a cycle that stopped shows within about half an
    hour (the admin web panel's overview)."""

    name = models.CharField(max_length=40, unique=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True, help_text="Empty while a run is under way or if it died.")
    steps_failed = models.PositiveSmallIntegerField(default=0, help_text="Steps of the last finished run that failed.")

    def __str__(self):
        return f"{self.name} {self.started_at:%Y-%m-%d %H:%M}"
