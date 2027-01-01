import logging

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsAdminRole, IsWorker, IsBusiness, IsVerifiedBusiness
from accounts.test_data import jobs_for_worker
from moderation.blocking import exclude_blocked_applicants, exclude_blocked_jobs
from jobs import categories
from jobs.models import PaymentMethod, JobListing, JobApplication, JobListingStatus, ApplicationStatus
from jobs.serializers import (
    JobListingSerializer,
    JobListingCreateSerializer,
    JobApplicationSerializer,
)
from notifications import opportunities
from yawmiyati.money import ar_date
from yawmiyati.pagination import ApplicantsPagination
from yawmiyati.request_ip import client_ip

logger = logging.getLogger(__name__)


PROGRAMME_LIST_ONLY = "هذه الفرصة ضمن برنامج دعم، والتقديم لها لمن في قائمة البرنامج فقط."


def _worker_jobs_any_programme(worker):
    """Published work opportunities on the worker's side (test or real), no blocked business, never a generated
    placement day (placements.days)."""
    from placements.days import exclude_generated
    return exclude_generated(exclude_blocked_jobs(
        jobs_for_worker(JobListing.objects.filter(status=JobListingStatus.PUBLISHED), worker), worker))


def _worker_jobs(worker):
    """What a worker may see and apply to: also, a supported opportunity (institution programme) only if
    the worker is on that programme's list."""
    from programmes.services import worker_programme_filter
    return _worker_jobs_any_programme(worker).filter(worker_programme_filter(worker))


def _upcoming(qs):
    """An opportunity nobody filled leaves the list when its day has passed. A test opportunity stays: the stores'
    reviewers look at any time."""
    return qs.filter(Q(work_date__gte=timezone.localdate()) | Q(business__is_test=True))


def _programme_list_only(worker, pk):
    return _worker_jobs_any_programme(worker).filter(pk=pk, programme__isnull=False).exists()


class JobListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = JobListingSerializer

    def get_queryset(self):
        user = self.request.user
        if user.role == Role.WORKER:
            qs = _upcoming(_worker_jobs(user)).select_related("business", "programme__institution")
        elif user.role == Role.BUSINESS:
            qs = JobListing.objects.filter(business__user=user).select_related("business")
        elif user.role == Role.ADMIN:
            qs = JobListing.objects.all().select_related("business")
        else:
            qs = JobListing.objects.none()
        from placements.days import exclude_generated
        qs = exclude_generated(qs)  # a placement's days are seen through the placement, never in a list

        city = self.request.query_params.get("city")
        if city:
            qs = qs.filter(location_city__icontains=city)
        date = self.request.query_params.get("work_date")
        if date:
            qs = qs.filter(work_date=date)
        category = self.request.query_params.get("category")
        if category:
            qs = qs.filter(category=category)
        # ?status=PUBLISHED,FILLED — admins and businesses see every status; workers only see published.
        statuses = [s for s in self.request.query_params.get("status", "").split(",") if s]
        if statuses and user.role in (Role.ADMIN, Role.BUSINESS):
            qs = qs.filter(status__in=statuses)
        return qs

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsVerifiedBusiness()]
        return [IsAuthenticated()]

    def create(self, request, *args, **kwargs):
        # Validate with the write serializer, respond with the full read serializer
        # so the client receives id, status, and all computed fields.
        write_ser = JobListingCreateSerializer(data=request.data, context={"business": request.user.business_profile})
        write_ser.is_valid(raise_exception=True)
        with transaction.atomic():  # the warning a confirmation uses stays locked until the opportunity is saved
            refused = _support_guard(request, request.user.business_profile, write_ser.validated_data)
            if refused is not None:
                return refused
            instance = write_ser.save(business=request.user.business_profile)
            from jobs.support_check import bind
            bind(request, instance)
        return Response(JobListingSerializer(instance, context={"request": request}).data, status=status.HTTP_201_CREATED)


class JobDetailView(generics.RetrieveUpdateDestroyAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = JobListingSerializer

    def get_queryset(self):
        user = self.request.user
        if user.role == Role.BUSINESS:
            return JobListing.objects.filter(business__user=user)
        if user.role == Role.ADMIN:
            return JobListing.objects.all()
        return _worker_jobs(user)

    def retrieve(self, request, *args, **kwargs):
        if request.user.role == Role.WORKER and not self.get_queryset().filter(pk=kwargs.get("pk")).exists() \
                and _programme_list_only(request.user, kwargs.get("pk")):
            return Response({"error": "programme_list_only", "detail": PROGRAMME_LIST_ONLY},
                            status=status.HTTP_404_NOT_FOUND)
        return super().retrieve(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        from placements.days import refused
        refusal = refused(instance, request.user.role, "edit")  # a generated placement day keeps the seat's terms
        if refusal is not None:
            return refusal
        write_ser = JobListingCreateSerializer(instance, data=request.data, partial=partial)
        write_ser.is_valid(raise_exception=True)
        if instance.status == JobListingStatus.PUBLISHED and request.user.role == Role.BUSINESS:
            from jobs.support_check import guard_job
            v = write_ser.validated_data
            refused = guard_job(request, instance, day=v.get("work_date"), wage=v.get("wage_amount"),
                                workers=v.get("num_workers_needed"))
            if refused is not None:
                return refused
        instance = write_ser.save(version=instance.version + 1)
        if instance.status == JobListingStatus.PUBLISHED:
            _refresh_programme(instance, request.user)
        return Response(JobListingSerializer(instance, context={"request": request}).data)

    def perform_destroy(self, instance):
        from rest_framework.exceptions import ValidationError
        from placements.days import refusal
        message = refusal(instance, self.request.user.role, "edit")  # a generated day is FILLED, never a draft
        if message is not None:
            raise ValidationError(message)
        if instance.status != JobListingStatus.DRAFT:
            raise ValidationError("يمكن حذف المسودات فقط.")
        instance.delete()


class JobSubmitView(APIView):
    """Move a DRAFT listing to PENDING_REVIEW for publishing."""
    permission_classes = [IsVerifiedBusiness]

    def post(self, request, pk):
        try:
            job = JobListing.objects.get(pk=pk, business__user=request.user)
        except JobListing.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        if not job.can_transition_to(JobListingStatus.PENDING_REVIEW):
            return Response(
                {"detail": f"لا يمكن إرسال فرصة عمل حالتها «{job.get_status_display()}» للمراجعة."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        from jobs.support_check import guard_job
        refused = guard_job(request, job)
        if refused is not None:
            return refused
        job.status = JobListingStatus.PENDING_REVIEW
        job.save(update_fields=["status"])
        return Response(JobListingSerializer(job, context={"request": request}).data)


PAST_DAY = "مضى يوم هذه الفرصة. عدّل تاريخها ثم انشرها."  # a draft kept past its day: workers would never see it


class JobPublishView(APIView):
    permission_classes = [IsVerifiedBusiness]

    def post(self, request, pk):
        try:
            job = JobListing.objects.get(pk=pk, business__user=request.user)
        except JobListing.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        from placements.days import refused
        refusal = refused(job, request.user.role, "edit")  # a generated day is FILLED, and FILLED may go back to PUBLISHED
        if refusal is not None:
            return refusal

        if not job.can_transition_to(JobListingStatus.PUBLISHED):
            return Response(
                {"detail": f"لا يمكن نشر فرصة عمل حالتها «{job.get_status_display()}»."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if job.work_date < timezone.localdate():
            return Response({"detail": PAST_DAY}, status=status.HTTP_400_BAD_REQUEST)

        if job.is_funded:
            from funding.models import FundingAllocation
            has_allocation = FundingAllocation.objects.filter(
                job_listing=job, status__in=["RESERVED", "ALLOCATED"]
            ).exists()
            if not has_allocation:
                return Response(
                    {"detail": "فرصة العمل الممولة تحتاج تخصيص تمويل معتمد قبل النشر."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        from jobs.support_check import guard_job
        refused = guard_job(request, job)
        if refused is not None:
            return refused
        job.status = JobListingStatus.PUBLISHED
        job.published_at = timezone.now()
        job.save(update_fields=["status", "published_at"])
        _refresh_programme(job, request.user)
        opportunities.announce(job)
        return Response(JobListingSerializer(job, context={"request": request}).data)


def _admin_audit(request, action, job, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=request.user, action=action, model_name="JobListing", object_id=str(job.pk),
                              details=details, ip_address=client_ip(request))


def _notify_business(job, notification_type, title, body):
    """In-app notification to the business; opens the job's applicants in the app.
    A failed notification must not undo the admin's action: it gets its own savepoint."""
    from notifications.models import Notification
    try:
        with transaction.atomic():
            Notification.objects.create(recipient=job.business.user, notification_type=notification_type,
                                        title=title, body=body, related_model="JobListing", related_id=str(job.pk))
    except Exception:
        logger.exception("Business notification %s not created for job %s", notification_type, job.pk)


class AdminBusinessJobsView(APIView):
    """admin/businesses/<profile id>/jobs/ — the business's jobs (GET), or a new job on its behalf (POST).

    POST uses exactly the business's own create rules: a verified, active business and the same
    JobListingCreateSerializer validation. The job is a draft; publishing goes through
    admin/jobs/<id>/publish/. Audited, and the business is notified in the app.
    """
    permission_classes = [IsAdminRole]

    def _business(self, pk):
        from accounts.models import BusinessProfile
        try:
            return BusinessProfile.objects.select_related("user").get(pk=pk)
        except BusinessProfile.DoesNotExist:
            return None

    def get(self, request, pk):
        business = self._business(pk)
        if business is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        from placements.days import exclude_generated
        jobs = exclude_generated(JobListing.objects.filter(business=business)).select_related("business").order_by("-created_at")
        return Response(JobListingSerializer(jobs, many=True, context={"request": request}).data)

    @transaction.atomic
    def post(self, request, pk):
        from accounts.models import VerificationStatus
        from notifications.models import NotificationType

        business = self._business(pk)
        if business is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        # Same gate as IsVerifiedBusiness on the business's own create.
        if business.verification_status != VerificationStatus.APPROVED or not business.user.is_active:
            return Response({"detail": "المنشأة غير موثّقة أو حسابها غير مفعّل، فلا يمكن إضافة فرص عمل لها."},
                            status=status.HTTP_403_FORBIDDEN)
        write_ser = JobListingCreateSerializer(data=request.data, context={"business": business})
        write_ser.is_valid(raise_exception=True)
        refused = _support_guard(request, business, write_ser.validated_data)
        if refused is not None:
            return refused
        job = write_ser.save(business=business)  # status DRAFT (model default)
        from jobs.support_check import bind
        bind(request, job)
        _admin_audit(request, "job_created_by_admin", job, on_behalf_of_business=business.pk,
                     note=f"created by admin on behalf of business {business.pk}")
        _notify_business(job, NotificationType.JOB_CREATED_BY_ADMIN, f"أضاف مشرف وَثْب فرصة عمل باسمك: {job.title}",
                         f"فرصة عمل يوم {ar_date(job.work_date)} محفوظة كمسودة في «فرص العمل». راجعها، وتُنشر بموافقتك.")
        return Response(JobListingSerializer(job, context={"request": request}).data, status=status.HTTP_201_CREATED)


class AdminJobPublishView(APIView):
    """POST admin/jobs/<id>/publish/ {"expected_version": n, "reason": "..."} — an admin publishes a job on
    behalf of its business (the owner cannot press «نشر فرصة العمل» themselves).

    Same rules as the business's own publish: a verified, active business, a DRAFT or PENDING_REVIEW job,
    and approved funding for a funded job. expected_version must match, so only the terms the admin
    confirmed with the business are published. The audit log records who published it and for whom.
    """
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def post(self, request, pk):
        from accounts.models import VerificationStatus

        try:
            job = JobListing.objects.select_for_update().select_related("business__user").get(pk=pk)
        except JobListing.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        expected = request.data.get("expected_version")
        if expected is None or str(expected) != str(job.version):
            return Response(
                {"detail": "تغيّرت شروط فرصة العمل أو لم تُحدَّد نسختها. راجع الشروط من جديد قبل النشر.",
                 "version": job.version},
                status=status.HTTP_409_CONFLICT,
            )
        business = job.business
        if business.verification_status != VerificationStatus.APPROVED:
            return Response({"detail": "المنشأة غير موثّقة، فلا يمكن نشر فرص عملها."}, status=status.HTTP_400_BAD_REQUEST)
        if not business.user.is_active:
            return Response({"detail": "حساب المنشأة غير مفعّل."}, status=status.HTTP_400_BAD_REQUEST)
        if job.status not in (JobListingStatus.DRAFT, JobListingStatus.PENDING_REVIEW):
            return Response({"detail": f"لا يمكن نشر فرصة عمل حالتها «{job.get_status_display()}»."},
                            status=status.HTTP_400_BAD_REQUEST)
        if job.work_date < timezone.localdate():
            return Response({"detail": PAST_DAY}, status=status.HTTP_400_BAD_REQUEST)
        if job.is_funded:
            from funding.models import FundingAllocation
            if not FundingAllocation.objects.filter(job_listing=job, status__in=["RESERVED", "ALLOCATED"]).exists():
                return Response({"detail": "فرصة العمل الممولة تحتاج تخصيص تمويل معتمد قبل النشر."},
                                status=status.HTTP_400_BAD_REQUEST)

        from jobs.support_check import guard_job
        refused = guard_job(request, job)
        if refused is not None:
            return refused
        previous = job.status
        # The same path as the business's own button: DRAFT → PENDING_REVIEW → PUBLISHED.
        if job.status == JobListingStatus.DRAFT:
            job.status = JobListingStatus.PENDING_REVIEW
        job.status = JobListingStatus.PUBLISHED
        job.published_at = timezone.now()
        job.save(update_fields=["status", "published_at"])
        _refresh_programme(job, request.user)
        _admin_audit(request, "job_published_by_admin", job, on_behalf_of_business=business.pk,
                     previous_status=previous, version=job.version, reason=str(request.data.get("reason", ""))[:300])
        from notifications.models import NotificationType
        _notify_business(job, NotificationType.JOB_PUBLISHED_BY_ADMIN, f"نشر مشرف وَثْب فرصة عملك: {job.title}",
                         f"فرصة عمل يوم {ar_date(job.work_date)} منشورة الآن ويراها العمال. تابع المتقدمين من «فرص العمل».")
        opportunities.announce(job)
        return Response(JobListingSerializer(job, context={"request": request}).data)


def cancel_job(job, reason):
    """«إلغاء فرصة العمل» by its business or an admin (also from a report): open applications and offers
    and accepted tasks that have not started are cancelled, and those workers are told."""
    with transaction.atomic():
        job.status = JobListingStatus.CANCELLED
        job.cancellation_reason = reason
        job.save(update_fields=["status", "cancellation_reason"])

        # Capture workers to notify before bulk update changes statuses.
        workers_to_notify = list(
            job.applications
            .filter(status__in=[ApplicationStatus.PENDING, ApplicationStatus.OFFERED])
            .select_related("worker")
            .values_list("worker", flat=True)
        )

        # Cancel pending/offered applications.
        job.applications.filter(
            status__in=[ApplicationStatus.PENDING, ApplicationStatus.OFFERED]
        ).update(status=ApplicationStatus.CANCELLED)

        # Cancel accepted assignments (work hasn't started yet).
        from assignments.models import Assignment, AssignmentStatus
        Assignment.objects.filter(
            job=job,
            status__in=[AssignmentStatus.OFFERED, AssignmentStatus.ACCEPTED]
        ).update(status=AssignmentStatus.CANCELLED)

        # Notify affected workers.
        from accounts.models import User as AccountUser
        for worker in AccountUser.objects.filter(pk__in=workers_to_notify):
            _notify_worker(worker, "JOB_CANCELLED", job)


class JobCancelView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        user = request.user
        if user.role == Role.BUSINESS:
            qs = JobListing.objects.filter(pk=pk, business__user=user)
        elif user.role == Role.ADMIN:
            qs = JobListing.objects.filter(pk=pk)
        else:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)

        try:
            job = qs.get()
        except JobListing.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        from placements.days import refused
        refusal = refused(job, user.role)  # a generated placement day: never cancelled one by one
        if refusal is not None:
            return refusal

        if not job.can_transition_to(JobListingStatus.CANCELLED):
            return Response(
                {"detail": f"لا يمكن إلغاء فرصة عمل حالتها «{job.get_status_display()}»."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        reason = request.data.get("reason", "").strip()
        if not reason:
            return Response({"detail": "يجب ذكر السبب."}, status=status.HTTP_400_BAD_REQUEST)

        cancel_job(job, reason)

        return Response(JobListingSerializer(job, context={"request": request}).data)


class JobCloneView(APIView):
    """Clone an existing job listing as a new DRAFT owned by the same business."""
    permission_classes = [IsVerifiedBusiness]

    def post(self, request, pk):
        try:
            original = JobListing.objects.get(pk=pk, business__user=request.user)
        except JobListing.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        clone = JobListing(
            business=original.business,
            title=original.title,
            description=original.description,
            location_address=original.location_address,
            location_city=original.location_city,
            work_date=original.work_date,
            start_time=original.start_time,
            end_time=original.end_time,
            num_workers_needed=original.num_workers_needed,
            wage_amount=original.wage_amount,
            wage_currency=original.wage_currency,
            wage_basis=original.wage_basis,
            payment_method=PaymentMethod.JAWWAL_PAY,  # new jobs: Jawwal Pay only
            required_skills=original.required_skills,
            attendance_requirements=original.attendance_requirements,
            cancellation_policy=original.cancellation_policy,
            additional_conditions=original.additional_conditions,
            is_funded=original.is_funded,
            status=JobListingStatus.DRAFT,
        )
        clone.save()
        return Response(JobListingSerializer(clone, context={"request": request}).data, status=status.HTTP_201_CREATED)


class JobCategoryListView(APIView):
    """The active sectors (jobs.Category, the admin's list) with their Arabic labels: the apps never write the list.
    "default" marks the sector the opportunity form starts on: the business's own (an admin passes
    ?business=<profile id> when acting for one); OTHER when it has none or it was stopped."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from accounts.models import BusinessProfile
        business = getattr(request.user, "business_profile", None) if request.user.role == Role.BUSINESS else None
        if request.user.role == Role.ADMIN and str(request.query_params.get("business", "")).isdigit():
            business = BusinessProfile.objects.filter(pk=request.query_params["business"]).first()
        active = categories.codes(active_only=True)
        own = business.category if business is not None and business.category in active else categories.OTHER
        return Response([{**o, "default": o["value"] == own} for o in categories.options()])


class JobApplicationListView(generics.ListAPIView):
    permission_classes = [IsBusiness]
    serializer_class = JobApplicationSerializer
    pagination_class = ApplicantsPagination

    def get_queryset(self):
        try:
            job = JobListing.objects.get(pk=self.kwargs["pk"], business__user=self.request.user)
        except JobListing.DoesNotExist:
            return JobApplication.objects.none()
        return applicants_for(job, self.request.user)


def applicants_for(job, business_user):
    """A job's applications in the business's order (and an admin's acting for it)."""
    from django.db.models import Count, Q
    from django.utils import timezone
    # «الأقل أيامًا هذا الشهر» first: paid days the worker confirmed (VERIFIED_PAID), by work date in
    # this Gaza month. Not the optional attendance button, which many never press.
    month_start = timezone.localdate().replace(day=1)
    return (
        exclude_blocked_applicants(JobApplication.objects.filter(job=job), business_user)
        .select_related("worker", "worker__worker_profile", "job", "assignment")
        .annotate(
            paid_days_this_month=Count(
                "worker__assignments",
                filter=Q(
                    worker__assignments__wage_obligation__status="VERIFIED_PAID",
                    worker__assignments__job__work_date__gte=month_start,
                ),
                distinct=True,
            )
        )
        .order_by("paid_days_this_month", "applied_at")
    )


class WorkerApplicationListView(generics.ListAPIView):
    """Worker's own applications across all jobs."""
    permission_classes = [IsWorker]
    serializer_class = JobApplicationSerializer
    pagination_class = ApplicantsPagination

    def get_queryset(self):
        from placements.days import exclude_generated
        return (
            exclude_generated(JobApplication.objects.filter(worker=self.request.user), "job__")
            .select_related("worker", "worker__worker_profile", "job", "assignment")
            .order_by("-applied_at")
        )


WORKER_NOT_VERIFIED = "لا يمكنك التقدّم لفرص العمل قبل توثيق حسابك. سيراجع فريق وَثْب حسابك ويوثّقه قريبًا."


class JobApplyView(APIView):
    """A worker applies to a published job. Only a verified worker (verified by the admin) may apply.
    The refusal is a 400 so the apps already in use show its Arabic detail as is."""
    permission_classes = [IsWorker]

    def post(self, request, pk):
        if not request.user.is_verified:
            return Response({"error": "worker_not_verified", "detail": WORKER_NOT_VERIFIED},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            job = _worker_jobs(request.user).get(pk=pk)
        except JobListing.DoesNotExist:
            if _programme_list_only(request.user, pk):
                return Response({"error": "programme_list_only", "detail": PROGRAMME_LIST_ONLY},
                                status=status.HTTP_400_BAD_REQUEST)
            return Response({"detail": "فرصة العمل غير موجودة أو غير متاحة."}, status=status.HTTP_404_NOT_FOUND)

        if job.work_date < timezone.localdate() and not job.business.is_test:
            return Response({"detail": "مضى يوم هذه الفرصة، فلا يمكن التقدّم لها."}, status=status.HTTP_400_BAD_REQUEST)

        if JobApplication.objects.filter(job=job, worker=request.user).exists():
            return Response({"detail": "لقد تقدّمت لفرصة العمل هذه مسبقاً."}, status=status.HTTP_409_CONFLICT)

        app = JobApplication.objects.create(
            job=job,
            worker=request.user,
            cover_note=request.data.get("cover_note", ""),
            terms_at_apply=job.material_terms_snapshot(),
        )
        return Response(JobApplicationSerializer(app).data, status=status.HTTP_201_CREATED)


class ApplicationActionView(APIView):
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk, app_id):
        user = request.user

        if user.role == Role.BUSINESS:
            try:
                job = JobListing.objects.get(pk=pk, business__user=user)
                app = JobApplication.objects.get(pk=app_id, job=job)
            except (JobListing.DoesNotExist, JobApplication.DoesNotExist):
                return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
            error = decide_application(job, app, request.data.get("action"))
            if error:
                return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
            return Response(JobApplicationSerializer(app).data)

        elif user.role == Role.WORKER:
            try:
                app = JobApplication.objects.get(pk=app_id, job__pk=pk, worker=user)
            except JobApplication.DoesNotExist:
                return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

            action_name = request.data.get("action")
            if action_name == "withdraw":
                if app.status not in (ApplicationStatus.PENDING, ApplicationStatus.OFFERED):
                    return Response({"detail": "لا يمكن سحب الطلب في هذه المرحلة."}, status=status.HTTP_400_BAD_REQUEST)
                with transaction.atomic():
                    app.status = ApplicationStatus.WITHDRAWN
                    app.save(update_fields=["status"])
                    _close_open_offer(app, "DECLINED")
                return Response(JobApplicationSerializer(app).data)
            else:
                return Response({"detail": "يمكن للعامل سحب طلبه فقط."}, status=status.HTTP_400_BAD_REQUEST)

        return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)

    def delete(self, request, pk, app_id):
        try:
            app = JobApplication.objects.get(pk=app_id, job__pk=pk, worker=request.user)
        except JobApplication.DoesNotExist:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)

        if app.status not in (ApplicationStatus.PENDING,):
            return Response({"detail": "لا يمكن الحذف في هذه المرحلة."}, status=status.HTTP_400_BAD_REQUEST)
        app.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def decide_application(job, app, action_name):
    """The business's «عرض فرصة العمل» (offer) or «رفض» on an application, the same for the business and for an admin
    acting on its behalf. Returns an Arabic error, or None. No offer once the opportunity has all its workers (the
    worker's acceptance checks the same, with the job locked)."""
    if action_name == "offer":
        if app.status != ApplicationStatus.PENDING:
            return "الطلب ليس قيد الانتظار."
        with transaction.atomic():
            locked = JobListing.objects.select_for_update().get(pk=job.pk)
            if locked.places_taken() >= locked.num_workers_needed:
                return "اكتمل عدد العمال المطلوب لفرصة العمل هذه."
            app.status = ApplicationStatus.OFFERED
            app.reviewed_at = timezone.now()
            app.save(update_fields=["status", "reviewed_at"])
            from assignments.models import Assignment, AssignmentStatus
            assignment, created = Assignment.objects.get_or_create(
                job=job,
                worker=app.worker,
                defaults={
                    "application": app,
                    "terms_snapshot": {},
                    "status": AssignmentStatus.OFFERED,
                },
            )
            if not created:
                assignment.status = AssignmentStatus.OFFERED
                assignment.save(update_fields=["status"])
        _notify_worker(app.worker, "JOB_OFFER", job)
        return None
    if action_name == "reject":
        if app.status not in (ApplicationStatus.PENDING, ApplicationStatus.OFFERED):
            return "لا يمكن الرفض في هذه المرحلة."
        with transaction.atomic():
            app.status = ApplicationStatus.REJECTED
            app.reviewed_at = timezone.now()
            app.save(update_fields=["status", "reviewed_at"])
            # «سحب العرض»: the offer must not stay acceptable.
            _close_open_offer(app, "CANCELLED", "سحب صاحب العمل العرض.")
        _notify_worker(app.worker, "APPLICATION_REJECTED", job)
        return None
    return "الإجراء غير صالح. الخيارات: offer أو reject."


class AdminJobApplicationsView(generics.ListAPIView):
    """GET admin/jobs/<id>/applications/: the applicants of a business's opportunity, as the business sees them
    (the same order: fewest paid days this month first; workers the business blocked left out)."""
    permission_classes = [IsAdminRole]
    serializer_class = JobApplicationSerializer
    pagination_class = ApplicantsPagination

    def get_queryset(self):
        job = JobListing.objects.filter(pk=self.kwargs["pk"]).select_related("business__user").first()
        if job is None:
            return JobApplication.objects.none()
        return applicants_for(job, job.business.user)


class AdminApplicationActionView(APIView):
    """PATCH admin/jobs/<id>/applications/<app id>/ {"action": "offer"|"reject"}: the admin decides on the business's
    behalf, under exactly its rules (decide_application). Audited (actor: the admin, on behalf of the business), and
    the business is notified."""
    permission_classes = [IsAdminRole]

    def patch(self, request, pk, app_id):
        from notifications.models import NotificationType
        job = JobListing.objects.filter(pk=pk).select_related("business__user").first()
        app = JobApplication.objects.filter(pk=app_id, job=job).select_related("worker__worker_profile").first() \
            if job else None
        if app is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        action_name = request.data.get("action")
        error = decide_application(job, app, action_name)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
        _admin_audit(request, f"application_{action_name}_by_admin", job, on_behalf_of_business=job.business_id,
                     application_id=str(app.pk), worker_id=str(app.worker_id))
        name = getattr(getattr(app.worker, "worker_profile", None), "full_name", "") or "عامل"
        done = "عرض مشرف وَثْب فرصة العمل على" if action_name == "offer" else "رفض مشرف وَثْب طلب"
        _notify_business(job, NotificationType.APPLICANT_DECIDED_BY_ADMIN, f"{done} {name}: {job.title}",
                         f"{done} {name} نيابة عنكم، لفرصة عمل يوم {ar_date(job.work_date)}. التفاصيل في «طلبات التقدّم».")
        return Response(JobApplicationSerializer(app).data)


def _close_open_offer(app, new_status, reason=""):
    """An offer still waiting for the worker ends with its application (rejected or withdrawn)."""
    from assignments.models import Assignment, AssignmentStatus
    fields = {"status": getattr(AssignmentStatus, new_status)}
    if new_status == "CANCELLED":
        fields.update(cancelled_at=timezone.now(), cancellation_reason=reason)
    Assignment.objects.filter(job=app.job, worker=app.worker, status=AssignmentStatus.OFFERED).update(**fields)


def _notify_worker(worker, notification_type, job):
    """A failed notification must not undo the action: it gets its own savepoint."""
    try:
        from notifications.models import Notification
        titles = {
            "JOB_OFFER": f"اختارك صاحب العمل: {job.title}",
            "APPLICATION_REJECTED": f"تم رفض طلبك: {job.title}",
            "JOB_CANCELLED": f"تم إلغاء فرصة العمل: {job.title}",
        }
        bodies = {
            "JOB_OFFER": f"اختارتك {job.business.legal_name} للعمل في '{job.title}' بتاريخ {ar_date(job.work_date)}. راجع الشروط وأكّد حضورك من «طلباتي».",
            "APPLICATION_REJECTED": f"تم رفض طلبك لفرصة العمل '{job.title}'.",
            "JOB_CANCELLED": f"أُلغيت فرصة العمل '{job.title}' بتاريخ {ar_date(job.work_date)}.",
        }
        with transaction.atomic():
            Notification.objects.create(
                recipient=worker,
                notification_type=notification_type,
                title=titles.get(notification_type, ""),
                body=bodies.get(notification_type, ""),
                related_model="JobListing",
                related_id=str(job.id),
            )
    except Exception:
        logger.exception("Job notification %s not created for job %s", notification_type, job.pk)


def _support_guard(request, business, data):
    """Before a new opportunity: refused once if it will not be supported on a reserved day (jobs.support_check)."""
    from jobs.support_check import guard
    return guard(request, business, data.get("work_date"), data.get("wage_amount"), data.get("num_workers_needed"))


def _refresh_programme(job, actor):
    """A published opportunity of a business in an institution programme, for a day within it, is a
    supported one (programmes). Checked again if a published opportunity's date is edited."""
    from programmes.services import programme_for, audit
    programme = programme_for(job.business, job.work_date, job=job)
    if job.programme_id != (programme.pk if programme else None):
        job.programme = programme
        job.save(update_fields=["programme"])
        audit(actor, "job_programme_set", "JobListing", job.pk, programme_id=programme.pk if programme else None)
