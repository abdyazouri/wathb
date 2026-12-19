"""The reserved wage balance for supported days (docs/reserved-wage-balance.md). Money in integer agorot.

A business prepays its share of a supported week into a balance per programme (ReserveAccount: free, committed to a
funded seat, held for a confirmed day). On a confirmed completion Wathb pays the worker the full wage in one transfer
(WagePayout): the business share from that balance, the support share from the fund's week or the «وَثْب يدفع عنكم»
balance. Every movement is a ReserveEntry; nothing is ever deleted.
"""
from django.db import models
from django.db.models import F, Q


class WeekStatus(models.TextChoices):
    REQUESTED = "REQUESTED", "طُلب التمويل"
    RUNNING = "RUNNING", "يجري"
    NOT_RUNNING = "NOT_RUNNING", "لم يجرِ"
    CLOSED = "CLOSED", "أُغلق"


class ReserveWeek(models.Model):
    """A supported week of one programme under the reserved wage balance: 6 work days (Friday off), its timeline
    (request, deadline, replacement deadline, close) and, once it runs, the support it may spend."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="reserve_weeks")
    week_start = models.DateField(help_text="The first calendar day of the week.")
    first_day = models.DateField()
    last_day = models.DateField()
    work_days = models.PositiveSmallIntegerField()
    request_at = models.DateTimeField()
    deadline = models.DateTimeField()
    replacement_deadline = models.DateTimeField()
    closes_at = models.DateTimeField()
    status = models.CharField(max_length=12, choices=WeekStatus.choices, default=WeekStatus.REQUESTED)
    support_reserved = models.PositiveBigIntegerField(default=0, help_text="Agorot the support side set aside.")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-week_start"]
        constraints = [models.UniqueConstraint(fields=["programme", "week_start"], name="one_reserve_week")]


class ReserveAccount(models.Model):
    """«الرصيد المحجوز» of one business in one programme: free (can fund a seat or go back), committed (secured
    for a funded seat), held (for confirmed days awaiting payout or a dispute). Never below zero."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="reserve_accounts")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="reserve_accounts")
    free = models.BigIntegerField(default=0)
    committed = models.BigIntegerField(default=0)
    held = models.BigIntegerField(default=0)
    last_source_wallet = models.CharField(max_length=30, blank=True, default="")
    last_source_provider = models.CharField(max_length=30, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["programme", "business"], name="one_reserve_account"),
            models.CheckConstraint(condition=Q(free__gte=0) & Q(committed__gte=0) & Q(held__gte=0),
                                   name="reserve_account_never_negative"),
        ]

    @property
    def total(self):
        return self.free + self.committed + self.held


class EntryKind(models.TextChoices):
    TOPUP = "TOPUP", "تحويل وارد"
    TOPUP_VOID = "TOPUP_VOID", "إلغاء تحويل وارد"
    COMMIT = "COMMIT", "حجز لمقعد"
    UNCOMMIT = "UNCOMMIT", "فكّ حجز المقعد"
    HOLD = "HOLD", "تعليق ليوم مؤكَّد"
    RELEASE = "RELEASE", "تحرير بعد الحسم"
    PAYOUT = "PAYOUT", "دفع أجر"
    PAYOUT_FAILED = "PAYOUT_FAILED", "تحويل أجر فشل فعاد معلّقًا"
    REFUND = "REFUND", "إعادة"
    REFUND_FEE = "REFUND_FEE", "رسوم الإعادة"


class ReserveEntry(models.Model):
    """Append-only: every change of a ReserveAccount (amount > 0; the kind gives the direction)."""

    account = models.ForeignKey(ReserveAccount, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField(max_length=20, choices=EntryKind.choices)
    amount = models.PositiveBigIntegerField()
    seat = models.ForeignKey("reserve.ReserveSeat", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    payout = models.ForeignKey("reserve.WagePayout", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    topup = models.ForeignKey("reserve.ReserveTopUp", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    refund = models.ForeignKey("reserve.ReserveRefund", on_delete=models.PROTECT, null=True, blank=True,
                               related_name="+")
    actor = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]


class SeatStatus(models.TextChoices):
    INVITED = "INVITED", "بانتظار التحويل"
    FUNDED = "FUNDED", "مموَّل"
    EXPIRED = "EXPIRED", "فات الموعد"
    CANCELLED = "CANCELLED", "لم يجرِ الأسبوع"
    CLOSED = "CLOSED", "أُغلق"


class ReserveSeat(models.Model):
    """A business's place in one supported week: its share (capacity × work days × (reference wage − support)),
    what was requested (the share less its free balance at the request), the part still committed, and what its
    confirmed days used. A replacement seat (replaces) is for that week only."""

    week = models.ForeignKey(ReserveWeek, on_delete=models.PROTECT, related_name="seats")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="reserve_seats")
    capacity = models.PositiveIntegerField()
    share = models.PositiveBigIntegerField()
    requested = models.PositiveBigIntegerField()
    committed = models.PositiveBigIntegerField(default=0)
    used = models.PositiveBigIntegerField(default=0)
    status = models.CharField(max_length=10, choices=SeatStatus.choices, default=SeatStatus.INVITED)
    replaces = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="replacements")
    deadline = models.DateTimeField()
    invited_at = models.DateTimeField(auto_now_add=True)
    funded_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["week", "pk"]
        constraints = [models.UniqueConstraint(fields=["week", "business"], name="one_seat_per_business_week")]


class ClaimStatus(models.TextChoices):
    OPEN = "OPEN", "بانتظار المطابقة"
    MATCHED = "MATCHED", "طوبق"
    REJECTED = "REJECTED", "لم يُطابق"


class TopUpClaim(models.Model):
    """«أعلمنا بتحويلك»: a business says it transferred; the admin matches it to a recorded top-up (it adds nothing
    by itself)."""

    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="+")
    business = models.ForeignKey("accounts.BusinessProfile", on_delete=models.PROTECT, related_name="+")
    amount = models.PositiveBigIntegerField()
    reference = models.CharField(max_length=100)
    source_wallet = models.CharField(max_length=30)
    status = models.CharField(max_length=10, choices=ClaimStatus.choices, default=ClaimStatus.OPEN)
    created_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class ReserveTopUp(models.Model):
    """Money a business sent to Wathb's merchant wallet, recorded by the admin. amount_credited = what reached the
    balance (amount_sent − fee when the business bears it)."""

    account = models.ForeignKey(ReserveAccount, on_delete=models.PROTECT, related_name="topups")
    amount_sent = models.PositiveBigIntegerField()
    fee = models.PositiveBigIntegerField(default=0)
    amount_credited = models.PositiveBigIntegerField()
    received_on = models.DateField()
    reference = models.CharField(max_length=100, unique=True)
    source_wallet = models.CharField(max_length=30)
    source_provider = models.CharField(max_length=30)
    claim = models.OneToOneField(TopUpClaim, on_delete=models.PROTECT, null=True, blank=True, related_name="topup")
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    voided_at = models.DateTimeField(null=True, blank=True)
    voided_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    void_reason = models.CharField(max_length=300, blank=True, default="")


class PayoutStatus(models.TextChoices):
    SHORT = "SHORT", "الرصيد لا يكفي"
    HELD = "HELD", "معلّق لاعتراض"
    QUEUED = "QUEUED", "بانتظار التحويل"
    SENT = "SENT", "حُوِّل"
    RELEASED = "RELEASED", "حُرِّر بالحسم"


class WagePayout(models.Model):
    """The full wage of one worker for one supported day, paid by Wathb in one transfer: business_share from the
    business's reserved balance + support_share from the programme. One per wage (the first guard against a double
    payout)."""

    obligation = models.OneToOneField("wages.WageObligation", on_delete=models.PROTECT, related_name="reserve_payout")
    week = models.ForeignKey(ReserveWeek, on_delete=models.PROTECT, related_name="payouts")
    seat = models.ForeignKey(ReserveSeat, on_delete=models.PROTECT, related_name="payouts")
    work_date = models.DateField()
    wage = models.PositiveBigIntegerField()
    business_share = models.PositiveBigIntegerField()
    support_share = models.PositiveBigIntegerField()
    payee_wallet = models.CharField(max_length=20)
    payee_provider = models.CharField(max_length=30)
    status = models.CharField(max_length=10, choices=PayoutStatus.choices)
    due_at = models.DateTimeField()
    short_reason = models.CharField(max_length=40, blank=True, default="")
    decision_note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_at", "pk"]
        constraints = [models.CheckConstraint(condition=Q(wage=F("business_share") + F("support_share")),
                                              name="payout_shares_add_up")]


class PayoutTransfer(models.Model):
    """Each transfer of a payout (the reference is unique). A failed one stays, marked, before a new one."""

    payout = models.ForeignKey(WagePayout, on_delete=models.PROTECT, related_name="transfers")
    reference = models.CharField(max_length=100, unique=True)
    # False: sent through Jawwal Pay's transfer code and recorded without the number from its message; reference is
    # then our own record id (USSD-<payout>-<n>), kept for the admin and never shown to the worker.
    reference_entered = models.BooleanField(default=True)
    fee = models.PositiveBigIntegerField(default=0)
    sent_at = models.DateTimeField(auto_now_add=True)
    sent_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    failed_at = models.DateTimeField(null=True, blank=True)
    failed_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    failed_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        ordering = ["sent_at", "pk"]


class RefundStatus(models.TextChoices):
    DUE = "DUE", "مستحقة"
    SENT = "SENT", "أُعيدت"
    CANCELLED = "CANCELLED", "أُلغيت"


class ReserveRefund(models.Model):
    """Money going back to a business, to the last wallet it paid from, in one transfer."""

    account = models.ForeignKey(ReserveAccount, on_delete=models.PROTECT, related_name="refunds")
    amount = models.PositiveBigIntegerField()
    fee = models.PositiveBigIntegerField(default=0)
    destination_wallet = models.CharField(max_length=30)
    destination_provider = models.CharField(max_length=30)
    due_by = models.DateTimeField()
    status = models.CharField(max_length=10, choices=RefundStatus.choices, default=RefundStatus.DUE)
    reason = models.CharField(max_length=40)
    reference = models.CharField(max_length=100, unique=True, null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)


class DemoClock(models.Model):
    """The demo service only (DEMO_MODE): the moment a «وَثْب يدفع عنكم» programme's reserve cycle has been moved to
    (reserve/demo.py), so its deadlines can be walked through in one sitting. Never used in production."""

    programme = models.OneToOneField("programmes.Programme", on_delete=models.CASCADE, related_name="demo_clock")
    now = models.DateTimeField()
    last_day = models.DateField(null=True, blank=True, help_text="The last work day whose end was reached.")
    pending_confirm = models.BooleanField(default=False, help_text="That day's 24 hours have not been reached yet.")
    offset_seconds = models.BigIntegerField(default=0, help_text="How far the demo service's clock is ahead of real "
                                                                  "time (reserve/demo_time.py).")


class AccountKind(models.TextChoices):
    MERCHANT_WALLET = "MERCHANT_WALLET", "المحفظة التجارية"
    BANK = "BANK", "حساب بنكي"
    OTHER = "OTHER", "حساب آخر"


class MoneyAccount(models.Model):
    """A real account that holds Wathb money (the merchant wallet, a bank account the fund uses…)."""

    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=20, choices=AccountKind.choices)
    last4 = models.CharField(max_length=4, blank=True, default="")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Reconciliation(models.Model):
    """One count of every account holding Wathb money: the sum of their snapshots against what the app says Wathb holds
    at that moment (the fund, «وَثْب يدفع عنكم» budgets, the reserved balances and the operating money)."""

    as_of = models.DateTimeField()
    app_total = models.BigIntegerField()
    snapshot_total = models.BigIntegerField()
    breakdown = models.JSONField(default=dict)
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-as_of", "-pk"]

    @property
    def difference(self):
        return self.snapshot_total - self.app_total


class AccountSnapshot(models.Model):
    """The actual balance of one account at a moment, as its statement shows (entered by the admin)."""

    account = models.ForeignKey(MoneyAccount, on_delete=models.PROTECT, related_name="snapshots")
    reconciliation = models.ForeignKey(Reconciliation, on_delete=models.PROTECT, null=True, blank=True,
                                       related_name="snapshots")
    as_of = models.DateTimeField()
    balance = models.BigIntegerField()
    recorded_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="+")
    note = models.CharField(max_length=300, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-as_of", "-pk"]


class OperatingKind(models.TextChoices):
    FUNDING = "FUNDING", "تمويل تشغيلي من وَثْب"
    PAYOUT_FEE = "PAYOUT_FEE", "رسوم تحويل يتحملها وَثْب"
    ADJUSTMENT = "ADJUSTMENT", "تسوية بسبب مكتوب"


class OperatingEntry(models.Model):
    """Wathb's operating money inside its accounts: the funding that covers transfer fees, and those fees."""

    kind = models.CharField(max_length=12, choices=OperatingKind.choices)
    amount = models.BigIntegerField(help_text="Signed agorot: FUNDING +, PAYOUT_FEE −.")
    reference = models.CharField(max_length=100, blank=True, default="")
    note = models.CharField(max_length=300, blank=True, default="")
    payout_transfer = models.OneToOneField(PayoutTransfer, on_delete=models.PROTECT, null=True, blank=True,
                                           related_name="operating_fee")
    actor = models.ForeignKey("accounts.User", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
