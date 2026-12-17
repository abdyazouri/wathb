"""JSON shapes shared by the business and admin APIs of the reserved balance (amounts as {"amount", "display"})."""
from django.conf import settings
from django.utils import timezone

from programmes.summary import money
from reserve import texts
from reserve.models import ReserveSeat


def _iso(value):
    return value.isoformat() if value else None


def seat_json(seat):
    week = seat.week
    return {"id": seat.pk, "week_id": week.pk, "programme": {"id": week.programme_id, "name": week.programme.name},
            "first_day": _iso(week.first_day), "last_day": _iso(week.last_day), "work_days": week.work_days,
            "capacity": seat.capacity, "share": money(seat.share), "requested": money(seat.requested),
            "committed": money(seat.committed), "used": money(seat.used), "status": seat.status,
            "status_display": seat.get_status_display(), "deadline": _iso(seat.deadline),
            "week_status": week.status, "replacement": seat.replaces_id is not None}


def refund_json(r):
    return {"id": r.pk, "amount": money(r.amount), "fee": money(r.fee), "status": r.status,
            "status_display": r.get_status_display(), "reason": r.reason, "due_by": _iso(r.due_by),
            "destination_wallet": r.destination_wallet, "destination_provider": r.destination_provider,
            "reference": r.reference or "", "sent_at": _iso(r.sent_at),
            "overdue": r.status == "DUE" and r.due_by < timezone.now()}


def _collect(account, seats):
    from wages.payments.collect import payment_card
    seat = next((s for s in seats if s.status == "INVITED" and s.requested > 0), None)
    return payment_card("reserve_topup", seat.requested, f"WTHB-R-{seat.pk}") if seat else None


def account_json(account, entries=20):
    seats = ReserveSeat.objects.filter(week__programme=account.programme, business=account.business).select_related(
        "week__programme").order_by("-week__first_day")[:4]
    seats = list(seats)
    return {"id": account.pk, "programme": {"id": account.programme_id, "name": account.programme.name},
            "business": {"id": account.business_id, "name": account.business.legal_name},
            "free": money(account.free), "committed": money(account.committed), "held": money(account.held),
            "total": money(account.total), "seats": [seat_json(s) for s in seats],
            "refunds": [refund_json(r) for r in account.refunds.order_by("-pk")[:5]],
            "refund_confirm": texts.refund_confirm(account),
            # Paying the share through a provider (wages/payments/collect.py): drawn by the apps, null until it is on.
            "collect": _collect(account, seats),
            "entries": [{"id": e.pk, "kind": e.kind, "kind_display": e.get_kind_display(), "amount": money(e.amount),
                         "at": e.created_at.isoformat()}
                        for e in account.entries.order_by("-created_at", "-pk")[:entries]]}


def merchant():
    return {"wallet": settings.WATHB_MERCHANT_WALLET, "provider": settings.WATHB_MERCHANT_PROVIDER}
