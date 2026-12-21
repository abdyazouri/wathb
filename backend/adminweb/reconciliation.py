"""«المطابقة الأسبوعية»: one programme, one reserved week, per business, from reserve.week_reconciliation. Read-only:
no correction is made here. Rows that do not add up come first, named as mismatches with their reasons; the total
line is recomputed from the whole week and must equal the sum of the rows. The CSV is the same table, row for row,
in shekels, with the programme and the week in its file name.
"""
import datetime
import io

from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from adminweb.programmes import _tabs
from adminweb.views import panel_page
from programmes.models import Programme
from programmes.payout import shekels
from programmes.services import audit
from reserve import week_reconciliation as R
from reserve.models import ReserveWeek
from yawmiyati import csv_safe
from yawmiyati.request_ip import client_ip

MONEY = ("owed", "reserved", "paid", "came_back", "still_open")
HEADER = ["programme_id", "programme", "week_start", "business_id", "business", "seat_status", "days",
          "owed_ils", "reserved_ils", "paid_ils", "came_back_ils", "still_open_ils", "mismatch"]


def _choice(request):
    """(programmes with reserved weeks, the programme, its weeks, the week) from ?programme= and ?week=."""
    programmes = list(Programme.objects.filter(reserve_weeks__isnull=False).distinct().order_by("name"))
    wanted = request.GET.get("programme", "")
    programme = next((p for p in programmes if str(p.pk) == wanted), None)
    weeks = list(ReserveWeek.objects.filter(programme=programme).order_by("-week_start")) if programme else []
    try:
        start = datetime.date.fromisoformat(request.GET.get("week", ""))
    except ValueError:
        start = None
    week = next((w for w in weeks if w.week_start == start), weeks[0] if weeks else None)
    return programmes, programme, weeks, week


def file_name(programme, week):
    return f"reconciliation_programme-{programme.pk}_week-{week.week_start.isoformat()}.csv"


def csv_rows(programme, week, result):
    """The page's table: the rows in the page's order, then the total line."""
    rows = []
    for r in result["rows"] + [result["total"]]:
        total = r is result["total"]
        rows.append([programme.pk, programme.name, week.week_start.isoformat(), "" if total else r.business_id,
                     "TOTAL" if total else r.name, "" if total else r.seat_status, r.figures["days"],
                     *[shekels(r.figures[c]) for c in MONEY], ";".join(r.reasons)])
    return rows


@panel_page("reconciliation", section="programmes")
def page(request, admin, ctx):
    t, fmt = ctx["t"], ctx["fmt"]
    programmes, programme, weeks, week = _choice(request)
    ctx.update(programmes=[(p.pk, p.name) for p in programmes], programme=programme,
               weeks=[(w.week_start.isoformat(), fmt.period(w.first_day, w.last_day)) for w in weeks],
               week=week, result=None)
    if week is not None:
        result = R.week(week)

        def row(r):
            return {"name": r.name or t["recon_total"], "status": t["seat_statuses"].get(r.seat_status, ""),
                    "days": fmt.n(r.figures["days"]), "money": [fmt.money(r.figures[c]) for c in MONEY],
                    "agorot": [r.figures[c] for c in MONEY], "mismatch": r.mismatch,
                    "reasons": [t["recon_reasons"][code] for code in r.reasons]}
        s = result["support"]
        ctx.update(result={"rows": [row(r) for r in result["rows"]], "total": row(result["total"]),
                           "mismatches": result["mismatches"] + (1 if result["total"].mismatch else 0),
                           "support": {"reserved": fmt.money(s["reserved"]), "taken": fmt.money(s["taken"]),
                                       "sent": fmt.money(s["sent"]), "over": s["over"]}},
                   file_url=reverse("adminweb:reconciliation-file") + f"?programme={programme.pk}"
                   f"&week={week.week_start.isoformat()}",
                   week_value=week.week_start.isoformat())
    return render(request, "adminweb/reconciliation.html", _tabs(ctx, "reconciliation"))


@panel_page("reconciliation_file", section="programmes")
def file(request, admin, ctx):
    programmes, programme, weeks, week = _choice(request)
    if week is None:
        raise Http404
    result = R.week(week)
    out = io.StringIO()
    csv_safe.write(out, HEADER, csv_rows(programme, week, result))
    audit(admin, "reconciliation_exported", "ReserveWeek", week.pk, ip=client_ip(request), programme_id=programme.pk,
          week_start=week.week_start.isoformat(), rows=len(result["rows"]), mismatches=result["mismatches"])
    response = HttpResponse("﻿" + out.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{file_name(programme, week)}"'
    return response
