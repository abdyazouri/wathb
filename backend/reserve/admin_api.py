"""Admin: the reserved wage balance (/api/v1/admin/reserve/…). Every write runs in transaction.atomic with the rows
locked (reserve.ledger, reserve.money, …) and is audited."""
import datetime

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import BusinessProfile
from accounts.permissions import IsAdminRole
from programmes.models import Programme
from programmes.summary import money
from reserve import money as M
from reserve.models import ClaimStatus, ReserveTopUp, TopUpClaim
from reserve.views_common import account_json

NOT_FOUND = {"detail": "غير موجود."}


def _error(exc, errors):
    code = str(exc)
    return Response({"error": code, "detail": errors.get(code, code)}, status=status.HTTP_400_BAD_REQUEST)


def topup_json(t):
    return {"id": t.pk, "business": {"id": t.account.business_id, "name": t.account.business.legal_name},
            "programme": {"id": t.account.programme_id, "name": t.account.programme.name},
            "amount_sent": money(t.amount_sent), "fee": money(t.fee), "amount_credited": money(t.amount_credited),
            "received_on": t.received_on.isoformat(), "reference": t.reference, "source_wallet": t.source_wallet,
            "source_provider": t.source_provider, "voided": t.voided_at is not None, "void_reason": t.void_reason}


def claim_json(c):
    return {"id": c.pk, "business": {"id": c.business_id, "name": c.business.legal_name},
            "programme": {"id": c.programme_id, "name": c.programme.name}, "amount": money(c.amount),
            "reference": c.reference, "source_wallet": c.source_wallet, "status": c.status,
            "created_at": c.created_at.isoformat()}


class TopUpsView(APIView):
    """GET: the open «أعلمنا بتحويلك» and the latest top-ups. POST {"business", "programme", "amount_sent", "fee"?,
    "received_on"?, "reference", "source_wallet", "source_provider"?, "claim"?}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        claims = TopUpClaim.objects.filter(status=ClaimStatus.OPEN).select_related("business", "programme")
        topups = ReserveTopUp.objects.select_related("account__business", "account__programme").order_by("-pk")[:100]
        return Response({"claims": [claim_json(c) for c in claims], "topups": [topup_json(t) for t in topups]})

    def post(self, request):
        d = request.data
        business = BusinessProfile.objects.filter(pk=d.get("business")).first() \
            if str(d.get("business", "")).isdigit() else None
        programme = Programme.objects.filter(pk=d.get("programme")).first() \
            if str(d.get("programme", "")).isdigit() else None
        claim = TopUpClaim.objects.filter(pk=d.get("claim")).first() if str(d.get("claim", "")).isdigit() else None
        if business is None or programme is None or (d.get("claim") and claim is None):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            received_on = datetime.date.fromisoformat(d["received_on"]) if d.get("received_on") \
                else timezone.localdate()
        except (TypeError, ValueError):
            return Response({"error": "received_on", "detail": "التاريخ بصيغة YYYY-MM-DD."}, status=400)
        try:
            topup = M.record_topup(programme, business, d.get("amount_sent"), d.get("fee") or 0, received_on,
                                   d.get("reference"), d.get("source_wallet"), d.get("source_provider") or "",
                                   request.user, claim=claim)
        except M.MoneyError as exc:
            return _error(exc, M.ERRORS)
        return Response({"topup": topup_json(topup), "account": account_json(topup.account)},
                        status=status.HTTP_201_CREATED)


class TopUpVoidView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        topup = ReserveTopUp.objects.filter(pk=pk).first()
        if topup is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            topup = M.void_topup(topup, request.data.get("reason"), request.user)
        except M.MoneyError as exc:
            return _error(exc, M.ERRORS)
        return Response(topup_json(topup))


class ClaimRejectView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        from programmes.services import audit
        claim = TopUpClaim.objects.filter(pk=pk, status=ClaimStatus.OPEN).first()
        if claim is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        claim.status = ClaimStatus.REJECTED
        claim.save(update_fields=["status"])
        audit(request.user, "reserve_claim_rejected", "TopUpClaim", claim.pk,
              note=str(request.data.get("note") or "")[:300])
        return Response(claim_json(claim))


# ── payouts (manual mode) ───────────────────────────────────────────────────────

def payout_json(p):
    from accounts import wage_wallet
    from reserve.payouts import _open_dispute
    worker = p.obligation.assignment.worker
    profile = getattr(worker, "worker_profile", None)
    return {"id": p.pk, "status": p.status, "status_display": p.get_status_display(),
            "short_reason": p.short_reason, "work_date": p.work_date.isoformat(),
            "programme": {"id": p.week.programme_id, "name": p.week.programme.name},
            "business": {"id": p.seat.business_id, "name": p.seat.business.legal_name},
            "worker": {"id": worker.pk and str(worker.pk), "name": getattr(profile, "full_name", "")},
            "wage": money(p.wage), "business_share": money(p.business_share), "support_share": money(p.support_share),
            "payee_wallet": p.payee_wallet, "payee_provider": p.payee_provider,
            "payee_provider_name": wage_wallet.provider_name(p.payee_provider),
            "due_at": p.due_at.isoformat(), "overdue": p.status == "QUEUED" and p.due_at < timezone.now(),
            "dispute_open": p.status == "HELD" and _open_dispute(p.obligation.assignment),
            "decision_note": p.decision_note,
            "wage_status": p.obligation.status,
            "transfers": [{"reference": t.reference, "fee": money(t.fee), "sent_at": t.sent_at.isoformat(),
                           "failed": t.failed_at is not None, "failed_reason": t.failed_reason}
                          for t in p.transfers.all()]}


class PayoutsView(APIView):
    """GET ?status=QUEUED|HELD|SHORT|SENT (default: everything not yet sent), the oldest due first."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve.models import PayoutStatus, WagePayout
        wanted = request.query_params.get("status")
        rows = WagePayout.objects.select_related(
            "obligation__assignment__worker__worker_profile", "week__programme", "seat__business").prefetch_related(
            "transfers")
        rows = rows.filter(status=wanted) if wanted in PayoutStatus.values else rows.filter(
            status__in=[PayoutStatus.SHORT, PayoutStatus.HELD, PayoutStatus.QUEUED])
        return Response([payout_json(p) for p in rows.order_by("due_at", "pk")[:300]])


class PayoutActionView(APIView):
    """POST payouts/<id>/sent/ {"reference", "fee"?} or payouts/<id>/failed/ {"reason"}."""
    permission_classes = [IsAdminRole]
    action = ""

    def post(self, request, pk):
        from reserve import sending
        from reserve.models import WagePayout
        payout = WagePayout.objects.filter(pk=pk).first()
        if payout is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            if self.action == "sent":
                payout = sending.sent(payout, request.data.get("reference"), request.data.get("fee") or 0,
                                      request.user)
            else:
                payout = sending.failed(payout, request.data.get("reason"), request.user)
        except sending.SendError as exc:
            code = 409 if str(exc) in ("already_sent", "not_queued", "held", "not_sent") else 400
            return Response({"error": str(exc), "detail": sending.ERRORS.get(str(exc), str(exc))}, status=code)
        return Response(payout_json(WagePayout.objects.get(pk=payout.pk)))


class PayoutDecideView(APIView):
    """POST payouts/<id>/decide/ {"decision": "pay"|"release", "note"}: a held day once no dispute is open on it."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        from reserve import disputes
        from reserve.models import WagePayout
        payout = WagePayout.objects.filter(pk=pk).first()
        if payout is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            disputes.decide(payout, request.data.get("decision"), request.data.get("note"), request.user)
        except disputes.DecisionError as exc:
            code = 409 if str(exc) in ("not_held", "dispute_open") else 400
            return Response({"error": str(exc), "detail": disputes.ERRORS.get(str(exc), str(exc))}, status=code)
        return Response(payout_json(WagePayout.objects.get(pk=pk)))


# ── refunds ─────────────────────────────────────────────────────────────────────

def admin_refund_json(r):
    from reserve.views_common import refund_json
    return {**refund_json(r), "business": {"id": r.account.business_id, "name": r.account.business.legal_name},
            "programme": {"id": r.account.programme_id, "name": r.account.programme.name}}


class RefundsView(APIView):
    """GET ?status=DUE|SENT|CANCELLED (default DUE), the earliest due first."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve.models import RefundStatus, ReserveRefund
        wanted = request.query_params.get("status") or RefundStatus.DUE
        rows = ReserveRefund.objects.select_related("account__business", "account__programme").filter(
            status=wanted if wanted in RefundStatus.values else RefundStatus.DUE).order_by("due_by", "pk")[:300]
        return Response([admin_refund_json(r) for r in rows])


class RefundActionView(APIView):
    """POST refunds/<id>/sent/ {"reference", "fee"?, "destination_wallet"?} or refunds/<id>/cancel/ {"reason"}."""
    permission_classes = [IsAdminRole]
    action = ""

    def post(self, request, pk):
        from reserve import closing
        from reserve.models import ReserveRefund
        refund = ReserveRefund.objects.filter(pk=pk).first()
        if refund is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        d = request.data
        try:
            if self.action == "sent":
                closing.sent(refund, d.get("reference"), d.get("fee") or 0, request.user,
                             destination_wallet=d.get("destination_wallet") or "")
            else:
                closing.cancel(refund, d.get("reason"), request.user)
        except closing.RefundError as exc:
            code = 409 if str(exc) in ("already_sent", "not_due", "changed") else 400
            return Response({"error": str(exc), "detail": closing.ERRORS.get(str(exc), str(exc))}, status=code)
        return Response(admin_refund_json(ReserveRefund.objects.select_related(
            "account__business", "account__programme").get(pk=pk)))
