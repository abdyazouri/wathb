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
    from wages.payments.collect import payout_actions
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
            "actions": payout_actions(p),  # provider buttons (wages/payments/collect.py): none until it is on
            "decision_note": p.decision_note,
            "wage_status": p.obligation.status,
            "transfers": [{"reference": t.reference, "reference_entered": t.reference_entered, "fee": money(t.fee),
                           "sent_at": t.sent_at.isoformat(),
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
    """POST payouts/<id>/sent/ {"reference", "fee"?, "via"?} or payouts/<id>/failed/ {"reason"}. via "jawwal_ussd":
    sent through Jawwal Pay's transfer code from the dialer, where the reference from Jawwal Pay's message is optional
    (the app cannot see the outcome; the worker's acknowledgement stays the proof)."""
    permission_classes = [IsAdminRole]
    action = ""

    def post(self, request, pk):
        from reserve import sending
        from reserve.models import WagePayout
        from wages.payments import collect
        payout = WagePayout.objects.filter(pk=pk).first()
        if payout is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            if self.action == "sent":
                reference = str(request.data.get("reference") or "").strip()
                entered = True
                if not reference and request.data.get("via") == collect.USSD_KEY:
                    # Our own record id, never shown to the worker; blank: refused as before («اكتب رقم التحويل.»).
                    reference, entered = collect.ussd_reference(payout) or "", False
                payout = sending.sent(payout, reference, request.data.get("fee") or 0, request.user, entered=entered)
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


# ── reconciliation across accounts ──────────────────────────────────────────────

def money_account_json(a):
    last = a.snapshots.order_by("-as_of", "-pk").first()
    return {"id": a.pk, "name": a.name, "kind": a.kind, "kind_display": a.get_kind_display(), "last4": a.last4,
            "active": a.active, "last_balance": money(last.balance) if last else None,
            "last_as_of": last.as_of.isoformat() if last else None}


def reconciliation_json(r):
    return {"id": r.pk, "as_of": r.as_of.isoformat(), "app_total": money(r.app_total),
            "snapshot_total": money(r.snapshot_total), "difference": money(r.difference),
            "matches": r.difference == 0, "breakdown": {k: money(v) for k, v in r.breakdown.items()},
            "note": r.note, "snapshots": [{"account": s.account.name, "balance": money(s.balance)}
                                          for s in r.snapshots.select_related("account")]}


class MoneyAccountsView(APIView):
    """GET: the accounts holding Wathb money. POST {"name", "kind", "last4"?}; or {"id", "active"} to turn one off."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve.models import MoneyAccount
        return Response([money_account_json(a) for a in MoneyAccount.objects.order_by("-active", "name")])

    def post(self, request):
        from reserve import reconcile
        from reserve.models import MoneyAccount
        d = request.data
        try:
            if d.get("id") is not None:
                account = MoneyAccount.objects.filter(pk=d.get("id")).first() if str(d.get("id")).isdigit() else None
                if account is None:
                    return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
                account = reconcile.set_active(account, d.get("active"), request.user)
                return Response(money_account_json(account))
            account = reconcile.add_account(d.get("name"), d.get("kind"), d.get("last4"), request.user)
        except reconcile.ReconcileError as exc:
            return _error(exc, reconcile.ERRORS)
        return Response(money_account_json(account), status=status.HTTP_201_CREATED)


class ReconciliationView(APIView):
    """GET: what the app holds now (by part), what is due or late, and the latest counts. POST {"balances": [{"account",
    "balance"}], "note"?}: one count of every active account."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve import reconcile
        from reserve.models import MoneyAccount, Reconciliation
        return Response({"holdings": {k: money(v) for k, v in reconcile.holdings().items()},
                         "due": reconcile.due(),
                         "accounts": [money_account_json(a) for a in MoneyAccount.objects.filter(active=True)],
                         "counts": [reconciliation_json(r) for r in Reconciliation.objects.all()[:10]]})

    def post(self, request):
        from reserve import reconcile
        try:
            count = reconcile.record(request.data.get("balances"), request.user, request.data.get("note") or "")
        except reconcile.ReconcileError as exc:
            return _error(exc, reconcile.ERRORS)
        return Response(reconciliation_json(count), status=status.HTTP_201_CREATED)


class OperatingView(APIView):
    """GET: Wathb's operating entries. POST {"kind": FUNDING|ADJUSTMENT, "amount", "reference"?, "note"?}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve.models import OperatingEntry
        rows = OperatingEntry.objects.order_by("-created_at", "-pk")[:200]
        return Response({"total": money(sum(e.amount for e in OperatingEntry.objects.all())),
                         "entries": [{"id": e.pk, "kind": e.kind, "kind_display": e.get_kind_display(),
                                      "amount": money(e.amount), "reference": e.reference, "note": e.note,
                                      "at": e.created_at.isoformat()} for e in rows]})

    def post(self, request):
        from reserve import reconcile
        d = request.data
        try:
            entry = reconcile.operating(d.get("kind"), d.get("amount"), d.get("reference"), d.get("note"),
                                        request.user)
        except reconcile.ReconcileError as exc:
            return _error(exc, reconcile.ERRORS)
        return Response({"id": entry.pk, "kind": entry.kind, "amount": money(entry.amount)},
                        status=status.HTTP_201_CREATED)


# ── weeks and seats ─────────────────────────────────────────────────────────────

class WeeksView(APIView):
    """GET: the latest reserved weeks with their seats (businesses, shares, paid, replacements)."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve import support
        from reserve.models import ReserveWeek
        from reserve.views_common import seat_json
        out = []
        for w in ReserveWeek.objects.select_related("programme").order_by("-first_day", "-pk")[:30]:
            seats = w.seats.select_related("business", "week__programme").order_by("pk")
            out.append({"id": w.pk, "programme": {"id": w.programme_id, "name": w.programme.name},
                        "first_day": w.first_day.isoformat(), "last_day": w.last_day.isoformat(),
                        "work_days": w.work_days, "status": w.status, "status_display": w.get_status_display(),
                        "deadline": w.deadline.isoformat(), "replacement_deadline": w.replacement_deadline.isoformat(),
                        "closes_at": w.closes_at.isoformat(), "support_reserved": money(w.support_reserved),
                        "support_used": money(support.used(w)),
                        "seats": [{**seat_json(s), "business": {"id": s.business_id, "name": s.business.legal_name}}
                                  for s in seats]})
        return Response(out)


class RulesView(APIView):
    """GET: the rules (deadlines, fee bearers) and the sentences the admin's screens show."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reserve import texts
        from wages.payments.collect import batch_actions
        return Response({"rules": texts.rules(), "texts": texts.admin(), "payout_batch_actions": batch_actions()})


# ── demo only (DEMO_MODE): walk a programme's reserve cycle ───────────────────────

class DemoClockView(APIView):
    """GET ?programme=<id>: where the programme's demo clock is and what the next move does. POST {"programme"}: move
    to the next point (the request, the deadline, the end of a work day, 24 hours later, the week's close) and run the
    cycle there. Routed only on the demo service; refused anywhere else."""
    permission_classes = [IsAdminRole]

    def _programme(self, value):
        from django.conf import settings
        from reserve import demo
        if not getattr(settings, "DEMO_MODE", False):
            raise demo.DemoError("متاح في الخدمة التجريبية فقط.")
        programme = Programme.objects.filter(pk=value).first() if str(value or "").isdigit() else None
        if programme is None or programme.payer != "WATHB":
            raise demo.DemoError("برنامج «وَثْب يدفع عنكم» غير موجود.")
        return programme

    def get(self, request):
        from reserve import demo
        try:
            return Response(demo.state(self._programme(request.query_params.get("programme"))))
        except demo.DemoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_403_FORBIDDEN)

    def post(self, request):
        from reserve import demo
        try:
            return Response(demo.advance(self._programme(request.data.get("programme")), request.user))
        except demo.DemoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)


class PayoutProviderActionView(APIView):
    """POST payouts/<id>/actions/<key>/ or payouts/batch/<key>/: a provider action the server offered (single or batch
    payout through Jawwal Pay). {"message"} to show. Audited."""
    permission_classes = [IsAdminRole]

    def post(self, request, key, pk=None):
        from reserve.models import WagePayout
        from wages.payments import collect
        try:
            if pk is None:
                message = collect.run_batch_action(key, request.user)
            else:
                payout = WagePayout.objects.filter(pk=pk).first()
                if payout is None:
                    return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
                message = collect.run_payout_action(payout, key, request.user)
        except collect.ActionError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"message": message})
