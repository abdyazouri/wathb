"""Placements, phase 1 (docs/PLACEMENTS.md, section 7): a worker's structured qualification, the admin-managed list of
specialities, the two consents and the per-programme document check.

Trust has three visible levels and never a score: DECLARED (the worker typed it), DOCUMENT_CHECKED (a MANAGER or ME
member of the institution, or the Wathb admin, saw the certificate and marked it checked, per programme, with who and
when; it never depends on an uploaded file) and PROVEN_BY_WORK (verified days in the same category, a count).
Nothing here orders or ranks workers. National ID is still not collected."""
import os
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Speciality(models.Model):
    """A field of qualification, managed by the admin (placements.admin_api), the same shape as jobs.Category. Records
    keep the code; a stopped speciality is left out of new choices and old records still show it. category: the
    jobs.Category code whose verified days count as proof by work for this speciality (empty: none)."""

    code = models.CharField(max_length=20, unique=True, editable=False)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    category = models.CharField(max_length=20, blank=True, default="", db_default="",
                                help_text="A jobs.Category code: its verified days prove this speciality by work.")
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "pk"]
        verbose_name_plural = "specialities"

    def __str__(self):
        return f"{self.code} ({self.name_ar})"


class EducationLevel(models.TextChoices):
    NONE = "NONE", "بلا شهادة"
    VOCATIONAL = "VOCATIONAL", "تدريب مهني"
    DIPLOMA = "DIPLOMA", "دبلوم"
    BACHELOR = "BACHELOR", "بكالوريوس"
    POSTGRADUATE = "POSTGRADUATE", "دراسات عليا"


def _document_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"qualifications/{instance.worker_id}/{uuid.uuid4()}{ext}"


class WorkerQualification(models.Model):
    """One per worker, all of it optional. The reference is a past host; when its phone belongs to a Wathb business
    account the institution sees it as linked (placements.services.reference_business), never the number itself.
    The document is stored as payment evidence files are (MEDIA_ROOT) and uploaded only while
    QUALIFICATION_DOCUMENTS_ENABLED is on and the worker has given the document consent."""

    worker = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="qualification")
    education_level = models.CharField(max_length=15, choices=EducationLevel.choices, default=EducationLevel.NONE,
                                       db_default=EducationLevel.NONE)
    speciality = models.ForeignKey(Speciality, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="qualifications")
    graduation_year = models.PositiveSmallIntegerField(null=True, blank=True,
                                                       validators=[MinValueValidator(1950), MaxValueValidator(2100)])
    years_experience = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(60)])
    syndicate_name = models.CharField(max_length=200, blank=True, default="", db_default="")
    syndicate_number = models.CharField(max_length=60, blank=True, default="", db_default="")
    reference_name = models.CharField(max_length=200, blank=True, default="", db_default="")
    reference_phone = models.CharField(max_length=20, blank=True, default="", db_default="",
                                       help_text="E.164 when it is a Palestinian mobile; shown to nobody but the worker.")
    document = models.FileField(upload_to=_document_upload_path, blank=True, default="")
    document_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    document_content_type = models.CharField(max_length=100, blank=True, default="", db_default="")
    document_size = models.PositiveBigIntegerField(null=True, blank=True)
    document_uploaded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Qualification of {self.worker_id}"

    @property
    def has_document(self):
        return bool(self.document)


class ConsentKind(models.TextChoices):
    """The two consents of section 7, separate from the versioned app consent (accounts.consent) and from each other.
    DOCUMENT_UPLOAD: before uploading a certificate (who may see it). CANDIDATE_VISIBILITY: to be visible to
    institutions as a candidate for their programmes' lists; off by default."""
    DOCUMENT_UPLOAD = "DOCUMENT_UPLOAD", "رفع المستند"
    CANDIDATE_VISIBILITY = "CANDIDATE_VISIBILITY", "الظهور للمؤسسات كمرشَّح"


class QualificationConsent(models.Model):
    """One record per answer: given (withdrawn_at empty) or withdrawn. The current state is the latest record of the
    kind (placements.services.consent_state). Records are never edited or deleted."""

    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="qualification_consents")
    kind = models.CharField(max_length=25, choices=ConsentKind.choices)
    text_version = models.PositiveSmallIntegerField(help_text="placements.consent: the text the worker saw.")
    given = models.BooleanField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["recorded_at", "pk"]

    def __str__(self):
        return f"{self.kind} {'given' if self.given else 'withdrawn'} by {self.worker_id}"


class QualificationCheck(models.Model):
    """DOCUMENT_CHECKED for one programme: a MANAGER or ME member of its institution, or the Wathb admin, saw the
    worker's certificate (outside the app, or the uploaded file once uploads are on) and marked the qualification
    checked. Who and when are kept; removing the mark deletes the row and is audited."""

    qualification = models.ForeignKey(WorkerQualification, on_delete=models.CASCADE, related_name="checks")
    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="qualification_checks")
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    checked_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=300, blank=True, default="", db_default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["qualification", "programme"],
                                               name="one_check_per_programme")]
        ordering = ["checked_at", "pk"]

    def __str__(self):
        return f"Check of {self.qualification_id} for programme {self.programme_id}"


# ── Phase 2: placements, applications, seats (docs/PLACEMENTS.md, section 8) ────────

class PlacementStatus(models.TextChoices):
    DRAFT = "DRAFT", "مسودة"
    PUBLISHED = "PUBLISHED", "منشورة"
    RUNNING = "RUNNING", "جارية"
    ENDED = "ENDED", "منتهية"
    CANCELLED = "CANCELLED", "ملغاة"


class PlacementApplicationStatus(models.TextChoices):
    PENDING = "PENDING", "قيد الانتظار"
    OFFERED = "OFFERED", "معروضة"
    REJECTED = "REJECTED", "مرفوضة"
    WITHDRAWN = "WITHDRAWN", "مسحوبة"


class SeatStatus(models.TextChoices):
    OFFERED = "OFFERED", "مقعد معروض"
    ACCEPTED = "ACCEPTED", "مقبول"
    ACTIVE = "ACTIVE", "نشط"
    PAUSED_UNPAID = "PAUSED_UNPAID", "متوقف: أجر متأخر"
    WITHDRAWN = "WITHDRAWN", "انسحب"
    TERMINATED = "TERMINATED", "أُنهي"
    COMPLETED = "COMPLETED", "مكتمل"


OPEN_SEAT_STATUSES = (SeatStatus.OFFERED, SeatStatus.ACCEPTED, SeatStatus.ACTIVE, SeatStatus.PAUSED_UNPAID)
HELD_SEAT_STATUSES = (SeatStatus.ACCEPTED, SeatStatus.ACTIVE, SeatStatus.PAUSED_UNPAID)  # one per worker at a time


class Placement(models.Model):
    """«فرصة عمل ممتدة»: one long opportunity a host posts inside a PLACEMENT programme. Its days are ordinary day
    records (JobListing + JobApplication + Assignment) the server generates one day ahead for each active seat
    (placements.days), linked back through JobListing.placement_seat. Hours are validated against the programme's
    caps; the wage is per day and the monthly figure is only ever computed for display."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="placements")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="placements",
                                 help_text="The host («الجهة المستضيفة»).")
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True, default="")
    speciality = models.ForeignKey(Speciality, on_delete=models.PROTECT, null=True, blank=True, related_name="placements")
    category = models.CharField(max_length=20, default="OTHER", help_text="A jobs.Category code.")
    location_address = models.CharField(max_length=500, blank=True, default="")
    location_city = models.CharField(max_length=100, blank=True, default="")
    start_date = models.DateField()
    end_date = models.DateField()
    working_weekdays = models.JSONField(default=list, help_text="Python weekdays (0 Monday .. 6 Sunday) worked each week.")
    start_time = models.TimeField()
    end_time = models.TimeField()
    daily_wage = models.PositiveBigIntegerField(help_text="Agorot, per work day.")
    seat_count = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(200)],
                                                  help_text="How many workers the placement takes (its seats).")
    status = models.CharField(max_length=10, choices=PlacementStatus.choices, default=PlacementStatus.DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=300, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")),
                                              name="placement_end_after_start")]

    def __str__(self):
        return f"{self.title} ({self.business_id}, {self.start_date} to {self.end_date})"

    @property
    def weekdays(self):
        return sorted({int(d) for d in (self.working_weekdays or []) if str(d).isdigit() and 0 <= int(d) <= 6})

    def is_working_day(self, day):
        return self.start_date <= day <= self.end_date and day.weekday() in self.weekdays

    def daily_hours(self):
        """Hours between start and end time, as a Decimal; None when the times are missing or reversed."""
        import datetime
        from decimal import Decimal
        if not self.start_time or not self.end_time or self.end_time <= self.start_time:
            return None
        delta = datetime.datetime.combine(self.start_date, self.end_time) - datetime.datetime.combine(self.start_date, self.start_time)
        return Decimal(delta.seconds) / Decimal(3600)

    def weekly_hours(self):
        hours = self.daily_hours()
        return hours * len(self.weekdays) if hours is not None else None

    def monthly_estimate(self):
        """Daily wage times the working days in an average month: for information only, never stored."""
        return int(round(self.daily_wage * len(self.weekdays) * 52 / 12)) if self.daily_wage else 0


class PlacementApplication(models.Model):
    """One application per worker per placement; the host offers once; the seat carries the rest."""

    placement = models.ForeignKey(Placement, on_delete=models.PROTECT, related_name="applications")
    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="placement_applications")
    status = models.CharField(max_length=10, choices=PlacementApplicationStatus.choices,
                              default=PlacementApplicationStatus.PENDING)
    cover_note = models.TextField(blank=True, default="")
    applied_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["applied_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["placement", "worker"], name="one_application_per_placement")]

    def __str__(self):
        return f"Application of {self.worker_id} to {self.placement_id} ({self.status})"


class PlacementSeat(models.Model):
    """One accepted worker in a placement (a «مقعد», never shown by that name). Acceptance freezes the terms and
    the worker's wage wallet for the whole seat, as Assignment.terms_snapshot and payee_wallet do for one day;
    every generated day copies them. A worker holds one seat in HELD_SEAT_STATUSES at a time, across programmes."""

    placement = models.ForeignKey(Placement, on_delete=models.PROTECT, related_name="seats")
    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="placement_seats")
    application = models.OneToOneField(PlacementApplication, on_delete=models.PROTECT, related_name="seat")
    status = models.CharField(max_length=15, choices=SeatStatus.choices, default=SeatStatus.OFFERED)
    terms_snapshot = models.JSONField(default=dict, blank=True, help_text="Frozen at acceptance.")
    payee_wallet = models.CharField(max_length=20, blank=True, default="")
    payee_wallet_provider = models.CharField(max_length=30, blank=True, default="")
    offered_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    end_reason = models.CharField(max_length=500, blank=True, default="", db_default="",
                                  help_text="Phase 3: the worker's withdrawal reason or the approved termination.")
    paused_at = models.DateTimeField(null=True, blank=True, help_text="Phase 4: when the seat paused for a late period pay.")
    generate_from = models.DateField(null=True, blank=True,
                                     help_text="Phase 4: after a pause, no day before this date is generated (missed days are never created).")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["offered_at", "pk"]
        constraints = [models.UniqueConstraint(fields=["placement", "worker"], name="one_seat_per_worker_per_placement")]

    def __str__(self):
        return f"Seat of {self.worker_id} in {self.placement_id} ({self.status})"


# ── Phase 3: absence, excuse, termination requests, withdrawal (section 9) ────────

class ExcuseKind(models.TextChoices):
    ILLNESS = "ILLNESS", "مرض"
    FAMILY = "FAMILY", "ظرف عائلي"
    SECURITY = "SECURITY", "ظرف أمني أو إغلاق طريق"
    OTHER = "OTHER", "سبب آخر"


class PlacementAbsence(models.Model):
    """A generated day whose hours ended with no attendance confirmation (placements.absence.mark_absences, from the
    scheduled cycle, once per day). No wage is ever created for it and the seat goes on. The worker may add one
    excuse (kind and a short note), which the host and the institution see; an excused day does not count toward
    the termination threshold."""

    seat = models.ForeignKey(PlacementSeat, on_delete=models.PROTECT, related_name="absences")
    assignment = models.OneToOneField("assignments.Assignment", on_delete=models.PROTECT, related_name="placement_absence")
    work_date = models.DateField()
    marked_at = models.DateTimeField(auto_now_add=True)
    excuse_kind = models.CharField(max_length=10, choices=ExcuseKind.choices, blank=True, default="", db_default="")
    excuse_note = models.CharField(max_length=300, blank=True, default="", db_default="")
    excused_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["work_date", "pk"]
        constraints = [models.UniqueConstraint(fields=["seat", "work_date"], name="one_absence_per_seat_day")]

    def __str__(self):
        return f"Absence of seat {self.seat_id} on {self.work_date}"

    @property
    def excused(self):
        return bool(self.excuse_kind)


class TerminationRequestStatus(models.TextChoices):
    PENDING = "PENDING", "قيد النظر"
    APPROVED = "APPROVED", "مقبول"
    REFUSED = "REFUSED", "مرفوض"
    CLOSED = "CLOSED", "أُغلق: انتهى المقعد"


class TerminationRequest(models.Model):
    """The host's request to end a seat after absence_threshold_days consecutive absent days without an excuse. It
    goes to the institution; only a MANAGER of that institution approves or refuses it (placements.ending). The host
    can never end a seat by itself. absent_days keeps the dates that were counted when the request was sent."""

    seat = models.ForeignKey(PlacementSeat, on_delete=models.PROTECT, related_name="termination_requests")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason = models.CharField(max_length=500, blank=True, default="", db_default="")
    absent_days = models.JSONField(default=list, blank=True, help_text="ISO dates of the counted absent days.")
    status = models.CharField(max_length=10, choices=TerminationRequestStatus.choices,
                              default=TerminationRequestStatus.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True, default="", db_default="")

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"Termination request {self.pk} for seat {self.seat_id} ({self.status})"


# ── Phase 4: paying by period (section 10) ───────────────────────────────────────

class PeriodPayStatus(models.TextChoices):
    OPEN = "OPEN", "الفترة جارية"
    DUE = "DUE", "مستحق"
    DECLARED = "DECLARED", "أُعلن الدفع"
    AWAITING_ACK = "AWAITING_ACK", "بانتظار تأكيد العامل"
    VERIFIED = "VERIFIED", "مدفوع ومؤكَّد"
    DISPUTED = "DISPUTED", "متنازَع عليه"
    LATE = "LATE", "متأخر"


UNPAID_PERIOD_STATUSES = (PeriodPayStatus.OPEN, PeriodPayStatus.DUE, PeriodPayStatus.LATE)


class PeriodPay(models.Model):
    """One period's pay for one seat (placements.periods): the recorded days it covers (PeriodPayDay), one amount,
    one due date, one transfer by the host, one confirmation by the worker. OPEN while the period runs (a running
    total), DUE once closed, LATE past the due date with no payment recorded (the seat pauses), AWAITING_ACK after the
    host records the transfer, VERIFIED when the worker confirmed it once (every covered wage VERIFIED_PAID with
    WORKER_ACK, in one transaction), DISPUTED when the worker reported it short or missing (every covered day
    disputed, settled by the Wathb admin as today). extended_until is the phase 5 hook: an approved extension moves
    the effective due date, nothing else here knows about extensions."""

    seat = models.ForeignKey(PlacementSeat, on_delete=models.PROTECT, related_name="period_pays")
    period_start = models.DateField()
    period_end = models.DateField()
    total_amount = models.PositiveBigIntegerField(default=0, help_text="Agorot: the covered wages, recomputed on attach.")
    due_date = models.DateField(help_text="period_end plus the programme's pay_grace_days.")
    extended_until = models.DateField(null=True, blank=True, help_text="Phase 5: an approved extension moves the due date here.")
    status = models.CharField(max_length=15, choices=PeriodPayStatus.choices, default=PeriodPayStatus.OPEN)
    closed_at = models.DateTimeField(null=True, blank=True)
    declared_at = models.DateTimeField(null=True, blank=True)
    transaction_reference = models.CharField(max_length=200, blank=True, default="", db_default="")
    late_since = models.DateField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    disputed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-period_start", "-pk"]
        constraints = [models.UniqueConstraint(fields=["seat", "period_start"], name="one_period_pay_per_seat_period")]

    def __str__(self):
        return f"Period pay of seat {self.seat_id}, {self.period_start} to {self.period_end} ({self.status})"

    @property
    def effective_due_date(self):
        return self.extended_until or self.due_date


class PeriodPayDay(models.Model):
    """A recorded day inside a period pay: its wage, once."""

    period_pay = models.ForeignKey(PeriodPay, on_delete=models.PROTECT, related_name="days")
    wage_obligation = models.OneToOneField("wages.WageObligation", on_delete=models.PROTECT, related_name="period_pay_day")
    work_date = models.DateField()
    amount = models.PositiveBigIntegerField(help_text="Agorot, the wage's amount when attached.")
    attached_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["work_date", "pk"]

    def __str__(self):
        return f"Day {self.work_date} in period pay {self.period_pay_id}"


# ── Phase 5: extensions of the pay due date (section 11) ─────────────────────────

class ExtensionReason(models.TextChoices):
    # technical: the Wathb admin decides
    APP_FAULT = "APP_FAULT", "عطل في تطبيق وَثْب"
    WALLET_UNAVAILABLE = "WALLET_UNAVAILABLE", "خدمة المحفظة غير متاحة"
    INTERNET_OUTAGE = "INTERNET_OUTAGE", "انقطاع الإنترنت في المنطقة"
    RECORDING_BLOCKED = "RECORDING_BLOCKED", "عطل منع التسجيل أو التأكيد"
    # not technical: a MANAGER of the institution decides
    CASH_SHORTAGE = "CASH_SHORTAGE", "نقص في السيولة"
    ADMIN_DELAY = "ADMIN_DELAY", "تأخير إداري لدى الجهة المستضيفة"
    DAYS_DISAGREEMENT = "DAYS_DISAGREEMENT", "خلاف على عدد الأيام"
    OTHER = "OTHER", "سبب آخر"


TECHNICAL_REASONS = (ExtensionReason.APP_FAULT, ExtensionReason.WALLET_UNAVAILABLE, ExtensionReason.INTERNET_OUTAGE,
                     ExtensionReason.RECORDING_BLOCKED)


class ExtensionStatus(models.TextChoices):
    PENDING = "PENDING", "قيد النظر"
    APPROVED = "APPROVED", "مقبول"
    REFUSED = "REFUSED", "مرفوض"
    REROUTED = "REROUTED", "محوَّل إلى المؤسسة"


class DecidedAs(models.TextChoices):
    WATHB = "WATHB", "وَثْب"
    INSTITUTION = "INSTITUTION", "المؤسسة"


class PayExtensionRequest(models.Model):
    """The host's one request to pay a period later than the grace (placements.extensions). A technical reason is
    decided by the Wathb admin, who may approve or reroute it to the institution, never refuse it; every other
    reason, and a rerouted one, is decided by a MANAGER of the institution. Approval moves the period pay's
    effective due date through periods.extend_due_date and nothing else. days_requested and from_due_date are kept
    for the donor reports (how many, which host, how many days)."""

    period_pay = models.OneToOneField(PeriodPay, on_delete=models.PROTECT, related_name="extension_request")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    reason_kind = models.CharField(max_length=20, choices=ExtensionReason.choices)
    note = models.CharField(max_length=500, blank=True, default="", db_default="")
    from_due_date = models.DateField(help_text="The effective due date when the request was made.")
    requested_until = models.DateField()
    days_requested = models.PositiveSmallIntegerField(help_text="requested_until minus from_due_date.")
    status = models.CharField(max_length=10, choices=ExtensionStatus.choices, default=ExtensionStatus.PENDING)
    rerouted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    rerouted_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    decided_as = models.CharField(max_length=12, choices=DecidedAs.choices, blank=True, default="", db_default="")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=300, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def __str__(self):
        return f"Extension request {self.pk} for period pay {self.period_pay_id} ({self.status})"

    @property
    def technical(self):
        return self.reason_kind in TECHNICAL_REASONS

    @property
    def decider(self):
        """Who decides it now: WATHB for a technical request not yet rerouted, else INSTITUTION."""
        return DecidedAs.WATHB if self.technical and self.status == ExtensionStatus.PENDING and self.rerouted_at is None \
            else DecidedAs.INSTITUTION
