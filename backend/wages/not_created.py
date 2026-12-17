"""A confirmed day whose wage (or its reserved-day payout) could not be created.

assignments.views._create_wage_obligation raises WageNotCreated: the confirmation rolls back with it and is retried
(the scheduled cycle, the next screen load, or the user's next press). The admins are told after the rollback, by
whoever catches it outside the transaction (yawmiyati.lazy.run_item, yawmiyati.exception_handler), at most once a day
per task, so a retried failure never floods them."""
import datetime
import logging

from django.utils import timezone

logger = logging.getLogger(__name__)

DETAIL = "تعذّر تسجيل الأجر الآن، فلم يُؤكَّد إتمام العمل. أُبلغ مشرفو وَثْب، وأعد المحاولة بعد قليل."


class WageNotCreated(Exception):
    error_code = "wage_not_created"

    def __init__(self, assignment, cause):
        super().__init__(f"Wage not created for assignment {assignment.pk}: {cause!r}")
        self.assignment_id = assignment.pk
        self.title = assignment.job.title
        self.work_date = assignment.job.work_date

    def after_rollback(self):
        """Tells the admins (its own writes: call it outside the rolled-back transaction)."""
        from accounts.models import Role, User
        from notifications.models import Notification, NotificationType
        from programmes.views import Fmt
        since = timezone.now() - datetime.timedelta(hours=24)
        if Notification.objects.filter(notification_type=NotificationType.WAGE_NOT_CREATED,
                                       related_id=str(self.assignment_id), created_at__gte=since).exists():
            return
        for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
            Notification.objects.create(
                recipient=admin, notification_type=NotificationType.WAGE_NOT_CREATED, title="تعذّر تسجيل أجر",
                body=(f"لم يُسجَّل أجر «{self.title}» ليوم {Fmt('ar').date(self.work_date)} بسبب خطأ في الخادم، "
                      "فبقي الإتمام دون تأكيد ويُعاد تلقائيًا. راجع سجل الخادم."),
                related_model="Assignment", related_id=str(self.assignment_id))


def tell_admins(exc):
    hook = getattr(exc, "after_rollback", None)
    if hook is None:
        return
    try:
        hook()
    except Exception:  # noqa: BLE001: the alert must never hide the failure it reports
        logger.exception("Telling the admins about %s failed", exc)
