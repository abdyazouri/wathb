"""Reports and blocks: the apps' endpoints (moderation/urls.py) and the admin's (reporting/admin_urls.py)."""
from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Value, When
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsAdminRole, IsWorkerOrBusiness
from accounts.test_data import is_test_user
from moderation.models import (
    NOTE_MAX_LENGTH, Block, Report, ReportAction, ReportReason, ReportStatus, ReportTarget,
)
from yawmiyati.request_ip import client_ip

REPORT_RECEIVED = "وصل بلاغك، وسيراجعه فريق وَثْب."
NOT_FOUND = {"detail": "غير موجود."}


def _audit(request, action, obj, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=request.user, action=action, model_name=type(obj).__name__,
                              object_id=str(obj.pk), details=details, ip_address=client_ip(request))


def _reason_and_note(data):
    reason = data.get("reason")
    if reason not in ReportReason.values:
        return None, None, Response({"reason": ["اختر سبب البلاغ."]}, status=status.HTTP_400_BAD_REQUEST)
    note = str(data.get("note") or "").strip()
    if len(note) > NOTE_MAX_LENGTH:
        return None, None, Response({"note": [f"الملاحظة {NOTE_MAX_LENGTH} حرف على الأكثر."]},
                                    status=status.HTTP_400_BAD_REQUEST)
    return reason, note, None


def _block(request, blocker, blocked, report=None):
    """Creates the block (once) and ends the open applications between the two. Returns (block, created)."""
    from moderation.blocking import close_open_applications
    existing = Block.objects.filter(blocker=blocker, blocked=blocked).first()
    if existing:
        return existing, False
    try:
        with transaction.atomic():
            block = Block.objects.create(blocker=blocker, blocked=blocked, report=report,
                                         is_test=is_test_user(blocker))
            close_open_applications(block)
            _audit(request, "block_created", block, blocked_user=str(blocked.pk), role=blocker.role,
                   report=str(report.pk) if report else None)
    except IntegrityError:  # a simultaneous request made the same block
        return Block.objects.get(blocker=blocker, blocked=blocked), False
    return block, True


class ReportCreateView(APIView):
    """POST: a worker reports a work opportunity {"job", "reason", "note"}; a business reports an applicant
    {"application", "reason", "note", "block"}. «وصل بلاغك، وسيراجعه فريق وَثْب.»"""
    permission_classes = [IsWorkerOrBusiness]

    def post(self, request):
        from jobs.models import JobApplication, JobListing, JobListingStatus

        reason, note, error = _reason_and_note(request.data)
        if error:
            return error
        user = request.user
        block = False
        if user.role == Role.WORKER:
            job = (JobListing.objects.select_related("business__user")
                   .exclude(status__in=[JobListingStatus.DRAFT, JobListingStatus.PENDING_REVIEW])
                   .filter(pk=request.data.get("job"), business__is_test=is_test_user(user)).first()
                   if _is_uuid(request.data.get("job")) else None)
            if job is None:
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            target_type, target_user = ReportTarget.JOB, job.business.user
        else:
            app = (JobApplication.objects.select_related("job", "worker")
                   .filter(pk=request.data.get("application"), job__business__user=user).first()
                   if _is_uuid(request.data.get("application")) else None)
            if app is None:
                return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
            job, target_type, target_user = app.job, ReportTarget.WORKER, app.worker
            block = request.data.get("block") is True

        with transaction.atomic():
            report = Report.objects.create(reporter=user, target_type=target_type, target_user=target_user, job=job,
                                           reason=reason, note=note, blocked=block, is_test=is_test_user(user))
            _audit(request, "report_created", report, target_type=target_type, reason=reason, blocked=block)
            if block:
                _block(request, user, target_user, report)
        return Response({"id": str(report.pk), "blocked": block, "detail": REPORT_RECEIVED},
                        status=status.HTTP_201_CREATED)


def _is_uuid(value):
    import uuid
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


def _block_row(block, me):
    other = block.blocked if block.blocker_id == me.pk else block.blocker
    if other.role == Role.BUSINESS:
        profile = getattr(other, "business_profile", None)
        name = profile.legal_name if profile else ""
    else:
        profile = getattr(other, "worker_profile", None)
        name = profile.full_name if profile else ""
    return {"id": str(block.pk), "name": name, "role": other.role, "created_at": block.created_at}


class BlockListCreateView(APIView):
    """GET: «المحظورون», the blocks I made. POST (workers): {"job"} blocks that opportunity's business.
    A business blocks a worker only through a report («لا أريد طلبات من هذا العامل»)."""
    permission_classes = [IsWorkerOrBusiness]

    def get(self, request):
        blocks = Block.objects.filter(blocker=request.user).select_related(
            "blocked__business_profile", "blocked__worker_profile")
        return Response([_block_row(b, request.user) for b in blocks])

    def post(self, request):
        from jobs.models import JobListing, JobListingStatus

        if request.user.role != Role.WORKER:
            return Response({"detail": "تحظر المنشأة العامل من خلال الإبلاغ عنه فقط."},
                            status=status.HTTP_403_FORBIDDEN)
        job = (JobListing.objects.select_related("business__user")
               .exclude(status__in=[JobListingStatus.DRAFT, JobListingStatus.PENDING_REVIEW])
               .filter(pk=request.data.get("job"), business__is_test=is_test_user(request.user)).first()
               if _is_uuid(request.data.get("job")) else None)
        if job is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        block, created = _block(request, request.user, job.business.user)
        return Response(_block_row(block, request.user),
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class BlockDeleteView(APIView):
    """DELETE: unblock, from «المحظورون». Only the one who blocked can lift it."""
    permission_classes = [IsWorkerOrBusiness]

    def delete(self, request, pk):
        block = Block.objects.filter(pk=pk, blocker=request.user).first()
        if block is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        with transaction.atomic():
            _audit(request, "block_removed", block, blocked_user=str(block.blocked_id))
            block.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _person(user):
    if user is None:
        return None
    business = getattr(user, "business_profile", None) if user.role == Role.BUSINESS else None
    worker = getattr(user, "worker_profile", None) if user.role == Role.WORKER else None
    return {
        "user_id": user.pk, "role": user.role, "phone": user.phone,
        "name": business.legal_name if business else (worker.full_name if worker else ""),
        "business_profile_id": business.pk if business else None,
        "worker_profile_id": worker.pk if worker else None,
        "business_status": business.verification_status if business else None,
        "is_verified": user.is_verified, "is_active": user.is_active,
    }


def _admin_row(report):
    return {
        "id": str(report.pk), "status": report.status, "status_display": report.get_status_display(),
        "reason": report.reason, "reason_display": report.get_reason_display(), "note": report.note,
        "target_type": report.target_type, "blocked": report.blocked, "is_test": report.is_test,
        "created_at": report.created_at,
        "reporter": _person(report.reporter), "target": _person(report.target_user),
        "job": {"id": str(report.job.pk), "title": report.job.title, "status": report.job.status,
                "status_display": report.job.get_status_display()},
        "resolution_action": report.resolution_action, "resolution_note": report.resolution_note,
        "resolved_at": report.resolved_at,
    }


class AdminReportListView(APIView):
    """«البلاغات»: open reports first, newest first. ?status=OPEN shows only the open ones."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        qs = Report.objects.select_related(
            "reporter__business_profile", "reporter__worker_profile",
            "target_user__business_profile", "target_user__worker_profile", "job",
        ).annotate(open_first=Case(When(status=ReportStatus.OPEN, then=Value(0)), default=Value(1),
                                   output_field=IntegerField())).order_by("open_first", "-created_at")
        wanted = request.query_params.get("status")
        if wanted in ReportStatus.values:
            qs = qs.filter(status=wanted)
        return Response([_admin_row(r) for r in qs[:200]])


class AdminReportResolveView(APIView):
    """POST {"action": dismiss | cancel_job | suspend_business | deactivate_worker, "note"}. The actions are
    the same as on the admin's other screens and are audited there too."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        from accounts.views import suspend_business, suspend_worker
        from jobs.models import JobListingStatus
        from jobs.views import cancel_job

        report = Report.objects.select_related("job", "target_user", "job__business").filter(pk=pk).first()
        if report is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        if report.status != ReportStatus.OPEN:
            return Response({"detail": "هذا البلاغ مغلق."}, status=status.HTTP_400_BAD_REQUEST)
        action = request.data.get("action")
        note = str(request.data.get("note") or "").strip()
        reason = note or "بعد بلاغ راجعه فريق وَثْب."

        with transaction.atomic():
            if action == ReportAction.DISMISS:
                pass
            elif action == ReportAction.CANCEL_JOB:
                if report.target_type != ReportTarget.JOB:
                    return Response({"detail": "هذا البلاغ ليس عن فرصة عمل."}, status=status.HTTP_400_BAD_REQUEST)
                from placements.days import refused
                refusal = refused(report.job, request.user.role)  # a generated placement day: never cancelled one by one
                if refusal is not None:
                    return refusal
                if not report.job.can_transition_to(JobListingStatus.CANCELLED):
                    return Response({"detail": f"لا يمكن إلغاء فرصة عمل حالتها «{report.job.get_status_display()}»."},
                                    status=status.HTTP_400_BAD_REQUEST)
                cancel_job(report.job, reason)
            elif action == ReportAction.SUSPEND_BUSINESS:
                if report.target_type != ReportTarget.JOB:
                    return Response({"detail": "هذا البلاغ ليس عن منشأة."}, status=status.HTTP_400_BAD_REQUEST)
                suspend_business(request.user, report.job.business, reason, report=str(report.pk))
            elif action == ReportAction.DEACTIVATE_WORKER:
                worker = getattr(report.target_user, "worker_profile", None)
                if report.target_type != ReportTarget.WORKER or worker is None:
                    return Response({"detail": "هذا البلاغ ليس عن عامل."}, status=status.HTTP_400_BAD_REQUEST)
                suspend_worker(request.user, worker, report=str(report.pk))
            else:
                return Response({"detail": "الإجراء غير صالح. الخيارات: dismiss أو cancel_job أو suspend_business "
                                           "أو deactivate_worker."}, status=status.HTTP_400_BAD_REQUEST)
            report.status = ReportStatus.DISMISSED if action == ReportAction.DISMISS else ReportStatus.ACTIONED
            report.resolution_action = action
            report.resolution_note = note
            report.resolved_by = request.user
            report.resolved_at = timezone.now()
            report.save(update_fields=["status", "resolution_action", "resolution_note", "resolved_by", "resolved_at"])
            _audit(request, "report_resolved", report, resolution=action)
        return Response(_admin_row(report))
