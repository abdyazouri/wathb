"""«المطابقة الأسبوعية»: one programme, one week, per business, for whichever money record the programme uses
(programmes.week_reconciliation.kind_of): the reserved wage balance, the weekly statements the institution pays, or
the daily support Wathb pays. One line on the page says which, and only that kind's columns appear. Read-only: no
correction is made here. Rows that do not add up come first, named as mismatches with their reasons; the total line
is recomputed from the records and flagged if it differs from the sum of the rows. The CSV is the same table, row for
row, with the same columns, money in shekels, the programme and the week in its file name.
"""
import datetime
import io
from decimal import Decimal

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from adminweb.programmes import _tabs
from adminweb.views import panel_page
from programmes import week_reconciliation as W
from programmes.models import Programme
from programmes.services import audit
from yawmiyati import csv_safe
from yawmiyati.request_ip import client_ip

# (figure, is money) per kind, in the page's and the file's order.
COLUMNS = {
    W.RESERVED: [("days", False), ("owed", True), ("reserved", True), ("paid", True), ("came_back", True),
                 ("still_open", True)],
    W.STATEMENTS: [("verified_days", False), ("other_proof_days", False), ("pending_days", False),
                   ("adjustment_days", False), ("rate", True), ("amount_due", True), ("paid", True),
                   ("still_open", True)],
    W.DAILY: [("days", False), ("owed", True), ("reserved", True), ("paid", True), ("came_back", True),
              ("still_open", True)],
}


def _kind_line(programme, kind):
    if kind == W.DAILY:
        return "daily_fund" if programme.funding_path == "FUND" else "daily_wathb"
    return kind


def _choice(request):
    """(programmes, the programme, its kind, its weeks, the chosen week_start) from ?programme= and ?week=."""
    programmes = list(Programme.objects.order_by("name"))
    wanted = request.GET.get("programme", "")
    programme = next((p for p in programmes if str(p.pk) == wanted), None)
    kind = W.kind_of(programme) if programme else None
    weeks = W.weeks_of(programme, kind) if kind else []
    try:
        start = datetime.date.fromisoformat(request.GET.get("week", ""))
    except ValueError:
        start = None
    week = next((w[0] for w in weeks if w[0] == start), weeks[0][0] if weeks else None)
    return programmes, programme, kind, weeks, week


def file_name(programme, week):
    return f"reconciliation_programme-{programme.pk}_week-{week.isoformat()}.csv"


def header(kind):
    return (["programme_id", "programme", "kind", "week_start", "business_id", "business"]
            + (["seat_status"] if kind == W.RESERVED else [])
            + [f"{c}_ils" if money else c for c, money in COLUMNS[kind]] + ["references", "mismatch"])


def signed_shekels(agorot):
    """Agorot → shekels with two decimals as a number, a negative included (-4999 → -49.99): an overpaid line has a
    negative «still open». A Decimal, so the CSV writes it as a number, not text."""
    return (Decimal(agorot) / 100).quantize(Decimal("0.01"))


def _cell(value, money):
    if value is None:
        return ""
    return signed_shekels(value) if money else value


def csv_rows(programme, kind, week, result):
    """The page's table: the rows in the page's order, then the total line."""
    rows = []
    for r in result["rows"] + [result["total"]]:
        total = r is result["total"]
        rows.append([programme.pk, programme.name, kind, week.isoformat(), "" if total else r.business_id,
                     "TOTAL" if total else r.name]
                    + ([("" if total else r.figures.get("seat_status", ""))] if kind == W.RESERVED else [])
                    + [_cell(r.figures.get(c), money) for c, money in COLUMNS[kind]]
                    + [" ".join(r.references), ";".join(r.reasons)])
    return rows


@panel_page("reconciliation", section="programmes")
def page(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    programmes, programme, kind, weeks, week = _choice(request)
    ctx.update(programmes=[(p.pk, p.name) for p in programmes], programme=programme, result=None,
               weeks=[(w.isoformat(), fmt.period(first, last)) for w, first, last in weeks],
               week_value=week.isoformat() if week else "",
               kind_line=t["recon_kinds"][_kind_line(programme, kind)] if kind else "",
               no_kind=programme is not None and kind is None)
    if week is not None:
        result = W.run(programme, kind, week)
        columns = COLUMNS[kind]

        def row(r):
            def shown(c, money):
                value = r.figures.get(c)
                if value is None:
                    return "—"
                if not money:
                    return fmt.n(value)
                return fmt.money(value) if value >= 0 else "-" + fmt.money(-value)
            return {"name": r.name or t["recon_total"], "status": t["seat_statuses"].get(r.figures.get("seat_status", ""), ""),
                    "cells": [shown(c, money) for c, money in columns], "references": r.references,
                    "figures": [r.figures.get(c) for c, _ in columns], "mismatch": r.mismatch,
                    "reasons": [t["recon_reasons"][code] for code in r.reasons]}
        support = result.get("support")
        ctx.update(result={"rows": [row(r) for r in result["rows"]], "total": row(result["total"]),
                           "mismatches": result["mismatches"],
                           "support": {"reserved": fmt.money(support["reserved"]), "taken": fmt.money(support["taken"]),
                                       "sent": fmt.money(support["sent"]), "over": support["over"]} if support else None},
                   columns=[t["recon_cols"][c] for c, _ in columns], kind=kind,
                   identity=t["recon_identities"][kind],
                   week_only=t["recon_week_only"] if kind == W.DAILY else "",
                   file_url=reverse("adminweb:reconciliation-file") + f"?programme={programme.pk}&week={week.isoformat()}")
    return render(request, "adminweb/reconciliation.html", _tabs(ctx, "reconciliation"))


@panel_page("reconciliation_file", section="programmes")
def file(request, admin, ctx):
    programmes, programme, kind, weeks, week = _choice(request)
    if week is None:
        raise Http404
    result = W.run(programme, kind, week)
    out = io.StringIO()
    csv_safe.write(out, header(kind), csv_rows(programme, kind, week, result), as_text={"references"})
    audit(admin, "reconciliation_exported", "Programme", programme.pk, ip=client_ip(request), kind=kind,
          week_start=week.isoformat(), rows=len(result["rows"]), mismatches=result["mismatches"])
    response = HttpResponse("﻿" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{file_name(programme, week)}"'
    return response
