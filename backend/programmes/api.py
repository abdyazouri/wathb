"""Support payments in the business app («دفعات الدعم»), and the admin's «لم أستلمها» items."""
import datetime

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole, IsBusiness
from observers.audit import client_ip
from programmes import ledger as L
from programmes.models import BusinessConfirmation, SupportPayment
from programmes.services import audit
from yawmiyati.money import format_money

STATUS_LABELS = dict(BusinessConfirmation.choices)
STATUS_LABELS[BusinessConfirmation.PENDING] = "بانتظار تأكيدك"
STATUS_LABELS[BusinessConfirmation.CONFIRMED] = "أكّدت الاستلام"
STATUS_LABELS[BusinessConfirmation.NOT_RECEIVED] = "قلت إنك لم تستلمها"


def payment_json(p):
    statement = p.line.statement
    programme = statement.programme
    week_end = statement.week_start + datetime.timedelta(days=6)
    return {
        "id": str(p.pk),
        "institution": programme.institution.name,
        "programme": programme.name,
        "week_number": L.week_number(programme, statement.week_start),
        "week_start": statement.week_start.isoformat(),
        "week_end": week_end.isoformat(),
        "verified_days": p.line.verified_days + p.line.adjustment_days,
        "amount": p.amount,
        "amount_display": format_money(p.amount),
        "reference": p.reference,
        "status": p.business_status,
        "status_display": STATUS_LABELS[p.business_status],
        "recorded_at": p.recorded_at.isoformat(),
        "responded_at": p.business_responded_at.isoformat() if p.business_responded_at else None,
    }


def _mine(request):
    return SupportPayment.objects.filter(line__business__user=request.user).select_related(
        "line__statement__programme__institution")


class SupportPaymentListView(APIView):
    """GET /api/v1/programmes/support-payments/ — the business's support payments, newest first."""
    permission_classes = [IsBusiness]

    def get(self, request):
        return Response([payment_json(p) for p in _mine(request).order_by("-recorded_at")])


class SupportPaymentRespondView(APIView):
    """POST …/support-payments/<id>/confirm/ or …/not-received/ — once, by the business."""
    permission_classes = [IsBusiness]
    received = True

    def post(self, request, pk):
        payment = _mine(request).filter(pk=pk).first()
        if payment is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        try:
            payment = L.respond_to_payment(payment, request.user, self.received, ip=client_ip(request))
        except L.PaymentError:
            return Response({"detail": "سبق أن رددت على هذه الدفعة."}, status=status.HTTP_409_CONFLICT)
        return Response(payment_json(payment))


class SupportPaymentNotReceivedView(SupportPaymentRespondView):
    received = False


class AdminSupportPaymentIssuesView(APIView):
    """GET /api/v1/admin/support-payments/ — payments a business said it did not receive (open first)."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        rows = SupportPayment.objects.filter(business_status=BusinessConfirmation.NOT_RECEIVED).select_related(
            "line__business", "line__statement__programme__institution").order_by(
            # Open (no admin_resolved_at) first on every database: PostgreSQL sorts nulls last by default.
            F("admin_resolved_at").asc(nulls_first=True), "-recorded_at")
        return Response([{**payment_json(p), "business": p.line.business.legal_name,
                          "resolved_at": p.admin_resolved_at.isoformat() if p.admin_resolved_at else None,
                          "resolution_notes": p.admin_resolution_notes} for p in rows])


class AdminSupportPaymentResolveView(APIView):
    """POST /api/v1/admin/support-payments/<id>/resolve/ {"notes"} — the admin closes a «لم أستلمها» item
    after talking to both sides (the payment record itself does not change)."""
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def post(self, request, pk):
        payment = SupportPayment.objects.select_for_update().filter(
            pk=pk, business_status=BusinessConfirmation.NOT_RECEIVED).first()
        if payment is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        notes = (request.data.get("notes") or "").strip()
        if not notes:
            return Response({"detail": "اكتب ملاحظات الحل."}, status=status.HTTP_400_BAD_REQUEST)
        if payment.admin_resolved_at:
            return Response({"detail": "حُلّ هذا البند من قبل."}, status=status.HTTP_409_CONFLICT)
        payment.admin_resolved_at = timezone.now()
        payment.admin_resolution_notes = notes[:1000]
        payment.save(update_fields=["admin_resolved_at", "admin_resolution_notes"])
        audit(request.user, "support_payment_issue_resolved", "SupportPayment", payment.pk, ip=client_ip(request),
              notes=notes[:200])
        return Response({"id": str(payment.pk), "resolved_at": payment.admin_resolved_at.isoformat()})
