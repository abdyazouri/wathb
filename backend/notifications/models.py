import uuid
from django.db import models
from django.conf import settings


class NotificationType(models.TextChoices):
    APPLICATION_ACCEPTED = "APPLICATION_ACCEPTED", "تم قبول الطلب"
    APPLICATION_REJECTED = "APPLICATION_REJECTED", "تم رفض الطلب"
    JOB_OFFER = "JOB_OFFER", "عرض عمل"
    ATTENDANCE_DISPUTED = "ATTENDANCE_DISPUTED", "اعتراض على الحضور"
    COMPLETION_CONFIRMED = "COMPLETION_CONFIRMED", "تأكيد إتمام العمل"
    COMPLETION_DISPUTED = "COMPLETION_DISPUTED", "اعتراض على إتمام العمل"
    WAGE_DUE = "WAGE_DUE", "أجر مستحق"
    PAYMENT_DECLARED = "PAYMENT_DECLARED", "إعلان دفع الأجر"
    PAYMENT_VERIFIED = "PAYMENT_VERIFIED", "تأكيد دفع الأجر"
    PAYMENT_REJECTED = "PAYMENT_REJECTED", "رفض إعلان الدفع"
    DISPUTE_STATUS_CHANGED = "DISPUTE_STATUS_CHANGED", "تغيّر حالة النزاع"
    FUNDING_APPROVED = "FUNDING_APPROVED", "اعتماد التمويل"
    FUNDING_REJECTED = "FUNDING_REJECTED", "رفض التمويل"
    JOB_CANCELLED = "JOB_CANCELLED", "إلغاء الوظيفة"
    ASSIGNMENT_CANCELLED = "ASSIGNMENT_CANCELLED", "إلغاء المهمة"
    ATTENDANCE_SUBMITTED = "ATTENDANCE_SUBMITTED", "تسجيل حضور"
    COMPLETION_SUBMITTED = "COMPLETION_SUBMITTED", "تسجيل إتمام العمل"
    WAGE_REMINDER_1D = "WAGE_REMINDER_1D", "تذكير بإقرار الأجر (يوم)"
    WAGE_REMINDER_3D = "WAGE_REMINDER_3D", "تذكير بإقرار الأجر (٣ أيام)"
    WAGE_UNPAID_1D = "WAGE_UNPAID_1D", "تذكير بدفع الأجر (يوم)"
    WAGE_UNPAID_3D = "WAGE_UNPAID_3D", "تذكير بدفع الأجر (٣ أيام)"
    ATTENDANCE_AUTO_CONFIRMED = "ATTENDANCE_AUTO_CONFIRMED", "تأكيد تلقائي للحضور"
    COMPLETION_AUTO_CONFIRMED = "COMPLETION_AUTO_CONFIRMED", "تأكيد تلقائي لإتمام العمل"
    JOB_CREATED_BY_ADMIN = "JOB_CREATED_BY_ADMIN", "وظيفة أضافها المشرف نيابة عنك"
    JOB_PUBLISHED_BY_ADMIN = "JOB_PUBLISHED_BY_ADMIN", "وظيفة نشرها المشرف نيابة عنك"
    ADMIN_ANNOUNCEMENT = "ADMIN_ANNOUNCEMENT", "إشعار من الإدارة"
    SUPPORT_PAYMENT_RECORDED = "SUPPORT_PAYMENT_RECORDED", "دفعة دعم من مؤسسة"
    FUND_WEEK_ACTIVATED = "FUND_WEEK_ACTIVATED", "تفعّل برنامج مدعوم"
    SUPPORTED_OPPORTUNITIES = "SUPPORTED_OPPORTUNITIES", "فرص عمل مدعومة"
    DAILY_SUPPORT_PAID = "DAILY_SUPPORT_PAID", "حصة دعم يومية"
    WORKER_ABSENCE = "WORKER_ABSENCE", "تسجيل غياب"
    SMS_ALERT = "SMS_ALERT", "تنبيه الرسائل النصية"
    PASSWORD_CHANGED = "PASSWORD_CHANGED", "تغيير كلمة المرور"
    DAILY_SUPPORT_NOT_RECEIVED = "DAILY_SUPPORT_NOT_RECEIVED", "منشأة لم تصلها حصة يومية"
    WAGE_WALLET_CHANGED = "WAGE_WALLET_CHANGED", "تغيير محفظة استلام الأجر"
    PAYEE_WALLET_CHANGED = "PAYEE_WALLET_CHANGED", "المشرف غيّر محفظة العامل لفرصة عمل"
    DAILY_SUPPORT_REMINDER = "DAILY_SUPPORT_REMINDER", "تذكير بتأكيد حصة دعم يومية"
    SUPPORT_PAYMENT_REMINDER = "SUPPORT_PAYMENT_REMINDER", "تذكير بتأكيد دفعة دعم من مؤسسة"
    WATHB_RETURN_DUE = "WATHB_RETURN_DUE", "موعد إعادة رصيد برنامج إلى المؤسسة"
    WATHB_KEPT_MONEY = "WATHB_KEPT_MONEY", "رصيد محجوز لبرنامج المؤسسة القادم"
    RESERVE_REQUEST = "RESERVE_REQUEST", "طلب حصة الأسبوع المدعوم"
    RESERVE_SEAT_FUNDED = "RESERVE_SEAT_FUNDED", "اكتمل تمويل المقعد"
    RESERVE_SEAT_LOST = "RESERVE_SEAT_LOST", "فات موعد التحويل"
    RESERVE_WEEK_NOT_RUNNING = "RESERVE_WEEK_NOT_RUNNING", "لم يجرِ الأسبوع المدعوم"
    RESERVE_TOPUP = "RESERVE_TOPUP", "وصل تحويلكم إلى الرصيد المحجوز"
    RESERVE_REFUND = "RESERVE_REFUND", "إعادة من الرصيد المحجوز"
    RESERVE_SHORT = "RESERVE_SHORT", "رصيد لا يكفي لدفع أجر"
    APPLICANT_DECIDED_BY_ADMIN = "APPLICANT_DECIDED_BY_ADMIN", "قرار مشرف وَثْب على متقدّم نيابة عنكم"
    WAGE_NOT_CREATED = "WAGE_NOT_CREATED", "تعذّر تسجيل أجر"


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    notification_type = models.CharField(max_length=50, choices=NotificationType.choices)
    title = models.CharField(max_length=200)
    body = models.TextField()
    related_model = models.CharField(max_length=100, blank=True)
    related_id = models.CharField(max_length=100, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.notification_type} → {self.recipient.email}"


WELCOME_TITLE = "أهلًا بك في وَثْب"
WELCOME_BODY = ("حسابك مسجّل، وسيوثّقه فريق وَثْب قبل أول فرصة عمل. نحن الآن في مرحلة استقطاب الدعم لأجور عمال اليومية، "
                "وقد لا ترى فرص عمل بعد. حين يكتمل التنسيق ننشر الفرص، ويصلك إشعار هنا في التطبيق. "
                "التسجيل مجاني، ولا نطلب منك أي مبلغ.")


class WelcomeMessage(models.Model):
    """One row (pk 1): the message a new worker finds in the bell (notifications.welcome)."""
    enabled = models.BooleanField(default=True)
    title = models.CharField(max_length=80, default=WELCOME_TITLE)
    body = models.CharField(max_length=500, default=WELCOME_BODY)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")


class DevicePlatform(models.TextChoices):
    ANDROID = "ANDROID", "أندرويد"
    IOS = "IOS", "آيفون"


class DeviceToken(models.Model):
    """A push token (Firebase Cloud Messaging) of one signed-in device. Removed on sign-out,
    on account deletion, and when Firebase reports it no longer valid."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="device_tokens")
    token = models.CharField(max_length=512, unique=True)
    platform = models.CharField(max_length=10, choices=DevicePlatform.choices, default=DevicePlatform.ANDROID)
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.platform} device of user {self.user_id}"
