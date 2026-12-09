"""GET /hooks/hotsms/dlr/ — HotSMS's delivery reports, one GET per report:

    ?key=<HOTSMS_DLR_KEY>&rid={request_id}&mid={message_id}&to={mobile}&st={status_code}&s={status}&t={dlr_time}

HotSMS does not sign its requests, so the key in the URL is the only guard (compared in constant time; 403 when
missing or wrong). The report is stored once, matched to its message by request_id (and mobile), and answered 200
at once: no outbound call here. An unknown request_id (the portal's test report) is stored unmatched. A final
delivery status is never overwritten by UNKNOWN. The key and the query string are never logged.
"""
import hmac
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.http import require_GET

from sms.models import FINAL_DELIVERY, DeliveryStatus, SmsDeliveryReport, SmsMessage

logger = logging.getLogger(__name__)

BY_CODE = {"2": DeliveryStatus.DELIVERED, "5": DeliveryStatus.UNDELIVERED, "3": DeliveryStatus.EXPIRED,
           "8": DeliveryStatus.REJECTED}
BY_STATUS = {"DELIVRD": DeliveryStatus.DELIVERED, "UNDELIV": DeliveryStatus.UNDELIVERED,
             "EXPIRED": DeliveryStatus.EXPIRED, "REJECTD": DeliveryStatus.REJECTED,
             "UNKNOWN": DeliveryStatus.UNKNOWN}


def delivery_status(status_code, status):
    return BY_CODE.get(status_code) or BY_STATUS.get(status.upper()) or DeliveryStatus.UNKNOWN


def _key_ok(given):
    expected = settings.HOTSMS_DLR_KEY
    return bool(expected) and bool(given) and hmac.compare_digest(given.encode(), expected.encode())


def _match(request_id, mobile):
    from sms.outbox import wathb_phone
    if not request_id:
        return None
    candidates = SmsMessage.objects.filter(request_id=request_id)
    phone = wathb_phone(mobile)
    if phone:
        candidates = candidates.filter(phone=phone)
    found = list(candidates[:2])
    return found[0] if len(found) == 1 else None


@require_GET
def hotsms_dlr(request):
    q = request.GET
    if not _key_ok(q.get("key", "")):
        return HttpResponseForbidden("forbidden")
    values = {"request_id": q.get("rid", "")[:64], "mobile": q.get("to", "")[:20],
              "status_code": q.get("st", "")[:8], "dlr_time": q.get("t", "")[:40]}
    status = q.get("s", "")[:16]
    try:
        with transaction.atomic():
            report, created = SmsDeliveryReport.objects.get_or_create(
                **values, defaults={"mid": q.get("mid", "")[:64], "status": status})
    except IntegrityError:  # the same report at the same moment
        return HttpResponse("ok")
    if not created:
        return HttpResponse("ok")
    message = _match(values["request_id"], values["mobile"])
    if message is None:
        logger.info("HotSMS report %s: unmatched", report.pk)
        return HttpResponse("ok")
    report.message = message
    report.save(update_fields=["message"])
    new = delivery_status(values["status_code"], status)
    if new == DeliveryStatus.UNKNOWN and message.delivery_status in FINAL_DELIVERY:
        logger.info("HotSMS report %s: SMS %s stays %s", report.pk, message.pk, message.delivery_status)
        return HttpResponse("ok")
    SmsMessage.objects.filter(pk=message.pk).update(
        delivery_status=new, delivery_reported_at=timezone.now(), dlr_time=values["dlr_time"],
        updated_at=timezone.now())
    logger.info("HotSMS report %s: SMS %s %s", report.pk, message.pk, new)
    return HttpResponse("ok")
