"""Institution programmes: an association or organisation pays part of the daily wage («حصة الدعم») of work
opportunities at small businesses, and follows the programme on the web («حساب المؤسسة», /org/).

Who pays the businesses (programmes.payout): either the institution itself, from its own channel, and Wathb only
records the reference it gives; or Wathb on the institution's behalf («وَثْب يدفع عنكم»): the institution transfers
its budget to Wathb, and Wathb pays the businesses day by day from the programme balance (programmes.wathb). Every
amount is an integer in agorot (ILS only), computed by the server.

Members sign in like observers (observers app): email and password, a one-time set-password link, no
mobile apps. Workers appear under a pseudonym fixed within the programme («عامل ١٢»).
"""
import random

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import IntegrityError, models, transaction
from django.utils import timezone

from observers.models import ObserverLanguage, ObserverLevel


class InstitutionKind(models.TextChoices):
    ASSOCIATION = "ASSOCIATION", "جمعية"
    NGO = "NGO", "منظمة غير حكومية"
    INTERNATIONAL = "INTERNATIONAL", "منظمة دولية"
    WATHB_FUND = "WATHB_FUND", "صندوق وَثْب"
    OTHER = "OTHER", "أخرى"


class Institution(models.Model):
    name = models.CharField(max_length=200)
    kind = models.CharField(max_length=20, choices=InstitutionKind.choices, default=InstitutionKind.ASSOCIATION)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class MemberRole(models.TextChoices):
    MANAGER = "MANAGER", "مدير البرنامج"
    ME = "ME", "المتابعة والتقييم"
    FINANCE = "FINANCE", "المالية"


class InstitutionMember(models.Model):
    """A web user of an institution, on the observer pattern: User role INSTITUTION, a placeholder phone
    (never a number, so the apps cannot sign in), email + password set through a one-time link."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="institution_member")
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="members")
    role = models.CharField(max_length=10, choices=MemberRole.choices)
    display_name = models.CharField(max_length=200)
    language = models.CharField(max_length=2, choices=ObserverLanguage.choices, default=ObserverLanguage.ARABIC)
    link_issued_at = models.DateTimeField(
        null=True, blank=True, help_text="When the latest set-password link was issued; part of the link's token, so "
                                         "issuing a new link invalidates every earlier unused one.")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.display_name} ({self.institution}, {self.role})"

    @property
    def is_usable(self):
        return bool(self.user.is_active)


class FundingPath(models.TextChoices):
    FUND = "FUND", "صندوق وَثْب"
    INSTITUTION_INDIRECT = "INSTITUTION_INDIRECT", "المؤسسة، من تمويل مانح"
    INSTITUTION_DIRECT = "INSTITUTION_DIRECT", "المؤسسة، من ميزانيتها"


class Payer(models.TextChoices):
    """Who pays the businesses their support share in an institution programme (programmes.payout)."""
    INSTITUTION = "INSTITUTION", "المؤسسة تدفع بنفسها"
    WATHB = "WATHB", "وَثْب يدفع عنكم"


class Eligibility(models.TextChoices):
    LIST = "LIST", "قائمة المؤسسة فقط"
    OPEN = "OPEN", "مفتوح لكل عامل موثّق"


class ProgrammeKind(models.TextChoices):
    """DAILY: day opportunities, as every programme so far. PLACEMENT («برنامج تشغيل ممتد», docs/PLACEMENTS.md): long
    opportunities at one host, paid by period; its days are still ordinary day records. Set at creation by the Wathb
    admin and fixed once the programme has started, like the payer (programmes.editing)."""
    DAILY = "DAILY", "فرص عمل يومية"
    PLACEMENT = "PLACEMENT", "برنامج تشغيل ممتد"


class PayPeriod(models.TextChoices):
    """The span a placement's wages are paid in: the calendar week (Saturday to Friday, Gaza time) or the month."""
    WEEK = "WEEK", "أسبوع"
    MONTH = "MONTH", "شهر"


class Stage(models.TextChoices):
    """The one wording of a programme's state, in the apps (app_rules programme_stage) and the admin API alike."""
    BEFORE_START = "BEFORE_START", "قبل البدء"
    RUNNING = "RUNNING", "جارٍ"
    ENDED = "ENDED", "منتهٍ"
    CANCELLED = "CANCELLED", "أُلغي"  # only in status: cancelled before its start


class Programme(models.Model):
    """Created only by the Wathb admin and delegated to one institution (institution), which follows it on
    /org/ and in the iPhone app. Its stage comes from its dates only (stage); what is shown to a person is status."""

    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="programmes")
    name = models.CharField(max_length=200)
    donor = models.CharField(max_length=200, blank=True, help_text="The institution's donor, as text.")
    region = models.CharField(max_length=200, blank=True)
    start_date = models.DateField(help_text="First day (Gaza time).")
    end_date = models.DateField(help_text="Last day (Gaza time).")
    reference_daily_wage = models.PositiveBigIntegerField(help_text="Agorot. For display only.")
    support_per_day = models.PositiveBigIntegerField(help_text="The institution's share of one day, in agorot.")
    support_cap_per_day = models.PositiveBigIntegerField(help_text="Most the institution pays for one day, in agorot.")
    support_budget = models.PositiveBigIntegerField(help_text="Agorot.")
    weekly_days_cap_per_business = models.PositiveIntegerField(
        null=True, blank=True, help_text="Optional: most supported days per business in one week.")
    share_payment_method = models.CharField(
        max_length=300, help_text="e.g. «تعويض أسبوعي للمنشأة من قناة المؤسسة».")
    funding_path = models.CharField(max_length=30, choices=FundingPath.choices, default=FundingPath.INSTITUTION_INDIRECT,
                                    help_text="FUND exactly when the institution is a WATHB_FUND.")
    # «وَثْب يدفع عنكم» (programmes.wathb): the institution transfers the budget to Wathb, which pays the businesses
    # day by day from the programme's own balance (fund.daily). Chosen at creation; fixed once started or funded.
    payer = models.CharField(max_length=20, choices=Payer.choices, default=Payer.INSTITUTION,
                             db_default=Payer.INSTITUTION)
    wathb_funded_on = models.DateField(null=True, blank=True,
                                       help_text="The day the money received first covered the budget (WATHB).")
    cancelled_on = models.DateField(null=True, blank=True, help_text="Cancelled before its start (WATHB).")
    # The institution asked in writing to keep what is left for its next programme (WATHB).
    keep_for_next_at = models.DateTimeField(null=True, blank=True)
    keep_for_next_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True,
                                         related_name="+")
    keep_for_next_note = models.CharField(max_length=300, blank=True, default="", db_default="")
    category = models.CharField(max_length=20, blank=True, help_text="A JobCategory value.")
    operating_days_per_week = models.PositiveSmallIntegerField(
        default=6, validators=[MinValueValidator(1), MaxValueValidator(7)])
    eligibility = models.CharField(max_length=10, choices=Eligibility.choices, default=Eligibility.OPEN,
                                   help_text="LIST: only workers on the institution's list. OPEN: any verified worker.")
    worker_visibility = models.CharField(max_length=20, choices=ObserverLevel.choices,
                                         default=ObserverLevel.PSEUDONYMISED)
    mou_signed = models.BooleanField(default=False, help_text="مذكرة التفاهم موقّعة")
    data_sharing_signed = models.BooleanField(default=False, help_text="اتفاقية مشاركة البيانات موقّعة")
    created_at = models.DateTimeField(auto_now_add=True)
    # Placements (docs/PLACEMENTS.md, section 5). The settings below kind are read only when kind is PLACEMENT; a
    # DAILY programme keeps their defaults and never shows them.
    kind = models.CharField(max_length=10, choices=ProgrammeKind.choices, default=ProgrammeKind.DAILY,
                            db_default=ProgrammeKind.DAILY)
    pay_period = models.CharField(max_length=5, choices=PayPeriod.choices, default=PayPeriod.MONTH,
                                  db_default=PayPeriod.MONTH)
    pay_grace_days = models.PositiveSmallIntegerField(
        default=3, db_default=3, validators=[MaxValueValidator(60)],
        help_text="Days after the pay period's last day before a wage is late.")
    absence_threshold_days = models.PositiveSmallIntegerField(
        default=3, db_default=3, validators=[MinValueValidator(1), MaxValueValidator(30)],
        help_text="Consecutive unexcused absent days that allow a termination request.")
    daily_hours_cap = models.PositiveSmallIntegerField(
        null=True, blank=True, default=8, db_default=8, validators=[MinValueValidator(1), MaxValueValidator(24)],
        help_text="Most hours in one placement day. Empty: no cap.")
    weekly_hours_cap = models.PositiveSmallIntegerField(
        null=True, blank=True, default=45, db_default=45, validators=[MinValueValidator(1), MaxValueValidator(168)],
        help_text="Most hours in one placement week (hours times working days). Empty: no cap.")
    retention_months = models.PositiveSmallIntegerField(
        default=3, db_default=3, validators=[MaxValueValidator(24)],
        help_text="Months after the end during which the institution still sees who stayed at the same host.")

    class Meta:
        ordering = ["-start_date", "name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")),
                                   name="programme_end_after_start"),
        ]

    def __str__(self):
        return f"{self.name} ({self.institution})"

    @property
    def is_placement(self):
        return self.kind == ProgrammeKind.PLACEMENT

    @property
    def support_rate(self):
        """What the institution owes for one verified day: min(share, cap), agorot."""
        return min(self.support_per_day, self.support_cap_per_day)

    def covers(self, day):
        return self.start_date <= day <= self.end_date

    @property
    def has_ended(self):
        return timezone.localdate() > self.end_date

    @property
    def stage(self):
        today = timezone.localdate()
        if today < self.start_date:
            return Stage.BEFORE_START
        return Stage.ENDED if today > self.end_date else Stage.RUNNING

    @property
    def status(self):
        """What the lists show: CANCELLED for a programme cancelled before its start, otherwise the stage."""
        return Stage.CANCELLED if self.cancelled_on else self.stage

    def clean(self):
        errors = {}
        if self.start_date and self.end_date and self.start_date > self.end_date:
            errors["end_date"] = "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده."
        if self.support_per_day is not None and self.reference_daily_wage is not None \
                and self.support_per_day > self.reference_daily_wage:
            errors["support_per_day"] = "حصة الدعم لليوم لا تزيد على الأجر اليومي المرجعي."
        if self.support_budget is not None and self.support_budget <= 0:
            errors["support_budget"] = "الميزانية يجب أن تكون أكبر من صفر."
        if self.category:
            from jobs import categories
            before = type(self).objects.filter(pk=self.pk).values_list("category", flat=True).first() if self.pk else None
            if self.category != before and not categories.choosable(self.category):  # new programmes: active only
                errors["category"] = "فئة غير معروفة أو موقوفة."
        if self.institution_id:
            is_fund = self.institution.kind == InstitutionKind.WATHB_FUND
            if is_fund != (self.funding_path == FundingPath.FUND):
                errors["funding_path"] = "مسار FUND لبرامج صندوق وَثْب فقط، وبرامج صندوق وَثْب مسارها FUND دائمًا."
        if self.funding_path == FundingPath.FUND and self.payer == Payer.WATHB:
            errors["payer"] = "«وَثْب يدفع عنكم» لبرامج المؤسسات فقط."
        if self.kind == ProgrammeKind.PLACEMENT:
            if self.eligibility != Eligibility.LIST:
                errors["eligibility"] = "برنامج التشغيل الممتد يعمل بقائمة المؤسسة فقط."
            if self.funding_path == FundingPath.FUND:
                errors["kind"] = "برنامج التشغيل الممتد لا يكون على مسار صندوق وَثْب."
            if self.payer == Payer.WATHB:  # its wages are paid by period by the host, never day by day by Wathb
                errors["payer"] = "برنامج التشغيل الممتد لا يكون على «وَثْب يدفع عنكم»؛ تدفع الجهة المستضيفة أجر الفترة."
        if errors:
            raise ValidationError(errors)


class ProgrammeBusiness(models.Model):
    """A verified business in a programme from joined_on (to left_on, if it left). A business is in at most
    one programme at a time; services.add_business checks it and clean() repeats the check."""

    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="memberships")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="programme_memberships")
    joined_on = models.DateField()
    left_on = models.DateField(null=True, blank=True)
    weekly_cap = models.PositiveIntegerField(
        null=True, blank=True, help_text="Most supported days in one week: the business's capacity × the programme's "
                                         "operating days, set when it joins. Empty: the programme-wide cap, if any.")
    created_at = models.DateTimeField(auto_now_add=True)
    # The business agreed that this programme's institution sees its support wallet in the FINANCE payments file
    # (programmes.payout). Recorded by the admin on its behalf, with how it was given; withdrawn by clearing them.
    payout_wallet_consent_at = models.DateTimeField(null=True, blank=True)
    payout_wallet_consent_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True,
                                                 related_name="+")
    payout_wallet_consent_note = models.CharField(max_length=300, blank=True, default="", db_default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "business"], name="business_once_per_programme")]

    def __str__(self):
        return f"{self.business} in {self.programme}"

    @property
    def last_day(self):
        return min(self.left_on, self.programme.end_date) if self.left_on else self.programme.end_date

    @property
    def first_day(self):
        return max(self.joined_on, self.programme.start_date)

    def covers(self, day):
        return self.first_day <= day <= self.last_day

    def clean(self):
        from programmes.services import overlapping_membership
        if self.business.verification_status != "APPROVED":
            raise ValidationError("Only verified businesses can join a programme.")
        if overlapping_membership(self.business, self.joined_on, self.left_on or self.programme.end_date,
                                  self.programme.end_date, exclude_pk=self.pk):
            raise ValidationError("This business is already in another programme in that period.")


class ProgrammeCapChange(models.Model):
    """A weekly cap on supported days changed after the programme started takes effect from the next week (a Saturday),
    so days already worked keep the cap they were counted under (programmes.ledger reads the cap in force for each
    week). business empty: the programme-wide cap (Programme.weekly_days_cap_per_business); set: that business's own
    (ProgrammeBusiness.weekly_cap). cap empty: no cap. The first change also records the value in force before it,
    from the programme's first week (programmes.editing.change_cap)."""

    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="cap_changes")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="+")
    cap = models.PositiveIntegerField(null=True, blank=True)
    effective_from = models.DateField(help_text="A Saturday: the first week this cap counts in.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["effective_from", "pk"]


class EligibleWorker(models.Model):
    """A worker on the institution's list. Registered: linked to the user. Not registered yet: only an
    HMAC-SHA256 fingerprint of the phone (key ELIGIBILITY_HASH_KEY) is kept, never the number, and the
    worker is linked automatically when they register (programmes.signals)."""

    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="eligible_workers")
    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                               related_name="programme_eligibility")
    reference = models.CharField(max_length=100, blank=True, help_text="The institution's own reference.")
    phone_hash = models.CharField(max_length=64)
    pseudonym = models.PositiveIntegerField(help_text="«عامل ١٢»: random, fixed within the programme.")
    matched_at = models.DateTimeField(null=True, blank=True)
    via_task = models.BooleanField(
        default=False, help_text="Not on the institution's list: added at the worker's first accepted task in an OPEN "
                                 "programme, only to give them a pseudonym. Never makes a worker eligible.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["programme", "phone_hash"], name="eligible_once_per_programme"),
            models.UniqueConstraint(fields=["programme", "pseudonym"], name="pseudonym_unique_in_programme"),
            models.UniqueConstraint(fields=["programme", "worker"], condition=models.Q(worker__isnull=False),
                                    name="worker_once_per_programme"),
        ]

    def __str__(self):
        return f"Worker {self.pseudonym} in {self.programme}"

    @classmethod
    def next_pseudonym(cls, programme):
        """A random number not yet used in the programme; the numbers never reveal list order."""
        taken = set(cls.objects.filter(programme=programme).values_list("pseudonym", flat=True))
        ceiling = max(99, len(taken) * 4)
        while True:
            n = random.randint(1, ceiling)
            if n not in taken:
                return n


class WeeklyStatement(models.Model):
    """One programme week (Saturday to Friday, Gaza time). Lines are computed live and stored (frozen)
    when finance records a payment for them."""

    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="statements")
    week_start = models.DateField(help_text="A Saturday.")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "week_start"], name="one_statement_per_week")]
        ordering = ["week_start"]

    def __str__(self):
        return f"{self.programme} week of {self.week_start}"


class StatementLine(models.Model):
    """One business in one statement, frozen at the moment a payment is recorded: the days and the
    amount no longer change. Days verified later go into an adjustment on a later open line."""

    statement = models.ForeignKey(WeeklyStatement, on_delete=models.PROTECT, related_name="lines")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="statement_lines")
    verified_days = models.PositiveIntegerField(help_text="Counted verified days (after the weekly cap).")
    other_proof_days = models.PositiveIntegerField(default=0)
    pending_days = models.PositiveIntegerField(default=0)
    adjustment_days = models.PositiveIntegerField(default=0)
    rate = models.PositiveBigIntegerField(help_text="Agorot per verified day at the time of freezing.")
    amount_due = models.PositiveBigIntegerField(help_text="Agorot, including adjustments.")
    frozen_at = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["statement", "business"], name="one_line_per_business")]

    def __str__(self):
        return f"{self.business} — {self.statement}"


class StatementAdjustment(models.Model):
    """Days of a frozen week verified after its payment, settled on a later line (frozen with it)."""

    source_line = models.ForeignKey(StatementLine, on_delete=models.PROTECT, related_name="adjustments_out")
    target_line = models.ForeignKey(StatementLine, on_delete=models.PROTECT, related_name="adjustments_in")
    days = models.PositiveIntegerField()
    amount = models.PositiveBigIntegerField(help_text="Agorot.")
    created_at = models.DateTimeField(auto_now_add=True)


class BusinessConfirmation(models.TextChoices):
    PENDING = "PENDING", "بانتظار تأكيد المنشأة"
    CONFIRMED = "CONFIRMED", "أكدت المنشأة الاستلام"
    NOT_RECEIVED = "NOT_RECEIVED", "المنشأة لم تستلم"


class SupportPayment(models.Model):
    """What finance recorded for a line: the amount (the line's amount due) and the reference in the
    institution's own channel. Wathb moves no money. The business confirms or says it did not receive it;
    «لم أستلمها» opens an item for the admin."""

    line = models.OneToOneField(StatementLine, on_delete=models.PROTECT, related_name="payment")
    amount = models.PositiveBigIntegerField(help_text="Agorot.")
    reference = models.CharField(max_length=200, help_text="Transaction reference in the institution's channel.")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)
    business_status = models.CharField(max_length=20, choices=BusinessConfirmation.choices,
                                       default=BusinessConfirmation.PENDING)
    business_responded_at = models.DateTimeField(null=True, blank=True)
    business_responded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True,
                                              blank=True, related_name="+")
    admin_resolved_at = models.DateTimeField(null=True, blank=True)
    admin_resolution_notes = models.TextField(blank=True)
    # The one reminder when the business had not answered a day later (programmes.support_reminders).
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-recorded_at"]

    def __str__(self):
        return f"Support payment {self.amount} for {self.line}"


def assign_pseudonym_and_save(eligible):
    """Saves a new EligibleWorker, retrying on the rare pseudonym collision."""
    for _ in range(20):
        eligible.pseudonym = EligibleWorker.next_pseudonym(eligible.programme)
        try:
            with transaction.atomic():
                eligible.save()
            return eligible
        except IntegrityError:
            if EligibleWorker.objects.filter(programme=eligible.programme, phone_hash=eligible.phone_hash).exists():
                raise
    raise RuntimeError("Could not assign a pseudonym.")


class MoneyKind(models.TextChoices):
    INCOMING = "INCOMING", "تحويل من المؤسسة"
    RETURN = "RETURN", "إعادة إلى المؤسسة"
    CARRY_OUT = "CARRY_OUT", "نقل إلى البرنامج القادم"
    CARRY_IN = "CARRY_IN", "منقول من برنامج سابق"


class ProgrammeMoney(models.Model):
    """The balance of a «وَثْب يدفع عنكم» programme (programmes.wathb), apart from the fund and from every other
    programme: money in (INCOMING, CARRY_IN) and out (RETURN, CARRY_OUT); the payments to businesses are its
    fund.DailyPayment rows. Never deleted: a mistake is voided with a reason. Every write is audited."""

    programme = models.ForeignKey(Programme, on_delete=models.PROTECT, related_name="money")
    kind = models.CharField(max_length=10, choices=MoneyKind.choices)
    amount = models.PositiveBigIntegerField(help_text="Agorot.")
    on_date = models.DateField(help_text="When the transfer was made.")
    reference = models.CharField(max_length=100, blank=True, help_text="The transfer reference (none for a carry).")
    note = models.CharField(max_length=300, blank=True, default="", db_default="")
    counterpart = models.OneToOneField("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+",
                                       help_text="CARRY_OUT ↔ CARRY_IN of the same move.")
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    void_reason = models.CharField(max_length=300, blank=True, default="", db_default="")

    class Meta:
        ordering = ["on_date", "recorded_at"]


class WathbReminder(models.Model):
    """A reminder to the admins sent once (programmes.wathb): the return deadline (4 days before, and on the day) or
    money held for the institution's next programme 60 days after the end."""

    programme = models.ForeignKey(Programme, on_delete=models.CASCADE, related_name="wathb_reminders")
    kind = models.CharField(max_length=20)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["programme", "kind"], name="one_wathb_reminder_per_kind")]
