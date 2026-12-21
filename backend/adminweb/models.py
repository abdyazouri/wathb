from django.conf import settings
from django.db import models


class AdminTotp(models.Model):
    """An admin's authenticator (TOTP, RFC 6238: 30-second step, 6 digits, SHA-1) for the admin web panel's sign-in
    (adminweb.totp). Unconfirmed while enrolling; a code counts only once (last_counter), so it cannot be replayed."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_totp")
    secret = models.CharField(max_length=64, help_text="Base32. Never logged or shown again after enrolment.")
    confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_counter = models.BigIntegerField(null=True, blank=True, help_text="The time-step of the last code accepted.")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"TOTP {self.user_id} {'confirmed' if self.confirmed else 'enrolling'}"


class AdminRecoveryCode(models.Model):
    """A single-use recovery code for the admin web panel's TOTP step, kept only as a keyed hash (adminweb.totp)."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="admin_recovery_codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["user", "used_at"])]
