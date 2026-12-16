"""Admin: the balance of a «وَثْب يدفع عنكم» programme (/api/v1/admin/programmes/<id>/money/…), programmes.wathb.

- GET money/: the balance, its entries and Wathb's daily payments to the businesses.
- POST money/incoming/ {"amount", "on_date"?, "reference", "note"?}: a transfer from the institution.
- POST money/returns/ {"amount", "on_date"?, "reference", "note"?}: money sent back (at most what can go back now).
- POST money/keep-for-next/ {"note"}: the institution asked in writing to keep the rest for its next programme.
- POST money/carry/ {"to_programme", "amount"}: the rest moves to that programme (CARRY_OUT / CARRY_IN).
- POST money/cancel/ {"note"?}: cancelled before its start.
- POST money/entries/<entry id>/void/ {"reason"}: a mistake, voided (never deleted).
Amounts in agorot. Every write locks the programme row, is audited and (money in or out) emails the institution.
"""
import datetime

from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from programmes import payout, wathb
from programmes.models import MoneyKind, Programme, ProgrammeMoney
from programmes.summary import money

NOT_FOUND = {"detail": "غير موجود."}
FEE_LINE = "رسوم وَثْب بفاتورة منفصلة، ولا تُخصم من هذا الرصيد."


def _iso(day):
    return day.isoformat() if day else None


def balance_json(programme):
    b = wathb.balance(programme)
    amounts = ("budget", "incoming", "paid", "returned", "carried_out", "held", "open_days", "held_for_disputes",
               "returnable", "spend_cap", "kept_for_next", "reserved_weeks")
    return {**{k: money(b[k]) for k in amounts},
            "funded_on": _iso(b["funded_on"]), "cancelled_on": _iso(b["cancelled_on"]), "last_day": _iso(b["last_day"]),
            "closes_on": _iso(b["closes_on"]), "return_deadline": _iso(b["return_deadline"]),
            "return_due": b["return_due"], "overdue": b["overdue"],
            "keep_for_next": {"at": programme.keep_for_next_at.isoformat(), "note": programme.keep_for_next_note}
            if programme.keep_for_next_at else None,
            "fee_line": FEE_LINE}


def entry_json(e):
    other = e.counterpart.programme if e.counterpart_id else None
    return {"id": e.pk, "kind": e.kind, "kind_display": e.get_kind_display(), "amount": money(e.amount),
            "on_date": e.on_date.isoformat(), "reference": e.reference, "note": e.note,
            "other_programme": {"id": other.pk, "name": other.name} if other else None,
            "recorded_at": e.recorded_at.isoformat(), "voided": e.voided_at is not None,
            "voided_at": _iso(e.voided_at), "void_reason": e.void_reason}


def payment_json(p):
    return {"id": p.pk, "work_date": p.work_date.isoformat(), "business": {"id": p.business_id, "name": p.business.legal_name},
            "workers": p.confirmed_workers, "amount": money(p.amount), "reference": p.reference,
            "business_status": p.business_status, "business_status_display": p.get_business_status_display(),
            "recorded_at": p.recorded_at.isoformat()}


def detail_json(programme):
    from fund.models import DailyPayment
    return {"programme": {"id": programme.pk, "name": programme.name, "institution": programme.institution.name},
            "balance": balance_json(programme),
            "entries": [entry_json(e) for e in ProgrammeMoney.objects.filter(programme=programme)
                        .select_related("counterpart__programme").order_by("-on_date", "-recorded_at")],
            "payments": [payment_json(p) for p in DailyPayment.objects.filter(programme=programme)
                         .select_related("business").order_by("-work_date", "business__legal_name")]}


def _programme(pk):
    programme = Programme.objects.select_related("institution").filter(pk=pk).first()
    return programme if programme is not None and payout.wathb_pays(programme) else None


def _error(exc):
    code = str(exc)
    return Response({"error": code, "detail": wathb.ERRORS.get(code, code)}, status=status.HTTP_400_BAD_REQUEST)


def _on_date(data):
    raw = data.get("on_date")
    return datetime.date.fromisoformat(raw) if raw else timezone.localdate()


class MoneyView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(detail_json(programme))


class MoneyActionView(APIView):
    """One POST per action (as_view(action=…))."""
    permission_classes = [IsAdminRole]
    action = ""

    def post(self, request, pk, entry=None):
        programme = _programme(pk)
        if programme is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        d = request.data
        try:
            if self.action in ("incoming", "returns"):
                try:
                    on_date = _on_date(d)
                except ValueError:
                    return Response({"error": "on_date", "detail": "التاريخ بصيغة YYYY-MM-DD."}, status=400)
                record = wathb.record_incoming if self.action == "incoming" else wathb.record_return
                record(programme, d.get("amount"), on_date, d.get("reference"), request.user, note=d.get("note") or "")
            elif self.action == "keep":
                wathb.keep_for_next(programme, d.get("note"), request.user)
            elif self.action == "carry":
                target = Programme.objects.filter(pk=d.get("to_programme")).first() \
                    if str(d.get("to_programme", "")).isdigit() else None
                if target is None:
                    return _error(wathb.MoneyError("same_institution"))
                wathb.carry(programme, target, d.get("amount"), request.user, note=d.get("note") or "")
            elif self.action == "cancel":
                wathb.cancel(programme, request.user, note=d.get("note") or "")
            elif self.action == "void":
                row = ProgrammeMoney.objects.filter(pk=entry, programme=programme).first()
                if row is None:
                    return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
                wathb.void(row, d.get("reason"), request.user)
        except wathb.MoneyError as exc:
            return _error(exc)
        return Response(detail_json(_programme(pk)))


__all__ = ["MoneyView", "MoneyActionView", "MoneyKind"]
