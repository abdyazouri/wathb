"""The business's daily support from the Wathb fund in «دفعات الدعم» (/api/v1/programmes/daily-support/), next to the
institutions' weekly support payments (programmes.api). Only the business's own days; the transfer reference is
masked except its last four characters."""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsBusiness
from fund import daily
from fund.models import DailyPayment
from observers.audit import client_ip
from programmes.models import BusinessConfirmation
from yawmiyati.money import format_money, to_arabic_indic

STATES = {daily.PAID: "وصلتكم", daily.READY: "بانتظار التحويل", daily.HELD: "موقوفة لشكوى",
          daily.CLOSED: "أُغلقت بلا دعم: لم يؤكد العمال خلال المهلة"}
STATUS_LABELS = {BusinessConfirmation.PENDING: "بانتظار تأكيدك", BusinessConfirmation.CONFIRMED: "أكّدت الاستلام",
                 BusinessConfirmation.NOT_RECEIVED: "قلت إنها لم تصلك"}


def mask_reference(reference):
    return f"••••{reference[-4:]}" if reference else None


def source_display(programme):
    from programmes import payout
    if payout.wathb_pays(programme):
        return f"دعم يومي من {programme.institution.name}، يدفعه وَثْب"
    return "دعم يومي من صندوق وَثْب"


def day_json(d):
    p = d.payment
    waiting = len(d.blocking)
    state_display = STATES.get(d.state) or (
        f"بانتظار تأكيد {to_arabic_indic(waiting)} من {to_arabic_indic(len(d.workers))} عمال" if waiting
        else "بانتظار تأكيد العمال")
    return {
        "id": d.key, "payment_id": p.pk if p else None, "date": d.date.isoformat(),
        "programme": {"id": d.programme.pk, "name": d.programme.name},
        # Who pays (optional for the apps, which wrote «دعم يومي من صندوق وَثْب» before it existed).
        "source_display": source_display(d.programme),
        "workers": p.confirmed_workers if p else d.counted,
        "amount": d.amount, "amount_display": format_money(d.amount),
        "state": d.state, "state_display": state_display,
        "paid_at": p.recorded_at.isoformat() if p else None,
        "reference": mask_reference(p.reference) if p else None,
        "status": p.business_status if p else None,
        "status_display": STATUS_LABELS.get(p.business_status) if p else None,
        "responded_at": p.business_responded_at.isoformat() if p and p.business_responded_at else None,
        "can_respond": bool(p and p.business_status == BusinessConfirmation.PENDING),
    }


def _business(request):
    return getattr(request.user, "business_profile", None)


class DailySupportListView(APIView):
    """GET — the business's daily support days, newest first: paid, ready, waiting for its workers, or held."""
    permission_classes = [IsBusiness]

    def get(self, request):
        business = _business(request)
        if business is None:
            return Response([])
        return Response([day_json(d) for d in daily.business_support_days(business)])


class DailySupportRespondView(APIView):
    """POST <payment_id>/confirm/ or <payment_id>/not-received/ — once, by the business, for its own paid day."""
    permission_classes = [IsBusiness]
    received = True

    def post(self, request, pk):
        business = _business(request)
        payment = DailyPayment.objects.filter(pk=pk, business=business).first() if business else None
        if payment is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        try:
            daily.respond_to_payment(payment, request.user, self.received, ip=client_ip(request))
        except daily.DailyError:
            return Response({"detail": "سبق أن رددت على هذه الحصة."}, status=status.HTTP_409_CONFLICT)
        return Response(day_json(daily.business_day(payment.programme, business, payment.work_date)))


class DailySupportNotReceivedView(DailySupportRespondView):
    received = False
