"""Placements, phase 6 (docs/PLACEMENTS.md, section 12, portal and reports): read-only numbers for a placement
programme's institution pages. Nothing here writes: no wage state, no balance, no statement row, no cycle step.

- Recorded and verified are two separate numbers and are never summed: recorded = a generated day whose wage exists
  and is not yet VERIFIED_PAID; verified = its wage VERIFIED_PAID with WORKER_ACK (the worker's own confirmation);
  other proof (admin phone, a settled dispute) is shown apart, as the ledger does.
- The period statement is a view over the existing weekly ledger (programmes.ledger), per host, for one pay period
  (the programme's pay_period: month by default). Support owed for a span is split by work date: inside each week
  line the verified days are taken in date order and the week's cap is consumed by the earliest days first, so a
  week that crosses two months gives each month exactly the days that fall in it, at the week line's rate. No new
  statement model, nothing written to the ledger.
- Retention: after the programme ends, for retention_months, how many seats' workers still record days at the same
  host without support (ordinary days with no programme and no seat). Those days are not the programme's.
"""
import calendar
import datetime
from collections import Counter, defaultdict

from django.utils import timezone

from programmes import ledger as L


def portal_on(programme):
    """The placement pages exist only while PLACEMENTS_ENABLED is on and the programme is a placement programme."""
    from placements.services import candidates_available
    return candidates_available(programme)


# ── day states ───────────────────────────────────────────────────────────────────

RECORDED, VERIFIED, OTHER_PROOF, ABSENT, EXCUSED, OPEN = "RECORDED", "VERIFIED", "OTHER_PROOF", "ABSENT", "EXCUSED", "OPEN"


def day_states(programme):
    """{assignment_id: state} for every generated day of the programme's seats."""
    from assignments.models import Assignment
    from placements.models import PlacementAbsence
    absences = {a.assignment_id: a for a in PlacementAbsence.objects.filter(seat__placement__programme=programme)}
    states = {}
    rows = Assignment.objects.filter(job__placement_seat__placement__programme=programme).select_related("wage_obligation")
    for task in rows:
        wage = getattr(task, "wage_obligation", None)
        absence = absences.get(task.pk)
        if absence is not None:  # first, as placements.days.day_state reads it: an absent day is never recorded
            states[task.pk] = EXCUSED if absence.excused else ABSENT
        elif wage is not None and wage.status == "VERIFIED_PAID":
            states[task.pk] = VERIFIED if wage.proof_level == "WORKER_ACK" else OTHER_PROOF
        elif wage is not None and wage.status != "CANCELLED":
            states[task.pk] = RECORDED
        else:
            states[task.pk] = OPEN
    return states


def count_states(states):
    c = Counter(states.values())
    return {"recorded": c[RECORDED], "verified": c[VERIFIED], "other_proof": c[OTHER_PROOF], "absent": c[ABSENT],
            "excused": c[EXCUSED], "open": c[OPEN]}


# ── the dashboard ────────────────────────────────────────────────────────────────

def dashboard_numbers(programme):
    from placements.models import (ExtensionStatus, PayExtensionRequest, PeriodPay, PeriodPayStatus, PlacementSeat,
                                   TerminationRequest, TerminationRequestStatus)
    seats = Counter(PlacementSeat.objects.filter(placement__programme=programme).values_list("status", flat=True))
    return {
        **count_states(day_states(programme)),
        "seats": dict(seats), "seats_total": sum(seats.values()),
        "late_pays": PeriodPay.objects.filter(seat__placement__programme=programme, status=PeriodPayStatus.LATE).count(),
        "open_extensions": PayExtensionRequest.objects.filter(
            period_pay__seat__placement__programme=programme,
            status__in=[ExtensionStatus.PENDING, ExtensionStatus.REROUTED]).count(),
        "open_terminations": TerminationRequest.objects.filter(seat__placement__programme=programme,
                                                               status=TerminationRequestStatus.PENDING).count(),
    }


# ── the period statement ─────────────────────────────────────────────────────────

def period_spans(programme, today=None):
    """The programme's pay periods, oldest first, up to the one that holds today (or the last one)."""
    from placements.periods import period_bounds
    from programmes.models import PayPeriod
    today = today or timezone.localdate()
    last = min(programme.end_date, max(today, programme.start_date))
    spans, start, end = [], None, None
    day = programme.start_date
    while day <= last:
        start, end = period_bounds(programme, day)
        spans.append((max(start, programme.start_date), min(end, programme.end_date)))
        day = end + datetime.timedelta(days=1)
    return spans


def _week_split(days_in_week, business_id, week, ledger):
    """{assignment_id: counted} for the week's verified days of one business, the cap consumed in date order."""
    verified = sorted((d for d in days_in_week if d.kind == L.VERIFIED), key=lambda d: (d.work_date, str(d.assignment_id)))
    cap = ledger.cap_for(business_id, week)
    counted = {}
    for i, d in enumerate(verified):
        counted[d.assignment_id] = cap is None or i < cap
    return counted


def period_statement(programme, start, end, ledger=None):
    """Per host for the span: verified days (WORKER_ACK), other-proof days, the wages of the verified days, and the
    support owed for them (counted days times the week line's rate). Totals at the end. Read only."""
    ledger = ledger or L.Ledger(programme)
    by_week_business = defaultdict(list)
    for d in ledger.days:
        by_week_business[(d.week, d.business_id)].append(d)
    rows = {}
    for (week, business_id), days_in_week in by_week_business.items():
        counted = _week_split(days_in_week, business_id, week, ledger)
        line = ledger.lines.get((week, business_id))
        rate = line.rate if line is not None else ledger.rate
        for d in days_in_week:
            if not (start <= d.work_date <= end):
                continue
            row = rows.setdefault(business_id, {"business_id": business_id, "host": d.business_name, "verified_days": 0,
                                                "other_proof_days": 0, "capped_out_days": 0, "wages_confirmed": 0,
                                                "support_owed": 0})
            if d.kind == L.VERIFIED:
                row["verified_days"] += 1
                row["wages_confirmed"] += d.wage
                if counted.get(d.assignment_id):
                    row["support_owed"] += rate
                else:
                    row["capped_out_days"] += 1
            elif d.kind == L.OTHER_PROOF:
                row["other_proof_days"] += 1
    ordered = sorted(rows.values(), key=lambda r: r["host"])
    totals = {k: sum(r[k] for r in ordered) for k in ("verified_days", "other_proof_days", "capped_out_days", "wages_confirmed", "support_owed")}
    return {"start": start, "end": end, "rows": ordered, "totals": totals}


# ── retention ────────────────────────────────────────────────────────────────────

def _add_months(day, months):
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return datetime.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def retention(programme, today=None):
    """After the end, for retention_months: seats whose worker still records days at the same host without support.
    {"window_start", "window_end", "seats": seats that reached the end, "retained": seats with such a day,
    "days": those days, "active": the window has started}."""
    from assignments.models import Assignment, AssignmentStatus
    from placements.models import PlacementSeat, SeatStatus
    today = today or timezone.localdate()
    window_start = programme.end_date + datetime.timedelta(days=1)
    window_end = min(_add_months(programme.end_date, programme.retention_months), today)
    seats = list(PlacementSeat.objects.filter(placement__programme=programme, status=SeatStatus.COMPLETED)
                 .select_related("placement").values_list("pk", "worker_id", "placement__business_id"))
    out = {"window_start": window_start, "window_end": window_end, "seats": len(seats), "retained": 0, "days": 0,
           "active": today > programme.end_date}
    if not out["active"] or not seats:
        return out
    pairs = {(worker_id, business_id) for _, worker_id, business_id in seats}
    rows = Assignment.objects.filter(
        worker_id__in=[w for w, _ in pairs], job__business_id__in=[b for _, b in pairs], job__programme__isnull=True,
        job__placement_seat__isnull=True, job__work_date__gte=window_start, job__work_date__lte=window_end,
        status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED],
    ).values_list("worker_id", "job__business_id")
    per_pair = Counter((w, b) for w, b in rows if (w, b) in pairs)
    out["retained"] = sum(1 for _, worker_id, business_id in seats if per_pair.get((worker_id, business_id)))
    out["days"] = sum(per_pair.values())
    return out


# ── the reports ──────────────────────────────────────────────────────────────────

def report_numbers(programme, month=None, today=None):
    """For one month (by work date, request date or late date) or the whole programme: recorded versus verified,
    absences and excuses, terminations and withdrawals, late pays, extensions (how many, which host, how many days,
    decided by Wathb or the institution) and, for the whole programme after its end, retention."""
    from assignments.models import Assignment
    from placements import extensions
    from placements.models import (PayExtensionRequest, PeriodPay, PlacementAbsence, PlacementSeat, SeatStatus,
                                   TerminationRequest, TerminationRequestStatus)
    today = today or timezone.localdate()
    if month is not None:
        nxt = (month + datetime.timedelta(days=32)).replace(day=1)
        span = (month, nxt - datetime.timedelta(days=1))
    else:
        span = (programme.start_date, programme.end_date)
    states = day_states(programme)
    in_span = set(Assignment.objects.filter(job__placement_seat__placement__programme=programme,
                                            job__work_date__range=span).values_list("pk", flat=True))
    counts = count_states({k: v for k, v in states.items() if k in in_span})
    absences = PlacementAbsence.objects.filter(seat__placement__programme=programme, work_date__range=span)
    seats = PlacementSeat.objects.filter(placement__programme=programme)
    terminated = seats.filter(status=SeatStatus.TERMINATED, ended_at__date__range=span).count()
    withdrawn = seats.filter(status=SeatStatus.WITHDRAWN, ended_at__date__range=span).count()
    requests = TerminationRequest.objects.filter(seat__placement__programme=programme, created_at__date__range=span)
    late = PeriodPay.objects.filter(seat__placement__programme=programme, late_since__isnull=False, late_since__range=span)
    ext_rows = PayExtensionRequest.objects.filter(period_pay__seat__placement__programme=programme, created_at__date__range=span)
    ext = extensions.stats(programme) if month is None else _ext_stats(ext_rows)
    out = {"recorded": counts["recorded"], "verified": counts["verified"], "other_proof": counts["other_proof"],
           "absent": counts["absent"], "excused": counts["excused"],
           "terminations": terminated, "withdrawals": withdrawn,
           "termination_requests": requests.count(),
           "termination_approved": requests.filter(status=TerminationRequestStatus.APPROVED).count(),
           "late_pays": late.count(), "late_pays_open": late.filter(status="LATE").count(),
           "extensions": ext, "retention": None}
    if month is None:
        out["retention"] = retention(programme, today)
    return out


def _ext_stats(rows):
    from placements.models import DecidedAs, ExtensionStatus
    total = {"requests": 0, "pending": 0, "approved": 0, "refused": 0, "rerouted": 0, "technical": 0,
             "decided_by_wathb": 0, "decided_by_institution": 0, "days_requested": 0, "days_granted": 0}
    by_host = {}
    for r in rows.select_related("period_pay__seat__placement__business"):
        business = r.period_pay.seat.placement.business
        h = by_host.setdefault(business.pk, {"business_id": business.pk, "host": business.legal_name, "requests": 0, "approved": 0,
                                             "refused": 0, "pending": 0, "days_requested": 0, "days_granted": 0})
        total["requests"] += 1
        h["requests"] += 1
        total["days_requested"] += r.days_requested
        h["days_requested"] += r.days_requested
        total["technical"] += int(r.technical)
        total["rerouted"] += int(r.rerouted_at is not None)
        if r.status == ExtensionStatus.APPROVED:
            total["approved"] += 1
            h["approved"] += 1
            total["days_granted"] += r.days_requested
            h["days_granted"] += r.days_requested
        elif r.status == ExtensionStatus.REFUSED:
            total["refused"] += 1
            h["refused"] += 1
        else:
            total["pending"] += 1
            h["pending"] += 1
        if r.decided_as == DecidedAs.WATHB:
            total["decided_by_wathb"] += 1
        elif r.decided_as == DecidedAs.INSTITUTION:
            total["decided_by_institution"] += 1
    return {"totals": total, "by_host": sorted(by_host.values(), key=lambda h: h["host"])}  # the shape of extensions.stats


def report_rows(t, fmt, programme, month=None, today=None):
    """The extra rows of a placement programme's report, in the page's language: (label, value) pairs."""
    r = report_numbers(programme, month, today)
    ext = r["extensions"]["totals"]
    hosts = " · ".join(f"{h['host']}: {fmt.n(h['requests'])} ({fmt.n(h['days_granted'])} {t['days_word']})"
                       for h in r["extensions"]["by_host"]) or t["q_none"]
    rows = [(t["r_p_recorded"], fmt.n(r["recorded"])), (t["r_p_verified"], fmt.n(r["verified"])),
            (t["r_p_other"], fmt.n(r["other_proof"])),
            (t["r_absences"], t["r_absences_value"].format(n=fmt.n(r["absent"] + r["excused"]), excused=fmt.n(r["excused"]))),
            (t["r_terminations"], t["r_terminations_value"].format(n=fmt.n(r["terminations"]), requests=fmt.n(r["termination_requests"]))),
            (t["r_withdrawals"], fmt.n(r["withdrawals"])),
            (t["r_late_pays"], t["r_late_pays_value"].format(n=fmt.n(r["late_pays"]), open=fmt.n(r["late_pays_open"]))),
            (t["r_extensions"], t["r_extensions_value"].format(n=fmt.n(ext["requests"]), approved=fmt.n(ext["approved"]),
                                                               refused=fmt.n(ext["refused"]), pending=fmt.n(ext["pending"]),
                                                               days=fmt.n(ext["days_granted"]), wathb=fmt.n(ext["decided_by_wathb"]),
                                                               institution=fmt.n(ext["decided_by_institution"]))),
            (t["r_extensions_hosts"], hosts)]
    if r["retention"] is not None:
        ret = r["retention"]
        rows.append((t["r_retention"], t["r_retention_value"].format(retained=fmt.n(ret["retained"]), seats=fmt.n(ret["seats"]),
                                                                     days=fmt.n(ret["days"]), months=fmt.n(programme.retention_months))
                     if ret["active"] else t["r_retention_not_yet"]))
    return rows


def report_csv_rows(programme, month=None, today=None):
    """The same numbers as English CSV rows (metric, value), plus one row per host for the extensions."""
    r = report_numbers(programme, month, today)
    ext = r["extensions"]["totals"]
    rows = [("placement_days_recorded", r["recorded"]), ("placement_days_verified", r["verified"]),
            ("placement_days_other_proof", r["other_proof"]), ("absent_days", r["absent"] + r["excused"]),
            ("absent_days_excused", r["excused"]), ("termination_requests", r["termination_requests"]),
            ("seats_terminated", r["terminations"]), ("seats_withdrawn", r["withdrawals"]),
            ("period_pays_late", r["late_pays"]), ("period_pays_still_late", r["late_pays_open"]),
            ("extension_requests", ext["requests"]), ("extension_requests_approved", ext["approved"]),
            ("extension_requests_refused", ext["refused"]), ("extension_requests_pending", ext["pending"]),
            ("extension_requests_rerouted", ext["rerouted"]), ("extension_requests_decided_by_wathb", ext["decided_by_wathb"]),
            ("extension_requests_decided_by_institution", ext["decided_by_institution"]),
            ("extension_days_requested", ext["days_requested"]), ("extension_days_granted", ext["days_granted"])]
    for h in r["extensions"]["by_host"]:
        rows.append((f"extension_requests_host:{h['host']}", f"{h['requests']} requests, {h['approved']} approved, {h['days_granted']} days granted"))
    if r["retention"] is not None:
        ret = r["retention"]
        rows += [("retention_window_end", ret["window_end"].isoformat()), ("retention_seats_completed", ret["seats"]),
                 ("retention_seats_still_working_at_host", ret["retained"]), ("retention_unsupported_days", ret["days"])]
    return rows
