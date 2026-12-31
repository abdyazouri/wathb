"""The weekly reconciliation: per week (Saturday to Friday, by the work date or the statement week), what does not
match yet.

- wages_unconfirmed: a wage declared paid that the worker has not confirmed after RECONCILIATION_WAGE_HOURS (the same
  threshold as «الأجور المتأخرة», wages.views.AdminStaleWageListView).
- wages_disputed: a wage with an open dispute (open or in review).
- duplicate_references: a transaction reference used for more than one wage, institution support payment or fund
  daily payment (compared after normalising: digits, case, spaces and separators). Shown in every week one of its
  uses falls in.
- fund_unconfirmed / wathb_unconfirmed / institution_unconfirmed: a support payment the business has neither
  confirmed nor answered «لم يصلني» after RECONCILIATION_SUPPORT_DAYS (the fund's daily payments, Wathb's daily
  payments for an institution, the institution's weekly ones).
- fund_not_received / wathb_not_received / institution_not_received: «لم يصلني» that the admin has not marked
  «تم الحل».
- programme_returns_due: a «وَثْب يدفع عنكم» programme that ended (or was cancelled) by the week's end and still has
  money to send back, not kept for the next programme (date: the deadline; status: due or overdue).

for_admin(week) is everything; for_institution(programme, week) is that programme's support payments and its days held
by a dispute, without wage references or worker data.
"""
import datetime
import re
import unicodedata
from collections import defaultdict

from django.conf import settings
from django.utils import timezone

from programmes.payout import shekels

SECTIONS = ("wages_unconfirmed", "wages_disputed", "duplicate_references", "fund_unconfirmed", "fund_not_received",
            "wathb_unconfirmed", "wathb_not_received", "institution_unconfirmed", "institution_not_received",
            "programme_returns_due")
CSV_HEADER = ["section", "item_id", "date", "business_id", "business", "programme", "amount_ils", "status", "waiting",
              "reference", "detail"]


def week_of(day):
    """The Saturday on or before day."""
    return day - datetime.timedelta(days=(day.weekday() - 5) % 7)


def normalise(reference):
    text = unicodedata.normalize("NFKC", str(reference or ""))
    text = "".join(str(unicodedata.decimal(c)) if c.isdigit() else c for c in text)
    return re.sub(r"[\s\-_./#]", "", text).upper()


def _hours(since, now):
    return int((now - since).total_seconds() // 3600)


def _item(section, item_id, date, business, amount, status, waiting_hours, reference="", programme="", detail="",
          **extra):
    from yawmiyati.money import format_money
    return {"section": section, "id": str(item_id), "date": date.isoformat() if date else None,
            "business": {"id": business.pk, "name": business.legal_name} if business else None,
            "programme": programme, "amount": amount, "amount_display": format_money(amount), "status": status,
            "waiting_hours": waiting_hours,
            "reference": reference, "detail": detail, **extra}


def _wages(start, end, now, include_placements=False):
    """include_placements: the wages of generated placement days too (a client that knows placements, placements.client)."""
    from disputes.models import Dispute, DisputeStatus
    from wages.models import PaymentDeclarationStatus, WageObligation, WageObligationStatus
    cutoff = now - datetime.timedelta(hours=settings.RECONCILIATION_WAGE_HOURS)
    unconfirmed = []
    rows = (WageObligation.objects.filter(
        status=WageObligationStatus.AWAITING_ACK, assignment__job__work_date__range=(start, end),
        declarations__status=PaymentDeclarationStatus.SUBMITTED, declarations__declared_at__lte=cutoff)
        .distinct().select_related("assignment__job__business", "assignment__job__programme",
                                   "assignment__worker__worker_profile").prefetch_related("declarations"))
    if not include_placements:
        rows = rows.filter(assignment__job__placement_seat__isnull=True)
    for wage in rows:
        declaration = next((d for d in wage.declarations.all() if d.status == PaymentDeclarationStatus.SUBMITTED), None)
        job = wage.assignment.job
        unconfirmed.append(_item(
            "wages_unconfirmed", wage.pk, job.work_date, job.business, wage.amount, wage.status,
            _hours(declaration.declared_at, now), declaration.transaction_reference,
            job.programme.name if job.programme_id else "", job.title,
            assignment_id=str(wage.assignment_id), worker_id=wage.assignment.worker_id,
            worker_name=getattr(getattr(wage.assignment.worker, "worker_profile", None), "full_name", ""),
            provider=declaration.payment_method))
    disputed = []
    disputes = Dispute.objects.filter(status__in=(DisputeStatus.OPEN, DisputeStatus.IN_REVIEW), wage_obligation__isnull=False,
                                      assignment__job__work_date__range=(start, end))
    if not include_placements:
        disputes = disputes.filter(assignment__job__placement_seat__isnull=True)
    for dispute in (disputes
                    .select_related("wage_obligation", "assignment__job__business", "assignment__job__programme",
                                    "assignment__worker__worker_profile")):
        job = dispute.assignment.job
        disputed.append(_item(
            "wages_disputed", dispute.wage_obligation_id, job.work_date, job.business, dispute.wage_obligation.amount,
            dispute.status, _hours(dispute.created_at, now), "", job.programme.name if job.programme_id else "",
            dispute.get_category_display(), dispute_id=str(dispute.pk), assignment_id=str(dispute.assignment_id),
            worker_id=dispute.assignment.worker_id,
            worker_name=getattr(getattr(dispute.assignment.worker, "worker_profile", None), "full_name", "")))
    return unconfirmed, disputed


def _support(start, end, now, programme=None):
    """(fund_unconfirmed, fund_not_received, institution_unconfirmed, institution_not_received)."""
    from fund.models import DailyPayment
    from programmes.models import BusinessConfirmation, SupportPayment
    cutoff = now - datetime.timedelta(days=settings.RECONCILIATION_SUPPORT_DAYS)
    from programmes.models import FundingPath
    out = {"fund_unconfirmed": [], "fund_not_received": [], "wathb_unconfirmed": [], "wathb_not_received": [],
           "institution_unconfirmed": [], "institution_not_received": []}
    daily_rows = DailyPayment.objects.filter(work_date__range=(start, end)).select_related("business", "programme")
    if programme is not None:
        daily_rows = daily_rows.filter(programme=programme)
    for p in daily_rows:
        kind = "fund" if p.programme.funding_path == FundingPath.FUND else "wathb"
        section = (f"{kind}_unconfirmed" if p.business_status == BusinessConfirmation.PENDING and p.recorded_at <= cutoff
                   else f"{kind}_not_received" if p.business_status == BusinessConfirmation.NOT_RECEIVED
                   and p.admin_resolved_at is None else None)
        if section:
            out[section].append(_item(section, p.pk, p.work_date, p.business, p.amount, p.business_status,
                                      _hours(p.recorded_at, now), p.reference, p.programme.name))
    rows = SupportPayment.objects.filter(line__statement__week_start__range=(start, end)).select_related(
        "line__business", "line__statement__programme")
    if programme is not None:
        rows = rows.filter(line__statement__programme=programme)
    for p in rows:
        section = ("institution_unconfirmed" if p.business_status == BusinessConfirmation.PENDING
                   and p.recorded_at <= cutoff
                   else "institution_not_received" if p.business_status == BusinessConfirmation.NOT_RECEIVED
                   and p.admin_resolved_at is None else None)
        if section:
            out[section].append(_item(section, p.pk, p.line.statement.week_start, p.line.business, p.amount,
                                      p.business_status, _hours(p.recorded_at, now), p.reference,
                                      p.line.statement.programme.name))
    return out


def _duplicates(start, end):
    """Every normalised reference used for more than one wage or payment, where one use falls in the week."""
    from fund.models import DailyPayment
    from programmes.models import SupportPayment
    from wages.models import PaymentDeclaration, PaymentDeclarationStatus
    uses = defaultdict(dict)  # reference → {(kind, target id): use}
    for d in (PaymentDeclaration.objects.exclude(status=PaymentDeclarationStatus.REJECTED).exclude(
            transaction_reference="").select_related("wage_obligation__assignment__job__business")):
        job = d.wage_obligation.assignment.job
        uses[normalise(d.transaction_reference)][("wage", str(d.wage_obligation_id))] = {
            "kind": "wage", "id": str(d.wage_obligation_id), "date": job.work_date, "business": job.business,
            "amount": d.declared_amount, "reference": d.transaction_reference}
    for p in SupportPayment.objects.select_related("line__statement", "line__business"):
        uses[normalise(p.reference)][("institution_support", str(p.pk))] = {
            "kind": "institution_support", "id": str(p.pk), "date": p.line.statement.week_start,
            "business": p.line.business, "amount": p.amount, "reference": p.reference}
    for p in DailyPayment.objects.select_related("business"):
        uses[normalise(p.reference)][("fund_daily", str(p.pk))] = {
            "kind": "fund_daily", "id": str(p.pk), "date": p.work_date, "business": p.business, "amount": p.amount,
            "reference": p.reference}
    from programmes.models import ProgrammeMoney
    for m in ProgrammeMoney.objects.filter(voided_at__isnull=True).exclude(reference=""):
        uses[normalise(m.reference)][("programme_money", str(m.pk))] = {
            "kind": "programme_money", "id": str(m.pk), "date": m.on_date, "business": None, "amount": m.amount,
            "reference": m.reference}
    items = []
    for reference, found in sorted(uses.items()):
        if not reference or len(found) < 2:
            continue
        group = sorted(found.values(), key=lambda u: (u["date"], u["kind"], u["id"]))
        if not any(start <= u["date"] <= end for u in group):
            continue
        first = group[0]
        items.append(_item("duplicate_references", reference, first["date"], first["business"],
                           sum(u["amount"] for u in group), f"{len(group)} uses", None, first["reference"],
                           detail=", ".join(f"{u['kind']}:{u['id']}" for u in group),
                           uses=[{"kind": u["kind"], "id": u["id"], "date": u["date"].isoformat(),
                                  "business": {"id": u["business"].pk, "name": u["business"].legal_name}
                                  if u["business"] else None,
                                  "amount": u["amount"], "reference": u["reference"]} for u in group]))
    return items


def _returns_due(end, today):
    """«وَثْب يدفع عنكم» programmes finished by the week's end with money still to send back (not kept)."""
    from programmes import payout, wathb
    from programmes.models import Programme
    items = []
    for p in Programme.objects.filter(payout.daily_paid_q()).select_related("institution"):
        if not payout.wathb_pays(p) or wathb.last_day(p) > end:
            continue
        b = wathb.balance(p, today)
        if b["return_due"]:
            items.append(_item("programme_returns_due", p.pk, b["return_deadline"], None, b["returnable"],
                               "overdue" if b["overdue"] else "due", None, programme=p.name,
                               detail=p.institution.name))
    return items


def for_admin(week, now=None, include_placements=False):
    now = now or timezone.now()
    start = week_of(week)
    end = start + datetime.timedelta(days=6)
    unconfirmed, disputed = _wages(start, end, now, include_placements)
    sections = {"wages_unconfirmed": unconfirmed, "wages_disputed": disputed,
                "duplicate_references": _duplicates(start, end), **_support(start, end, now),
                "programme_returns_due": _returns_due(end, timezone.localdate())}
    return {"week_start": start.isoformat(), "week_end": end.isoformat(),
            "thresholds": {"wage_hours": settings.RECONCILIATION_WAGE_HOURS,
                           "support_days": settings.RECONCILIATION_SUPPORT_DAYS},
            "counts": {k: len(sections[k]) for k in SECTIONS}, "sections": {k: sections[k] for k in SECTIONS}}


def for_institution(programme, week, now=None):
    """The programme's own: its support payments not confirmed after the threshold or marked «لم يصلني» and not
    resolved, and how many of the week's days a dispute holds. No wage references, no worker data."""
    from programmes import ledger as L
    now = now or timezone.now()
    start = week_of(week)
    end = start + datetime.timedelta(days=6)
    support = _support(start, end, now, programme=programme)
    ledger = L.Ledger(programme)
    held = sum(1 for d in ledger.days if start <= d.work_date <= end and d.pending_reason == L.OPEN_DISPUTE)
    return {"week_start": start.isoformat(),
            "unconfirmed": support["institution_unconfirmed"] + support["wathb_unconfirmed"],
            "not_received": support["institution_not_received"] + support["wathb_not_received"],
            "days_held_by_dispute": held,
            "support_days": settings.RECONCILIATION_SUPPORT_DAYS}


def csv_rows(report):
    """CSV rows for the admin: no worker names or phones (the worker's id only, in the detail of wage rows)."""
    rows = []
    for section in SECTIONS:
        for item in report["sections"][section]:
            business = item["business"] or {}
            detail = item["detail"]
            if "worker_id" in item:
                detail = f"{detail} (worker #{item['worker_id']})".strip()
            waiting = "" if item["waiting_hours"] is None else f"{item['waiting_hours']}h"
            rows.append([section, item["id"], item["date"] or "", business.get("id", ""), business.get("name", ""),
                         item["programme"], shekels(item["amount"]), item["status"], waiting, item["reference"],
                         detail])
    return rows
