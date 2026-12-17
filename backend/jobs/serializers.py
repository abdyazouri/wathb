from django.db.models import Count, Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import serializers
from jobs import categories
from jobs.models import JobListing, JobApplication
from yawmiyati.money import format_money


class JobListingSerializer(serializers.ModelSerializer):
    business_name = serializers.CharField(source="business.legal_name", read_only=True)
    business_verification_status = serializers.CharField(source="business.verification_status", read_only=True)
    business_track_record = serializers.SerializerMethodField()
    wage_display = serializers.SerializerMethodField()
    is_new = serializers.SerializerMethodField()
    programme_note = serializers.SerializerMethodField()
    support = serializers.SerializerMethodField()

    class Meta:
        model = JobListing
        fields = [
            "id", "business_name", "business_verification_status", "business_track_record",
            "category",
            "title", "description", "location_address", "location_city",
            "work_date", "start_time", "end_time", "num_workers_needed",
            "required_skills", "wage_amount", "wage_currency", "wage_basis",
            "wage_display", "payment_method",
            "attendance_requirements", "cancellation_policy", "additional_conditions",
            "thumbnail_url",
            "status", "is_funded", "is_new", "published_at", "version", "created_at", "programme_note", "support",
        ]
        read_only_fields = ["id", "business_name", "business_verification_status",
                            "business_track_record", "status", "is_new", "published_at", "version", "created_at",
                            "programme_note", "support"]

    def get_programme_note(self, obj):
        """Workers: «هذه الفرصة مدعومة من …» on an opportunity of an OPEN institution programme; otherwise null.
        Its business and the admins: «مدعومة …» or «غير مدعومة: …» (jobs.support_check.label), drawn by today's apps
        where they draw this line."""
        if self._sees_support(obj):
            found = self._support(obj)
            return found["text"] if found else None
        from programmes.services import supported_note
        return supported_note(obj)

    def get_support(self, obj):
        """{"supported", "text"} for its business and the admins (null for others, and where no programme concerns
        the opportunity)."""
        return self._support(obj) if self._sees_support(obj) else None

    def _sees_support(self, obj):
        from accounts.models import Role
        user = getattr(self.context.get("request"), "user", None)
        if user is None or not user.is_authenticated:
            return False
        return user.role == Role.ADMIN or (user.role == Role.BUSINESS and obj.business.user_id == user.pk)

    def _support(self, obj):
        cache = self.__dict__.setdefault("_support_cache", {})
        if obj.pk not in cache:
            from jobs.support_check import label
            cache[obj.pk] = label(obj)
        return cache[obj.pk]

    def get_is_new(self, obj):
        if not obj.published_at:
            return False
        return (timezone.now() - obj.published_at).total_seconds() < 86400

    def get_wage_display(self, obj):
        return f"{format_money(obj.wage_amount)} / {obj.get_wage_basis_display()}"

    def get_business_track_record(self, obj):
        """Paid days, and those paid on time: the payment date of the confirmed declaration (acknowledged by the
        worker, or verified by the admin) on or before the wage's due date. Not updated_at, which any save moves."""
        from wages.models import PaymentDeclaration, PaymentDeclarationStatus, WageObligation, WageObligationStatus
        from yawmiyati.money import track_record_label
        paid_on_time = PaymentDeclaration.objects.filter(
            wage_obligation=OuterRef("pk"),
            status__in=[PaymentDeclarationStatus.ACKNOWLEDGED, PaymentDeclarationStatus.VERIFIED],
            payment_date__lte=OuterRef("due_date"),
        )
        agg = WageObligation.objects.filter(
            assignment__job__business=obj.business,
            status=WageObligationStatus.VERIFIED_PAID,
        ).annotate(paid_on_time=Exists(paid_on_time)).aggregate(
            total_paid=Count("id"),
            on_time=Count("id", filter=Q(paid_on_time=True)),
        )
        total, on_time = agg["total_paid"], agg["on_time"]
        return {"label": track_record_label(total, on_time), "total_paid_days": total, "on_time_days": on_time}


class JobListingCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobListing
        fields = [
            "category",
            "title", "description", "location_address", "location_city",
            "work_date", "start_time", "end_time", "num_workers_needed",
            "required_skills", "wage_amount", "wage_currency", "wage_basis",
            "attendance_requirements", "cancellation_policy", "additional_conditions",
            "is_funded",
        ]

    def validate_wage_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("يجب أن يكون الأجر أكبر من صفر.")
        return value

    def validate_work_date(self, value):
        """No past dates (Gaza time), on create and on edit."""
        from django.utils import timezone
        if value < timezone.localdate():
            raise serializers.ValidationError("لا يمكن أن يكون تاريخ العمل في الماضي. اختر اليوم أو يومًا بعده.")
        return value

    def validate(self, attrs):
        start = attrs.get("start_time")
        end = attrs.get("end_time")
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "يجب أن يكون وقت الانتهاء بعد وقت البدء."})
        business = self.context.get("business") or getattr(self.instance, "business", None)
        if "category" not in self.initial_data and business is not None:
            # No sector sent (an app before the sector picker, or a client that leaves it to the server): the sector
            # of the programme the business is in on that day, else the business's own, else OTHER. On an edit, only
            # when the date moves into a programme of another sector.
            day = attrs.get("work_date", getattr(self.instance, "work_date", None))
            programme = programme_sector(business, day)
            if self.instance is None:
                own = business.category if categories.choosable(business.category) else categories.OTHER
                attrs["category"] = programme or own
            elif programme and programme != self.instance.category:
                attrs["category"] = programme
        # A new or changed category: an active one (a stopped one stays on the opportunities that have it).
        if "category" in attrs and attrs["category"] != getattr(self.instance, "category", None) \
                and not categories.choosable(attrs["category"]):
            raise serializers.ValidationError({"category": "هذا القطاع غير متاح لفرص العمل الجديدة. اختر قطاعًا آخر."})
        error = sector_error(business, attrs.get("category", getattr(self.instance, "category", categories.OTHER)),
                             attrs.get("work_date", getattr(self.instance, "work_date", None)))
        if error:
            raise serializers.ValidationError({"category": error})
        return attrs


def programme_sector(business, work_date):
    """The active sector of the programme the business is in on that day, or None."""
    if business is None or work_date is None:
        return None
    from programmes.models import ProgrammeBusiness
    for m in ProgrammeBusiness.objects.filter(business=business).select_related("programme"):
        sector = m.programme.category
        if m.covers(work_date) and sector and categories.choosable(sector):
            return sector
    return None


def sector_error(business, category, work_date):
    """A supported opportunity must be of its programme's sector: a business in a programme on that day posts in the
    programme's sector. An Arabic error, or None."""
    if business is None or work_date is None:
        return None
    from programmes.models import ProgrammeBusiness
    for m in ProgrammeBusiness.objects.filter(business=business).select_related("programme"):
        sector = m.programme.category
        if m.covers(work_date) and sector and sector != category:
            label = categories.label(sector)
            return (f"أيام برنامج «{m.programme.name}» مدعومة لفرص العمل من قطاع «{label}» فقط. "
                    f"اختر قطاع «{label}» لهذه الفرصة.")
    return None


class JobApplicationSerializer(serializers.ModelSerializer):
    worker_email = serializers.EmailField(source="worker.email", read_only=True, allow_null=True, default=None)
    worker_name = serializers.SerializerMethodField()
    worker_phone = serializers.CharField(source="worker.phone", read_only=True)
    worker_is_verified = serializers.BooleanField(source="worker.is_verified", read_only=True)
    worker_reliability = serializers.SerializerMethodField()
    job_title = serializers.CharField(source="job.title", read_only=True)
    assignment_id = serializers.SerializerMethodField()
    assignment_status = serializers.SerializerMethodField()

    class Meta:
        model = JobApplication
        fields = [
            "id", "job", "job_title",
            "worker_email", "worker_name", "worker_phone", "worker_is_verified",
            "worker_reliability",
            "status", "cover_note", "applied_at", "reviewed_at",
            "assignment_id", "assignment_status",
        ]
        read_only_fields = [
            "id", "job", "job_title",
            "worker_email", "worker_name", "worker_phone", "worker_is_verified",
            "worker_reliability",
            "status", "applied_at", "reviewed_at",
            "assignment_id", "assignment_status",
        ]

    def get_worker_name(self, obj):
        try:
            return obj.worker.worker_profile.full_name
        except Exception:
            return None

    def get_assignment_id(self, obj):
        try:
            return str(obj.assignment.id)
        except Exception:
            return None

    def get_assignment_status(self, obj):
        try:
            return obj.assignment.status
        except Exception:
            return None

    def get_worker_reliability(self, obj):
        from assignments.models import AttendanceRecord, AttendanceStatus
        month_start = timezone.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        attended = AttendanceRecord.objects.filter(
            assignment__worker=obj.worker,
            status=AttendanceStatus.CONFIRMED,
            work_date__gte=month_start.date(),
        ).count()
        no_show = AttendanceRecord.objects.filter(
            assignment__worker=obj.worker,
            status=AttendanceStatus.DISPUTED,
            work_date__gte=month_start.date(),
        ).count()
        if attended == 0 and no_show == 0:
            return {"label": "جديد", "attended": 0, "no_show": 0}
        return {
            "label": f"حضر {attended} · غاب {no_show} (هذا الشهر)",
            "attended": attended,
            "no_show": no_show,
        }
