import csv
from django.http import HttpResponse
from rest_framework.response import Response
from rest_framework.views import APIView
from accounts.permissions import IsAdminRole
from accounts.models import BusinessProfile, VerificationStatus
from assignments.models import Assignment, AssignmentStatus
from wages.models import WageObligation, WageObligationStatus
from disputes.models import Dispute, DisputeStatus
from jobs.models import JobListing, JobListingStatus, JobApplication


def _auto_confirm_all_pending():
    import datetime
    from django.utils import timezone
    from assignments.views import _auto_confirm_pending
    from assignments.models import Assignment, AttendanceRecord, AttendanceStatus, CompletionRecord, CompletionStatus
    now = timezone.now()
    cutoff = now - datetime.timedelta(hours=24)
    pks = set()
    for pk in AttendanceRecord.objects.filter(status=AttendanceStatus.SUBMITTED, submitted_at__lte=cutoff).values_list("assignment_id", flat=True):
        pks.add(pk)
    for pk in CompletionRecord.objects.filter(status=CompletionStatus.SUBMITTED, submitted_at__lte=cutoff).values_list("assignment_id", flat=True):
        pks.add(pk)
    for assignment in Assignment.objects.filter(pk__in=pks).select_related("job__business", "worker"):
        _auto_confirm_pending(assignment)


class PilotSummaryView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        _auto_confirm_all_pending()
        data = _compute_pilot_summary()
        return Response(data)


class PilotSummaryExportView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        data = _compute_pilot_summary()
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = 'attachment; filename="pilot_summary.csv"'
        writer = csv.writer(response)
        writer.writerow(["Metric", "Value"])
        for key, value in data.items():
            writer.writerow([key, value])
        return response


def _compute_pilot_summary():
    """Real data only: test businesses and workers (accounts/test_data.py) and their records are left out."""
    from accounts.models import User, Role
    from accounts.test_data import test_business, test_work, test_worker

    verified_businesses = BusinessProfile.objects.filter(
        verification_status=VerificationStatus.APPROVED
    ).exclude(test_business()).count()

    verified_workers = User.objects.filter(role=Role.WORKER, is_verified=True).exclude(test_worker()).count()

    published_jobs = JobListing.objects.exclude(status=JobListingStatus.DRAFT).exclude(test_business("business__")).count()
    applications = JobApplication.objects.exclude(test_work()).count()
    assignments = Assignment.objects.exclude(test_work())
    accepted_assignments = assignments.exclude(
        status__in=[AssignmentStatus.DECLINED, AssignmentStatus.CANCELLED]
    ).count()
    completed_assignments = assignments.filter(status=AssignmentStatus.COMPLETED).count()

    wages = WageObligation.objects.exclude(test_work("assignment__job__", "assignment__worker__"))
    wages_created = wages.count()
    payments_declared = wages.filter(
        status__in=[
            WageObligationStatus.DECLARED,
            WageObligationStatus.AWAITING_ACK,
            WageObligationStatus.UNDER_REVIEW,
            WageObligationStatus.VERIFIED_PAID,
        ]
    ).count()
    payments_verified = wages.filter(
        status=WageObligationStatus.VERIFIED_PAID
    ).count()

    total_verified_paid = sum(
        wages.filter(status=WageObligationStatus.VERIFIED_PAID).values_list("amount", flat=True)
    )

    disputes = Dispute.objects.exclude(test_work("assignment__job__", "assignment__worker__"))
    disputes_opened = disputes.count()
    disputes_resolved = disputes.filter(status=DisputeStatus.RESOLVED).count()

    return {
        "verified_businesses": verified_businesses,
        "verified_workers": verified_workers,
        "published_jobs": published_jobs,
        "applications": applications,
        "accepted_assignments": accepted_assignments,
        "completed_worker_days": completed_assignments,
        "wage_obligations_created": wages_created,
        "payments_declared": payments_declared,
        "payments_verified_paid": payments_verified,
        "total_verified_paid_minor_units": total_verified_paid,
        "disputes_opened": disputes_opened,
        "disputes_resolved": disputes_resolved,
    }


def _week(request):
    """?week=YYYY-MM-DD (any day of it), default this week; None when it is not a date."""
    import datetime
    from django.utils import timezone
    raw = request.query_params.get("week")
    if not raw:
        return timezone.localdate()
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError:
        return None


class ReconciliationView(APIView):
    """GET /api/v1/admin/reconciliation/?week=YYYY-MM-DD — reporting.reconciliation: per week (Saturday to Friday),
    what does not match yet, with counts per section and the thresholds."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        from reporting import reconciliation
        week = _week(request)
        if week is None:
            return Response({"detail": "الأسبوع بصيغة YYYY-MM-DD."}, status=400)
        return Response(reconciliation.for_admin(week))


class ReconciliationExportView(APIView):
    """GET /api/v1/admin/reconciliation/export/?week= — the same as CSV (no worker names or phones); audited."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        import io
        from audit.models import AuditEvent
        from reporting import reconciliation
        from yawmiyati.request_ip import client_ip
        week = _week(request)
        if week is None:
            return Response({"detail": "الأسبوع بصيغة YYYY-MM-DD."}, status=400)
        report = reconciliation.for_admin(week)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(reconciliation.CSV_HEADER)
        rows = reconciliation.csv_rows(report)
        writer.writerows(rows)
        AuditEvent.objects.create(actor=request.user, action="reconciliation_downloaded", model_name="Report",
                                  object_id=report["week_start"], details={"rows": len(rows)},
                                  ip_address=client_ip(request))
        response = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="wathb-reconciliation-{report["week_start"]}.csv"'
        return response
