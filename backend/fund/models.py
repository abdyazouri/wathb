"""صندوق وَثْب: the only place where Wathb holds money.

Donors give on Chuffed to a campaign of the fund (an Institution of kind WATHB_FUND); the money reaches the fund's
dedicated account in Gaza in transfer batches, and waits in a pool per work category (the donor picks a category,
never a programme) until the weekly check (a later task) moves it into fund programmes.

- Every amount is an integer: minor units of its currency (cents, pence…), ILS in agorot.
- A donor is an email and a first name: no password, never a User, and never an address or phone.
- PoolEntry is append-only. A category's balance is the sum of its entries (account = the category) and never
  goes below zero; Wathb's declared fee is booked on the account FEE.
"""
import datetime

from django.core.exceptions import ValidationError
from django.db import models

from programmes.models import BusinessConfirmation


class CampaignKind(models.TextChoices):
    PILOT = "PILOT", "تجريبية"
    MAIN = "MAIN", "رئيسية"


class CampaignStatus(models.TextChoices):
    DRAFT = "DRAFT", "مسودة"
    LIVE = "LIVE", "جارية"
    CLOSED = "CLOSED", "مغلقة"


class Campaign(models.Model):
    fund = models.ForeignKey("programmes.Institution", on_delete=models.PROTECT, related_name="campaigns")
    title_ar = models.CharField(max_length=200)
    title_en = models.CharField(max_length=200)
    kind = models.CharField(max_length=10, choices=CampaignKind.choices, default=CampaignKind.PILOT)
    status = models.CharField(max_length=10, choices=CampaignStatus.choices, default=CampaignStatus.DRAFT)
    chuffed_url = models.URLField(blank=True)
    chuffed_campaign_id = models.CharField(max_length=64, blank=True, db_index=True)
    currency = models.CharField(max_length=3, default="USD")
    display_target = models.PositiveBigIntegerField(default=0, help_text="Minor units of the campaign currency.")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title_en

    def clean(self):
        from programmes.models import InstitutionKind
        if self.fund_id and self.fund.kind != InstitutionKind.WATHB_FUND:
            raise ValidationError({"fund": "الحملات لصندوق وَثْب فقط."})
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValidationError({"end_date": "تاريخ النهاية بعد تاريخ البداية."})


class DonorLanguage(models.TextChoices):
    EN = "en", "English"
    AR = "ar", "العربية"


class Donor(models.Model):
    email = models.EmailField(unique=True)  # always stored lower-case (fund.services.donor_for)
    first_name = models.CharField(max_length=100, blank=True)
    language = models.CharField(max_length=2, choices=DonorLanguage.choices, default=DonorLanguage.EN)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class DonationSource(models.TextChoices):
    WEBHOOK = "WEBHOOK", "Chuffed (فوري)"
    CSV = "CSV", "ملف Chuffed"
    DEMO = "DEMO", "محاكاة"
    DIRECT = "DIRECT", "مباشر إلى محفظة الصندوق"


class CategorySource(models.TextChoices):
    DONOR = "DONOR", "اختيار المتبرّع"
    ADMIN = "ADMIN", "المشرف"
    FALLBACK = "FALLBACK", "تلقائي بعد المهلة"


class TransferBatch(models.Model):
    """ILS received in the fund's account for a set of donations, split over them by converted amount."""

    received_on = models.DateField()
    ils_received = models.PositiveBigIntegerField(help_text="Agorot.")
    bank_reference = models.CharField(max_length=100)
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    direct = models.BooleanField(default=False, help_text="One direct donation (no Chuffed): its wallet transfer.")
    # The crypto route (Chuffed → crypto → a broker in Gaza → the fund's wallet), all optional and only as stated on
    # the transfer and the broker's receipt; ils_received stays the net amount that reached the wallet. Text columns
    # have a database default so older code can still insert rows.
    crypto_transaction_id = models.CharField(max_length=128, blank=True, default="", db_default="")
    crypto_asset = models.CharField(max_length=10, blank=True, default="", db_default="", help_text="e.g. USDT.")
    crypto_amount = models.CharField(max_length=40, blank=True, default="", db_default="",
                                     help_text="As stated on the transfer (a decimal number, kept as text).")
    broker_rate_agorot = models.PositiveIntegerField(
        null=True, blank=True, help_text="Agorot per 1 unit of the campaign currency, as on the broker's receipt.")
    broker_fee_agorot = models.PositiveBigIntegerField(null=True, blank=True, help_text="Agorot.")
    broker_receipt_reference = models.CharField(max_length=100, blank=True, default="", db_default="")

    class Meta:
        ordering = ["-received_on", "-created_at"]


class Donation(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, null=True, blank=True, related_name="donations",
                                 help_text="Empty for a direct donation.")
    chuffed_donation_id = models.CharField(max_length=64, null=True, blank=True, unique=True)
    source = models.CharField(max_length=10, choices=DonationSource.choices)
    amount = models.PositiveBigIntegerField(help_text="As given, minor units of `currency`.")
    currency = models.CharField(max_length=3)
    converted_amount = models.PositiveBigIntegerField(
        null=True, blank=True, help_text="Minor units of the campaign currency; needed before a transfer.")
    donated_at = models.DateTimeField()
    donor = models.ForeignKey(Donor, on_delete=models.PROTECT, related_name="donations")
    category = models.CharField(max_length=20, blank=True, help_text="A JobCategory value; empty until chosen.")
    category_source = models.CharField(max_length=10, choices=CategorySource.choices, blank=True)
    suggested_category = models.CharField(
        max_length=20, blank=True,
        help_text="A JobCategory value: the neediest category when it was recorded without one (never updated). "
                  "Named in the thank-you email, and what the fallback assigns while it still has a fund programme.")
    reference_hash = models.CharField(max_length=64, blank=True, db_index=True,
                                      help_text="HMAC-SHA256 of the donor's reference code; the code is never stored.")
    reference_issued_at = models.DateTimeField(null=True, blank=True)
    reference_last4 = models.CharField(max_length=4, blank=True, help_text="Shown to the signed-in donor only.")
    transfer = models.ForeignKey(TransferBatch, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name="donations")
    ils_received = models.PositiveBigIntegerField(null=True, blank=True, help_text="Agorot: its share of the batch.")
    broker_fee_share = models.PositiveBigIntegerField(
        null=True, blank=True, help_text="Agorot: its share of the batch's broker fee, split like ils_received.")
    created_at = models.DateTimeField(auto_now_add=True)
    # A direct donation (source DIRECT): the fee the admin entered (none by default), and its reversal: a mistake
    # before use is cancelled by reversing entries, never deleted.
    direct_fee = models.PositiveBigIntegerField(default=0, help_text="Agorot; direct donations only.")
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversed_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reversal_reason = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-donated_at"]

    @property
    def is_direct(self):
        return self.source == DonationSource.DIRECT

    @property
    def state(self):
        if self.transfer_id is None:
            return "IN_TRANSIT"
        return "RECEIVED" if self.category else "UNASSIGNED"


class FundSettings(models.Model):
    """One row (fund.services.settings)."""

    fee_percent = models.PositiveSmallIntegerField(default=0, help_text="Wathb's declared fee, whole percent.")
    fallback_hours = models.PositiveSmallIntegerField(
        default=12, help_text="A donation still without a category this long after donated_at gets one (FALLBACK).")
    estimated_rate_agorot = models.PositiveIntegerField(
        default=0, help_text="Agorot per whole unit of a campaign currency (320 = 3.20 ILS per USD), for the "
                             "thank-you email's estimate until a transfer in that currency gives a realised rate.")
    check_weekday = models.PositiveSmallIntegerField(default=2, help_text="Python weekday (Monday 0): 2 = Wednesday.")
    check_time = models.TimeField(default=datetime.time(18, 0), help_text="Asia/Gaza.")
    priority_after_checks = models.PositiveSmallIntegerField(
        default=3, help_text="A programme that waited this many checks is served first.")
    updated_at = models.DateTimeField(auto_now=True)


class EntryKind(models.TextChoices):
    CREDIT = "CREDIT", "إيداع"
    FEE = "FEE", "رسوم وَثْب"
    RESERVE = "RESERVE", "حجز لبرنامج"
    RELEASE = "RELEASE", "إعادة"
    REVERSAL = "REVERSAL", "قيد عكسي"


FEE_ACCOUNT = "FEE"


class PoolEntry(models.Model):
    """Append-only. account: a JobCategory value, or FEE. amount is signed (agorot): CREDIT and RELEASE add,
    RESERVE subtracts; FEE entries are positive on the FEE account; REVERSAL cancels a direct donation recorded by
    mistake (the negative of what it put on each account)."""

    account = models.CharField(max_length=20, db_index=True)
    kind = models.CharField(max_length=10, choices=EntryKind.choices)
    amount = models.BigIntegerField()
    donation = models.ForeignKey(Donation, on_delete=models.PROTECT, null=True, blank=True, related_name="entries")
    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, null=True, blank=True,
                                  related_name="fund_entries")
    programme_week = models.ForeignKey("fund.ProgrammeWeek", on_delete=models.PROTECT, null=True, blank=True,
                                       related_name="entries")
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Pool entries are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Pool entries are append-only.")


class OutboxStatus(models.TextChoices):
    PENDING = "PENDING", "قيد الإرسال"
    SENT = "SENT", "أُرسلت"
    FAILED = "FAILED", "تعذّر الإرسال"


class OutboxEmail(models.Model):
    """Every email the fund sends (fund.mailer), sent on commit and retried by the lazy run. Once sent, the reference
    code in the stored body is masked (WTHB-••••-last4)."""

    to_email = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    kind = models.CharField(max_length=30)
    donation = models.ForeignKey(Donation, on_delete=models.SET_NULL, null=True, blank=True, related_name="emails")
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=10, choices=OutboxStatus.choices, default=OutboxStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=200, blank=True, help_text="Short, in Arabic: never the body or address.")
    # The sender's display name for this email (same address as DEFAULT_FROM_EMAIL); empty: DEFAULT_FROM_EMAIL as it
    # is. The institutions' programme emails say «وَثْب» / "Wathb", never the fund's name.
    from_name = models.CharField(max_length=50, blank=True, default="", db_default="")
    # "ar" or "en" for an email in one language (its HTML direction); empty: the donors' English-then-Arabic email.
    language = models.CharField(max_length=2, blank=True, default="", db_default="")

    class Meta:
        ordering = ["-created_at", "-pk"]


# ── the weekly check (fund.weekly) ───────────────────────────────────────────────

class WeekStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "مفعّل"
    SETTLED = "SETTLED", "مُسوّى"


class ProgrammeWeek(models.Model):
    """A FUND programme activated for one week (Saturday to Friday): its quorum reserved from the category pool.
    Settled seven days after the week ends: what was not due goes back (RELEASE)."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="fund_weeks")
    week_start = models.DateField()
    status = models.CharField(max_length=10, choices=WeekStatus.choices, default=WeekStatus.ACTIVE)
    reserved = models.PositiveBigIntegerField(help_text="Agorot: the quorum reserved at activation.")
    final_due = models.PositiveBigIntegerField(null=True, blank=True)
    released = models.PositiveBigIntegerField(null=True, blank=True)
    weekly_check = models.ForeignKey("fund.WeeklyCheck", on_delete=models.PROTECT, null=True, blank=True,
                                     related_name="activated")
    activated_at = models.DateTimeField(auto_now_add=True)
    settled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-week_start"]
        constraints = [models.UniqueConstraint(fields=["programme", "week_start"], name="one_fund_week_per_programme")]


class CheckTrigger(models.TextChoices):
    SCHEDULE = "SCHEDULE", "مجدول"
    LAZY = "LAZY", "تلقائي عند الطلب"
    ADMIN = "ADMIN", "المشرف"
    DEMO = "DEMO", "عرض"


class WeeklyCheck(models.Model):
    """One per target week. log: per category the balance before, the waiting programmes (quorum, checks waited),
    the chosen set, the total reserved and the balance after."""

    target_week = models.DateField(unique=True)
    trigger = models.CharField(max_length=10, choices=CheckTrigger.choices)
    run_at = models.DateTimeField(auto_now_add=True)
    log = models.JSONField(default=dict)

    class Meta:
        ordering = ["-target_week"]


class ProgrammeQueue(models.Model):
    """How many checks a FUND programme has waited since its last activation."""

    programme = models.OneToOneField("programmes.Programme", on_delete=models.CASCADE, related_name="fund_queue")
    checks_waited = models.PositiveIntegerField(default=0)


class ShortfallAlert(models.Model):
    """A settled week owes more than the pool can reserve (a day verified after settlement)."""

    programme_week = models.ForeignKey(ProgrammeWeek, on_delete=models.PROTECT, related_name="shortfalls")
    amount = models.PositiveBigIntegerField(help_text="Agorot still missing.")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)


# ── daily support payments (fund.daily) ──────────────────────────────────────────

class DailyPayment(models.Model):
    """The fund's share for one business-day of a FUND programme, paid from Wathb's wallet to the business owner's
    support wallet once every worker of that day confirmed (or was marked absent)."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="daily_payments")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="daily_payments")
    work_date = models.DateField()
    confirmed_workers = models.PositiveIntegerField(help_text="Counted (at most the business's daily capacity).")
    rate = models.PositiveBigIntegerField(help_text="Agorot per confirmed worker-day.")
    amount = models.PositiveBigIntegerField(help_text="Agorot.")
    reference = models.CharField(max_length=100, help_text="The transfer reference.")
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    recorded_at = models.DateTimeField(auto_now_add=True)
    # The business confirms receipt or says «لم يصلني» (once), as for the institutions' weekly support payments.
    business_status = models.CharField(max_length=20, choices=BusinessConfirmation.choices,
                                       default=BusinessConfirmation.PENDING)
    business_responded_at = models.DateTimeField(null=True, blank=True)
    business_responded_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
                                              related_name="+")
    # «تم الحل»: the admin closed a «لم يصلني» after talking to both sides (the payment itself does not change).
    admin_resolved_at = models.DateTimeField(null=True, blank=True)
    admin_resolution_notes = models.TextField(blank=True, default="", db_default="")
    # The one reminder when the business had not answered a day later (programmes.support_reminders).
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-work_date", "business_id"]
        constraints = [models.UniqueConstraint(fields=["programme", "business", "work_date"],
                                               name="one_daily_payment_per_business_day")]


class WorkerAbsence(models.Model):
    """The admin marked a worker absent for a day, on the business's word: not counted, does not block the day.
    The worker is told and can dispute (a dispute holds the business like any complaint)."""

    assignment = models.OneToOneField("assignments.Assignment", on_delete=models.CASCADE, related_name="fund_absence")
    marked_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class DailyReminder(models.Model):
    """A reminder sent once: to the worker to confirm his wage, or to the business to declare it paid."""

    assignment = models.ForeignKey("assignments.Assignment", on_delete=models.CASCADE, related_name="fund_reminders")
    kind = models.CharField(max_length=10)  # WORKER | BUSINESS
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["assignment", "kind"], name="one_daily_reminder_per_kind")]
