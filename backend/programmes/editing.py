"""Creating and changing a programme and its memberships: one rule for the admin API (programmes/admin_api.py) and the
admin web panel (adminweb/programmes_edit.py), so the two can never differ.

- Before the start date every field may change. After it, only a later end_date, a higher support_budget, the
  descriptive fields (donor, region, worker_visibility, mou_signed, data_sharing_signed) and the weekly cap on
  supported days. The payer is fixed once the programme started or any transfer was recorded (ProgrammeMoney).
  support_cap_per_day always equals support_per_day. A cancelled programme does not change.
- A weekly cap (the programme-wide one, or a business's own) changed after the start counts from the next week only
  (ProgrammeCapChange; programmes.ledger reads the cap in force for each week), so it never changes what is owed for
  days already worked.
- Placements (docs/PLACEMENTS.md): the kind is fixed once the programme started, like the payer, and so is the pay
  period; the other placement settings (grace, absence threshold, hours caps, retention) may change at any time.
  A PLACEMENT kind is refused while PLACEMENTS_ENABLED is off.
- Every change is audited with each changed field's old and new value.
"""
import datetime

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from programmes import services
from programmes.models import (
    Eligibility, FundingPath, InstitutionKind, Payer, ProgrammeCapChange, ProgrammeKind, ProgrammeMoney, Stage,
)

DEFAULT_SHARE_METHOD = {
    FundingPath.FUND: "يدفع صندوق وَثْب حصة الدعم لكل منشأة أسبوعيًا من حساب الحملات المخصص، بعد كشف الأيام الموثّقة.",
    FundingPath.INSTITUTION_INDIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من تمويل مانحها، بعد كشف الأيام الموثّقة.",
    FundingPath.INSTITUTION_DIRECT: "تدفع المؤسسة حصتها لكل منشأة أسبوعيًا من ميزانيتها، بعد كشف الأيام الموثّقة.",
}
WATHB_SHARE_METHOD = ("يدفع وَثْب حصة المؤسسة لكل منشأة يوميًا من رصيد البرنامج الذي حوّلته المؤسسة إليه، بعد أن "
                      "يؤكد العمال استلام أجورهم.")
PAYER_DISABLED = "«وَثْب يدفع عنكم» غير متاح بعد."
PLACEMENTS_DISABLED = "برامج التشغيل الممتد غير متاحة بعد."
CANCELLED_LOCKED = "أُلغي البرنامج قبل بدايته، فلا يُعدَّل ولا تُضاف إليه منشآت."
PAYER_LOCKED = "لا يتغيّر الدافع بعد بداية البرنامج أو بعد تسجيل أي تحويل."
STARTED_LOCKED = "بدأ البرنامج: يمكن فقط تأخير تاريخ النهاية أو زيادة الميزانية."

DESCRIPTIVE = ("donor", "region", "worker_visibility", "mou_signed", "data_sharing_signed")
# Placement settings (section 5 of docs/PLACEMENTS.md). PLACEMENT_FIXED are fixed once started, like the payer.
PLACEMENT_FIXED = ("kind", "pay_period")
PLACEMENT_TUNABLE = ("pay_grace_days", "absence_threshold_days", "daily_hours_cap", "weekly_hours_cap",
                     "retention_months")
PLACEMENT_FIELDS = (*PLACEMENT_FIXED, *PLACEMENT_TUNABLE)
# Fields the admin sets. Before the start date any of them may change; after it, only AFTER_START.
EDITABLE = ("name", "institution", "funding_path", "payer", "category", "start_date", "end_date",
            "reference_daily_wage", "support_per_day", "operating_days_per_week", "support_budget", "eligibility",
            "share_payment_method", "weekly_days_cap_per_business", *DESCRIPTIVE, *PLACEMENT_FIELDS)
AFTER_START = ("end_date", "support_budget", "weekly_days_cap_per_business", *DESCRIPTIVE, *PLACEMENT_TUNABLE)
REQUIRED = ("name", "institution", "category", "start_date", "end_date", "reference_daily_wage", "support_per_day",
            "support_budget")
SATURDAY = 5


def default_share_method(funding_path, payer):
    return WATHB_SHARE_METHOD if payer == Payer.WATHB else DEFAULT_SHARE_METHOD[funding_path]


class EditError(Exception):
    """code: cancelled, payer_disabled, payer, started, invalid (errors: {field: message})."""

    def __init__(self, code, detail, locked_fields=None, errors=None):
        super().__init__(detail)
        self.code, self.detail = code, detail
        self.locked_fields, self.errors = locked_fields or [], errors or {}


def has_started(programme, today=None):
    return programme.stage != Stage.BEFORE_START


def locked_fields(programme):
    """What the admin cannot change now (the panel shows them read-only, with why)."""
    if programme.cancelled_on:
        return list(EDITABLE)
    locked = [] if not has_started(programme) else [f for f in EDITABLE if f not in AFTER_START]
    if "payer" not in locked and ProgrammeMoney.objects.filter(programme=programme).exists():
        locked.append("payer")
    return locked


def _validation_errors(exc):
    return exc.message_dict if hasattr(exc, "message_dict") else {"non_field_errors": exc.messages}


def _check_memberships(programme):
    """A business is in at most one programme for overlapping dates."""
    for m in programme.memberships.select_related("business"):
        clash = services.overlapping_membership(m.business, m.first_day, m.last_day, exclude_pk=m.pk)
        if clash:
            raise ValidationError({"businesses": f"«{m.business.legal_name}» في «{clash.programme.name}» في الفترة نفسها."})


# ── creating ────────────────────────────────────────────────────────────────────

def create_programme(values, actor=None):
    """values: parsed fields (EDITABLE), the REQUIRED ones among them. Defaults as the admin API always set them.
    Raises EditError."""
    institution = values["institution"]
    values = dict(values)
    values.setdefault("funding_path", FundingPath.FUND if institution.kind == InstitutionKind.WATHB_FUND
                      else FundingPath.INSTITUTION_INDIRECT)
    values.setdefault("eligibility", Eligibility.OPEN)
    values.setdefault("operating_days_per_week", 6)
    values.setdefault("payer", Payer.INSTITUTION)
    values.setdefault("kind", ProgrammeKind.DAILY)
    if values["payer"] == Payer.WATHB and not settings.WATHB_PAYS_ENABLED:
        raise EditError("payer_disabled", PAYER_DISABLED)
    if values["kind"] == ProgrammeKind.PLACEMENT and not settings.PLACEMENTS_ENABLED:
        raise EditError("placements_disabled", PLACEMENTS_DISABLED)
    values["share_payment_method"] = values.get("share_payment_method") or default_share_method(
        values["funding_path"], values["payer"])
    try:
        return services.create_programme(actor=actor, support_cap_per_day=values["support_per_day"], **values)
    except ValidationError as exc:
        raise EditError("invalid", "تحقق من البيانات.", errors=_validation_errors(exc))


# ── changing ────────────────────────────────────────────────────────────────────

def _display(field, value):
    return str(value.pk if field == "institution" else value)


def update_programme(programme, values, actor=None, ip=None, today=None):
    """Applies values (parsed EDITABLE fields) to a programme the caller holds with select_for_update. Returns
    {field: [old, new]} of what changed. Raises EditError; nothing is saved then."""
    if programme.cancelled_on:
        raise EditError("cancelled", CANCELLED_LOCKED)
    started = has_started(programme, today)
    if values.get("payer") == Payer.WATHB and programme.payer != Payer.WATHB and not settings.WATHB_PAYS_ENABLED:
        raise EditError("payer_disabled", PAYER_DISABLED)
    if "payer" in values and values["payer"] != programme.payer and (
            started or ProgrammeMoney.objects.filter(programme=programme).exists()):
        raise EditError("payer", PAYER_LOCKED, locked_fields=["payer"])
    if values.get("kind") == ProgrammeKind.PLACEMENT and programme.kind != ProgrammeKind.PLACEMENT \
            and not settings.PLACEMENTS_ENABLED:
        raise EditError("placements_disabled", PLACEMENTS_DISABLED)
    if started:
        locked = [k for k in values if k not in AFTER_START]
        if "end_date" in values and values["end_date"] <= programme.end_date:
            locked.append("end_date")
        if "support_budget" in values and values["support_budget"] <= programme.support_budget:
            locked.append("support_budget")
        if locked:
            raise EditError("started", STARTED_LOCKED, locked_fields=locked)
    old_cap = programme.weekly_days_cap_per_business
    changes = {k: [_display(k, getattr(programme, k)), _display(k, v)] for k, v in values.items()
               if getattr(programme, k) != v}
    for k, v in values.items():
        setattr(programme, k, v)
    if not programme.share_payment_method:  # emptied by the admin: the path's default text
        programme.share_payment_method = default_share_method(programme.funding_path, programme.payer)
    elif "payer" in changes and programme.share_payment_method in (WATHB_SHARE_METHOD, *DEFAULT_SHARE_METHOD.values()):
        programme.share_payment_method = default_share_method(programme.funding_path, programme.payer)
    programme.support_cap_per_day = programme.support_per_day
    try:
        programme.full_clean()
        programme.save()
        _check_memberships(programme)
    except ValidationError as exc:
        raise EditError("invalid", "تحقق من البيانات.", errors=_validation_errors(exc))
    if not started and ({"start_date", "end_date"} & set(changes)):
        for m in programme.memberships.select_related("business"):
            services.relink_open_jobs(m.business, actor, reason="programme_dates_changed")
    if "operating_days_per_week" in changes:  # only before the start: no day worked yet
        for m in programme.memberships.select_related("business").filter(business__capacity__isnull=False):
            m.weekly_cap = m.business.capacity * programme.operating_days_per_week
            m.save(update_fields=["weekly_cap"])
    if "weekly_days_cap_per_business" in changes and started:
        effective = _schedule_cap(programme, None, old_cap, programme.weekly_days_cap_per_business, actor, today)
        changes["weekly_days_cap_per_business"].append(f"from {effective}")
    if changes:
        services.audit(actor, "programme_updated", "Programme", programme.pk, ip=ip, changes=changes)
    return changes


# ── the weekly cap on supported days ────────────────────────────────────────────

def week_of(day):
    return day - datetime.timedelta(days=(day.weekday() - SATURDAY) % 7)


def next_week(today=None):
    """The Saturday after this week: where a cap changed now starts to count."""
    return week_of(today or timezone.localdate()) + datetime.timedelta(days=7)


def _schedule_cap(programme, business, old, new, actor, today=None):
    """Records new as counting from the next week; on the first change, old as counting from the first week."""
    rows = ProgrammeCapChange.objects.filter(programme=programme, business=business)
    effective = next_week(today)
    if not rows.exists():
        ProgrammeCapChange.objects.create(programme=programme, business=business, cap=old,
                                          effective_from=week_of(programme.start_date), created_by=actor)
    rows.filter(effective_from__gte=effective).delete()  # a later change the same week replaces the pending one
    ProgrammeCapChange.objects.create(programme=programme, business=business, cap=new, effective_from=effective,
                                      created_by=actor)
    return effective


def change_business_cap(membership, cap, actor=None, ip=None, today=None):
    """A business's own weekly cap: at once before the programme starts, from the next week after it. Returns the
    week it counts from (None: at once)."""
    programme = membership.programme
    if programme.cancelled_on:
        raise EditError("cancelled", CANCELLED_LOCKED)
    if cap == membership.weekly_cap:
        return None
    old = membership.weekly_cap
    effective = _schedule_cap(programme, membership.business, old, cap, actor, today) \
        if has_started(programme, today) else None
    membership.weekly_cap = cap
    membership.save(update_fields=["weekly_cap"])
    services.audit(actor, "programme_business_cap_changed", "ProgrammeBusiness", membership.pk, ip=ip,
                   programme_id=programme.pk, business_id=membership.business_id,
                   changes={"weekly_cap": [str(old), str(cap)] + ([f"from {effective}"] if effective else [])})
    return effective


# ── memberships ─────────────────────────────────────────────────────────────────

LEAVE_ALREADY = "غادرت المنشأة البرنامج من قبل."
LEAVE_RANGE = "تاريخ المغادرة بين انضمام المنشأة ونهاية البرنامج."


def leave(membership, left_on, actor=None, ip=None):
    """The checks of the admin API's «leave», then services.leave_business. Raises EditError."""
    if membership.left_on:
        raise EditError("left", LEAVE_ALREADY)
    if not membership.first_day <= left_on <= membership.programme.end_date:
        raise EditError("left_on", LEAVE_RANGE, errors={"left_on": LEAVE_RANGE})
    return services.leave_business(membership, left_on, actor=actor, ip=ip)


def removal_blocker(membership):
    """Why a membership cannot be removed (it has a statement line, a payment or a worked day), or None."""
    from fund.models import DailyPayment
    from programmes import ledger
    from programmes.models import StatementLine, SupportPayment
    programme, business = membership.programme, membership.business
    if StatementLine.objects.filter(statement__programme=programme, business=business).exists():
        return "statement_lines"
    if SupportPayment.objects.filter(line__statement__programme=programme, line__business=business).exists() \
            or DailyPayment.objects.filter(programme=programme, business=business).exists():
        return "payments"
    if any(d.business_id == business.pk for d in ledger.days(programme, timezone.localdate())):
        return "days"
    return None


def remove(membership, actor=None, ip=None):
    """Only a membership with nothing recorded; otherwise set left_on (leave). Raises EditError."""
    blocker = removal_blocker(membership)
    if blocker:
        raise EditError("in_use", blocker)
    programme_id, business = membership.programme_id, membership.business
    pk = membership.pk
    membership.delete()
    services.audit(actor, "programme_business_removed", "ProgrammeBusiness", pk, ip=ip, programme_id=programme_id,
                   business_id=business.pk)
    services.relink_open_jobs(business, actor, reason="business_removed")
