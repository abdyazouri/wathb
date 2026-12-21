"""SMS through HotSMS (sms.outbox, sms.hotsms), and the phone codes Wathb sends with it (sms.codes).

SmsMessage: every SMS Wathb sends, written QUEUED by sms.queue() (idempotent on its dedupe key) and sent by the
background run. One request per recipient, so a HotSMS request_id maps to one message. SmsDeliveryReport: every
delivery report HotSMS calls back with, stored once. SmsAccount: the last reading of the credits and the webhook
state (at most every six hours), and the day of the last alert of each kind.
"""
from django.conf import settings
from django.db import models
from django.utils import timezone


class SmsPurpose(models.TextChoices):
    TEST = "TEST", "رسالة تجريبية"
    WAGE_REMINDER_WORKER = "WAGE_REMINDER_WORKER", "تذكير العامل بتأكيد أجره"
    WAGE_REMINDER_BUSINESS = "WAGE_REMINDER_BUSINESS", "تذكير المنشأة بتسجيل الدفع"
    PHONE_CODE = "PHONE_CODE", "رمز التحقق"
    SUPPORT_REMINDER_BUSINESS = "SUPPORT_REMINDER_BUSINESS", "تذكير المنشأة بتأكيد دفعة الدعم"


class SmsState(models.TextChoices):
    QUEUED = "QUEUED", "في الانتظار"
    SENT = "SENT", "أُرسلت"
    FAILED = "FAILED", "تعذّر الإرسال"
    FILTERED = "FILTERED", "حجبها المزوّد"
    UNKNOWN = "UNKNOWN", "غير مؤكدة"
    SKIPPED_TEST = "SKIPPED_TEST", "لم تُرسل: حساب اختبار"


class DeliveryStatus(models.TextChoices):
    DELIVERED = "DELIVERED", "وصلت"
    UNDELIVERED = "UNDELIVERED", "لم تصل"
    EXPIRED = "EXPIRED", "انتهت مهلتها"
    REJECTED = "REJECTED", "رفضتها الشبكة"
    UNKNOWN = "UNKNOWN", "غير معروف"


FINAL_DELIVERY = (DeliveryStatus.DELIVERED, DeliveryStatus.UNDELIVERED, DeliveryStatus.EXPIRED,
                  DeliveryStatus.REJECTED)
FAILED_DELIVERY = (DeliveryStatus.UNDELIVERED, DeliveryStatus.EXPIRED, DeliveryStatus.REJECTED)


class SmsMessage(models.Model):
    phone = models.CharField(max_length=20, help_text="E.164 (+970…); sent without the plus.")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="sms_messages")
    purpose = models.CharField(max_length=30, choices=SmsPurpose.choices)
    body = models.TextField()
    dedupe_key = models.CharField(max_length=120, unique=True)
    state = models.CharField(max_length=16, choices=SmsState.choices, default=SmsState.QUEUED, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    claimed_at = models.DateTimeField(null=True, blank=True, help_text="Set while a request is in flight.")
    last_error = models.CharField(max_length=200, blank=True, help_text="Short, in Arabic: never the body or phone.")
    # HotSMS's answer, as given
    provider_http_status = models.PositiveSmallIntegerField(null=True, blank=True, help_text="HotSMS's HTTP status.")
    provider_code = models.IntegerField(null=True, blank=True)
    provider_message = models.CharField(max_length=200, blank=True)
    request_id = models.CharField(max_length=32, blank=True, db_index=True)
    sms_refs = models.JSONField(default=list, blank=True)
    total_cost = models.CharField(max_length=20, blank=True)
    segments = models.PositiveSmallIntegerField(null=True, blank=True)
    filter_flag = models.CharField(max_length=20, blank=True)
    filtered = models.CharField(max_length=20, blank=True)
    # the delivery report (empty until one arrives)
    delivery_status = models.CharField(max_length=12, choices=DeliveryStatus.choices, blank=True)
    delivery_reported_at = models.DateTimeField(null=True, blank=True)
    dlr_time = models.CharField(max_length=40, blank=True, help_text="HotSMS's {dlr_time}, as given.")
    resend_of = models.ForeignKey("self", on_delete=models.SET_NULL, null=True, blank=True, related_name="resends",
                                  help_text="The FAILED or UNKNOWN message the admin sent again.")
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class SmsDeliveryReport(models.Model):
    """One row per report HotSMS sends (raw values); a repeated report is stored once."""
    request_id = models.CharField(max_length=64, blank=True)
    mid = models.CharField(max_length=64, blank=True, help_text="HotSMS's {message_id}.")
    mobile = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=16, blank=True)
    status_code = models.CharField(max_length=8, blank=True)
    dlr_time = models.CharField(max_length=40, blank=True)
    received_at = models.DateTimeField(auto_now_add=True)
    message = models.ForeignKey(SmsMessage, on_delete=models.SET_NULL, null=True, blank=True, related_name="reports")

    class Meta:
        ordering = ["-received_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["request_id", "mobile", "status_code", "dlr_time"],
                                               name="sms_report_once")]


class SmsAccount(models.Model):
    """A single row (pk=1): the last reading of the HotSMS account, and when each alert was last sent."""
    checked_at = models.DateTimeField(null=True, blank=True)
    credits = models.CharField(max_length=30, blank=True, help_text="data.credits, as given.")
    webhook_state = models.CharField(max_length=20, blank=True)
    check_error = models.CharField(max_length=200, blank=True)
    low_credit_alerted_on = models.DateField(null=True, blank=True)
    webhook_alerted_on = models.DateField(null=True, blank=True)
    otp_cap_alerted_on = models.DateField(null=True, blank=True)
    # «IP not allowed» (HotSMS 1402): the outbound IP last reported to the admins, and when.
    ip_alerted_at = models.DateTimeField(null=True, blank=True)
    ip_alerted = models.CharField(max_length=45, blank=True, default="")

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]


class CodePurpose(models.TextChoices):
    REGISTER = "REGISTER", "التسجيل"
    RESET_PASSWORD = "RESET_PASSWORD", "استعادة كلمة المرور"
    VERIFY_PHONE = "VERIFY_PHONE", "تأكيد الرقم"
    WAGE_WALLET = "WAGE_WALLET", "تغيير محفظة الأجر"
    ADMIN_WEB = "ADMIN_WEB", "الدخول إلى لوحة الإدارة"


class PhoneCode(models.Model):
    """A six-digit code Wathb sent by SMS (sms.codes). Only a salted HMAC of code, phone and purpose is kept. A new
    code for the same phone and purpose cancels the older unused ones. The phone_token given after a right code
    is single use (token_used_at)."""
    phone = models.CharField(max_length=20, db_index=True)
    purpose = models.CharField(max_length=20, choices=CodePurpose.choices)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
                             related_name="phone_codes")
    code_hash = models.CharField(max_length=128)
    expires_at = models.DateTimeField()
    wrong_attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True, help_text="When the right code was entered.")
    cancelled_at = models.DateTimeField(null=True, blank=True, help_text="A newer code replaced it.")
    token_used_at = models.DateTimeField(null=True, blank=True)
    silent = models.BooleanField(default=False, help_text="A reset code for a number that gets no SMS (sms.codes).")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    sms = models.ForeignKey(SmsMessage, on_delete=models.SET_NULL, null=True, blank=True, related_name="phone_codes")

    class Meta:
        ordering = ["-created_at", "-pk"]
