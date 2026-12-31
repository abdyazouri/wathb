"""Placements, phase 2 rules (docs/PLACEMENTS.md, section 8): posting a placement, who sees it, one application,
one offer, one acceptance, and the frozen seat. Shared by the API, the admin and the portal; every change is
audited. Money states are not touched here."""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts import wage_wallet
from accounts.test_data import is_test_worker
from moderation.blocking import blocked_user_ids
from placements.models import (
    HELD_SEAT_STATUSES, OPEN_SEAT_STATUSES, Placement, PlacementApplication, PlacementApplicationStatus,
    PlacementSeat, PlacementStatus, SeatStatus, Speciality,
)
from programmes.models import ProgrammeBusiness, ProgrammeKind
from programmes.services import audit, worker_programme_filter

OPEN_PLACEMENT_STATUSES = (PlacementStatus.PUBLISHED, PlacementStatus.RUNNING)
EDITABLE = ("title", "description", "speciality", "category", "location_address", "location_city", "start_date",
            "end_date", "working_weekdays", "start_time", "end_time", "daily_wage", "seat_count")

MESSAGES = {
    "not_host": "تنشر فرص العمل الممتدة منشأة مشاركة في برنامج تشغيل ممتد فقط.",
    "not_placement_programme": "هذا البرنامج ليس برنامج تشغيل ممتد.",
    "outside_programme": "تواريخ فرصة العمل الممتدة يجب أن تكون ضمن مدة البرنامج ومدة مشاركة المنشأة فيه.",
    "dates": "تاريخ النهاية يجب أن يكون في تاريخ البداية أو بعده.",
    "past": "تاريخ البداية لا يكون في الماضي.",
    "weekdays": "اختر يوم عمل واحدًا في الأسبوع على الأقل.",
    "times": "يجب أن يكون وقت الانتهاء بعد وقت البدء.",
    "daily_hours": "ساعات اليوم تتجاوز الحد الأعلى في البرنامج ({cap} ساعة).",
    "weekly_hours": "ساعات الأسبوع تتجاوز الحد الأعلى في البرنامج ({cap} ساعة).",
    "wage": "يجب أن يكون الأجر اليومي أكبر من صفر.",
    "seats": "عدد المقاعد من ١ إلى ٢٠٠.",
    "category": "فئة غير معروفة أو موقوفة.",
    "speciality": "تخصص غير معروف أو موقوف.",
    "not_draft": "تُعدَّل فرصة العمل الممتدة وهي مسودة فقط.",
    "not_publishable": "تُنشر فرصة العمل الممتدة وهي مسودة فقط.",
    "cannot_cancel": "لا تُلغى فرصة عمل ممتدة بدأت أو فيها مقاعد مقبولة.",
    "not_open": "فرصة العمل الممتدة هذه غير متاحة للتقدّم.",
    "already_applied": "لقد تقدّمت لفرصة العمل الممتدة هذه مسبقًا.",
    "not_pending": "الطلب ليس قيد الانتظار.",
    "no_seats": "اكتمل عدد المقاعد في فرصة العمل الممتدة هذه.",
    "not_offered": "لا يوجد عرض ينتظر ردّك.",
    "already_seated": "لديك مقعد نشط في فرصة عمل ممتدة أخرى. لا يمكن قبول مقعد ثانٍ قبل انتهائه.",
    "cannot_withdraw": "يُسحب الطلب وهو قيد الانتظار فقط.",
    "worker_not_verified": "لا يمكنك التقدّم لفرص العمل قبل توثيق حسابك.",
    "wrong_side": "هذه الفرصة ليست متاحة لحسابك.",
}


class PlacementError(Exception):
    """code: a MESSAGES key; field: the form field it belongs to, or None."""

    def __init__(self, code, field=None, **fmt):
        self.code, self.field = code, field
        self.detail = MESSAGES[code].format(**fmt)
        super().__init__(self.detail)


# ── posting ──────────────────────────────────────────────────────────────────────

def host_membership(business, programme):
    """The business's membership in the programme, if it is a placement programme the business is in."""
    if programme is None or programme.kind != ProgrammeKind.PLACEMENT or programme.cancelled_on:
        return None
    return ProgrammeBusiness.objects.filter(programme=programme, business=business).first()


def validate(placement, membership, for_publish=False):
    """The posting rules (section 8): in the programme, inside its dates and the membership's, hours under the caps.
    Raises PlacementError."""
    programme = placement.programme
    if membership is None:
        raise PlacementError("not_host")
    if programme.kind != ProgrammeKind.PLACEMENT:
        raise PlacementError("not_placement_programme")
    if placement.start_date is None or placement.end_date is None or placement.start_date > placement.end_date:
        raise PlacementError("dates", "end_date")
    if for_publish and placement.start_date < timezone.localdate():
        raise PlacementError("past", "start_date")
    if not (membership.first_day <= placement.start_date and placement.end_date <= membership.last_day):
        raise PlacementError("outside_programme", "start_date")
    if not placement.weekdays:
        raise PlacementError("weekdays", "working_weekdays")
    hours = placement.daily_hours()
    if hours is None:
        raise PlacementError("times", "end_time")
    if programme.daily_hours_cap and hours > Decimal(programme.daily_hours_cap):
        raise PlacementError("daily_hours", "end_time", cap=programme.daily_hours_cap)
    weekly = hours * len(placement.weekdays)
    if programme.weekly_hours_cap and weekly > Decimal(programme.weekly_hours_cap):
        raise PlacementError("weekly_hours", "working_weekdays", cap=programme.weekly_hours_cap)
    if not placement.daily_wage or placement.daily_wage <= 0:
        raise PlacementError("wage", "daily_wage")
    if not 1 <= (placement.seat_count or 0) <= 200:
        raise PlacementError("seats", "seat_count")
    from jobs import categories
    if not categories.choosable(placement.category):
        raise PlacementError("category", "category")
    if placement.speciality_id and not Speciality.objects.filter(pk=placement.speciality_id, active=True).exists():
        raise PlacementError("speciality", "speciality")


@transaction.atomic
def create_placement(business, programme, values, actor, ip=None):
    membership = host_membership(business, programme)
    placement = Placement(programme=programme, business=business, created_by=actor,
                          **{k: v for k, v in values.items() if k in EDITABLE})
    validate(placement, membership)
    placement.save()
    audit(actor, "placement_created", "Placement", placement.pk, ip=ip, programme_id=programme.pk, business_id=business.pk,
          start_date=str(placement.start_date), end_date=str(placement.end_date), daily_wage=placement.daily_wage,
          seat_count=placement.seat_count)
    return placement


@transaction.atomic
def update_placement(placement, values, actor, ip=None):
    if placement.status != PlacementStatus.DRAFT:
        raise PlacementError("not_draft")
    changes = {}
    for k, v in values.items():
        if k in EDITABLE and getattr(placement, k if k != "speciality" else "speciality_id") != (getattr(v, "pk", v)):
            changes[k] = [str(getattr(placement, k)), str(v)]
            setattr(placement, k, v)
    validate(placement, host_membership(placement.business, placement.programme))
    placement.save()
    if changes:
        audit(actor, "placement_updated", "Placement", placement.pk, ip=ip, changes=changes)
    return changes


@transaction.atomic
def publish_placement(placement, actor, ip=None):
    placement = Placement.objects.select_for_update().select_related("programme", "business").get(pk=placement.pk)
    if placement.status != PlacementStatus.DRAFT:
        raise PlacementError("not_publishable")
    validate(placement, host_membership(placement.business, placement.programme), for_publish=True)
    today = timezone.localdate()
    placement.status = PlacementStatus.RUNNING if placement.start_date <= today else PlacementStatus.PUBLISHED
    placement.published_at = timezone.now()
    placement.save(update_fields=["status", "published_at"])
    audit(actor, "placement_published", "Placement", placement.pk, ip=ip, status=placement.status)
    return placement


@transaction.atomic
def cancel_placement(placement, actor, reason="", ip=None):
    placement = Placement.objects.select_for_update().get(pk=placement.pk)
    if placement.status not in (PlacementStatus.DRAFT, PlacementStatus.PUBLISHED) \
            or placement.seats.filter(status__in=HELD_SEAT_STATUSES).exists():
        raise PlacementError("cannot_cancel")
    for seat in placement.seats.filter(status=SeatStatus.OFFERED):
        _drop_offer(seat, actor, "placement_cancelled", ip)
    placement.applications.filter(status__in=[PlacementApplicationStatus.PENDING, PlacementApplicationStatus.OFFERED]) \
        .update(status=PlacementApplicationStatus.REJECTED, reviewed_at=timezone.now())
    placement.status = PlacementStatus.CANCELLED
    placement.cancelled_at = timezone.now()
    placement.cancellation_reason = reason[:300]
    placement.save(update_fields=["status", "cancelled_at", "cancellation_reason"])
    audit(actor, "placement_cancelled", "Placement", placement.pk, ip=ip, reason=reason[:300])
    return placement


# ── who sees what ────────────────────────────────────────────────────────────────

def visible_to_worker(worker):
    """Open placements of programmes whose list the worker is on, on the worker's side (test or real), no blocked
    host: worker_programme_filter and the eligible-worker rows, as the day opportunities use them."""
    qs = (Placement.objects.filter(status__in=OPEN_PLACEMENT_STATUSES, business__is_test=is_test_worker(worker))
          .filter(worker_programme_filter(worker)).exclude(programme__isnull=True))
    ids = blocked_user_ids(worker)
    if ids:
        qs = qs.exclude(business__user_id__in=ids)
    return qs.select_related("programme", "business", "speciality").distinct()


def for_host(business):
    return Placement.objects.filter(business=business).select_related("programme", "speciality")


def seats_open(placement):
    return placement.seats.filter(status__in=OPEN_SEAT_STATUSES).count()


def seats_held(placement):
    return placement.seats.filter(status__in=HELD_SEAT_STATUSES).count()


# ── one application, one offer, one acceptance ───────────────────────────────────

@transaction.atomic
def apply(placement, worker, cover_note="", ip=None):
    if not worker.is_verified:
        raise PlacementError("worker_not_verified")
    if not visible_to_worker(worker).filter(pk=placement.pk).exists():
        raise PlacementError("not_open")
    if placement.end_date < timezone.localdate():
        raise PlacementError("not_open")
    if PlacementApplication.objects.filter(placement=placement, worker=worker).exists():
        raise PlacementError("already_applied")
    application = PlacementApplication.objects.create(placement=placement, worker=worker, cover_note=cover_note[:2000])
    audit(worker, "placement_applied", "PlacementApplication", application.pk, ip=ip, placement_id=placement.pk)
    return application


@transaction.atomic
def withdraw(application, worker, ip=None):
    if application.status != PlacementApplicationStatus.PENDING:
        raise PlacementError("cannot_withdraw")
    application.status = PlacementApplicationStatus.WITHDRAWN
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reviewed_at"])
    audit(worker, "placement_application_withdrawn", "PlacementApplication", application.pk, ip=ip,
          placement_id=application.placement_id)
    return application


@transaction.atomic
def offer(application, actor, ip=None):
    """The host's one offer: a seat OFFERED to the worker, while a seat is free."""
    placement = Placement.objects.select_for_update().get(pk=application.placement_id)
    if application.status != PlacementApplicationStatus.PENDING:
        raise PlacementError("not_pending")
    if placement.status not in OPEN_PLACEMENT_STATUSES:
        raise PlacementError("not_open")
    if seats_open(placement) >= placement.seat_count:
        raise PlacementError("no_seats")
    application.status = PlacementApplicationStatus.OFFERED
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reviewed_at"])
    seat = PlacementSeat.objects.create(placement=placement, worker=application.worker, application=application)
    audit(actor, "placement_offer_made", "PlacementSeat", seat.pk, ip=ip, placement_id=placement.pk,
          worker_id=str(application.worker_id))
    _notify(application.worker, "JOB_OFFER", f"عُرض عليك مقعد في فرصة عمل ممتدة: {placement.title}",
            f"اختارتك {placement.business.legal_name} لفرصة العمل الممتدة «{placement.title}» من {placement.start_date} "
            f"إلى {placement.end_date}. راجع الشروط واقبل العرض من «طلباتي».", "PlacementSeat", str(seat.pk))
    return seat


def _drop_offer(seat, actor, action, ip=None):
    """An offer that ends before acceptance leaves no seat: nothing was frozen and no day exists."""
    pk, placement_id, worker_id = seat.pk, seat.placement_id, seat.worker_id
    seat.delete()
    audit(actor, action, "PlacementSeat", pk, ip=ip, placement_id=placement_id, worker_id=str(worker_id))


@transaction.atomic
def reject(application, actor, ip=None):
    if application.status not in (PlacementApplicationStatus.PENDING, PlacementApplicationStatus.OFFERED):
        raise PlacementError("not_pending")
    seat = PlacementSeat.objects.filter(application=application, status=SeatStatus.OFFERED).first()
    if seat is not None:
        _drop_offer(seat, actor, "placement_offer_withdrawn", ip)
    application.status = PlacementApplicationStatus.REJECTED
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reviewed_at"])
    audit(actor, "placement_application_rejected", "PlacementApplication", application.pk, ip=ip,
          placement_id=application.placement_id)
    _notify(application.worker, "APPLICATION_REJECTED", f"تم رفض طلبك: {application.placement.title}",
            f"تم رفض طلبك لفرصة العمل الممتدة «{application.placement.title}».", "Placement",
            str(application.placement_id))
    return application


def seat_terms(seat):
    """The terms frozen for the whole seat: the placement as posted and the programme's pay settings."""
    p = seat.placement
    programme = p.programme
    return {
        "placement_id": p.pk, "programme_id": programme.pk, "title": p.title, "description": p.description,
        "business_id": str(p.business_id), "business_name": p.business.legal_name, "category": p.category,
        "speciality": p.speciality.code if p.speciality else None, "location_address": p.location_address,
        "location_city": p.location_city, "start_date": str(p.start_date), "end_date": str(p.end_date),
        "working_weekdays": p.weekdays, "start_time": str(p.start_time), "end_time": str(p.end_time),
        "daily_wage": p.daily_wage, "wage_currency": "ILS", "pay_period": programme.pay_period,
        "pay_grace_days": programme.pay_grace_days, "frozen_at": timezone.now().isoformat(),
    }


@transaction.atomic
def accept(seat, worker, ip=None, now=None):
    """The worker's one acceptance: the terms and the wage wallet are frozen for the whole seat (the same current
    wallet rule the day acceptance uses, accounts.wage_wallet), one held seat per worker across programmes, a free
    seat under the placement's count. Today's day is generated at once on a working day."""
    now = now or timezone.now()
    seat = PlacementSeat.objects.select_for_update().select_related("placement__programme", "placement__business",
                                                                     "application").get(pk=seat.pk)
    placement = Placement.objects.select_for_update().get(pk=seat.placement_id)
    if seat.status != SeatStatus.OFFERED or seat.worker_id != worker.pk \
            or seat.application.status != PlacementApplicationStatus.OFFERED:
        raise PlacementError("not_offered")
    if placement.status not in OPEN_PLACEMENT_STATUSES or placement.end_date < timezone.localdate():
        raise PlacementError("not_open")
    if PlacementSeat.objects.filter(worker=worker, status__in=HELD_SEAT_STATUSES).exclude(pk=seat.pk).exists():
        raise PlacementError("already_seated")
    if seats_held(placement) >= placement.seat_count:
        raise PlacementError("no_seats")
    seat.terms_snapshot = seat_terms(seat)
    seat.payee_wallet, seat.payee_wallet_provider = wage_wallet.current(worker)
    seat.accepted_at = now
    from placements.days import gaza_date
    today = gaza_date(now)
    seat.status = SeatStatus.ACTIVE if placement.start_date <= today else SeatStatus.ACCEPTED
    seat.save(update_fields=["terms_snapshot", "payee_wallet", "payee_wallet_provider", "accepted_at", "status"])
    if placement.status == PlacementStatus.PUBLISHED and placement.start_date <= today:
        placement.status = PlacementStatus.RUNNING
        placement.save(update_fields=["status"])
        audit(None, "placement_started", "Placement", placement.pk)
    audit(worker, "seat_accepted", "PlacementSeat", seat.pk, ip=ip, placement_id=placement.pk, status=seat.status)
    if seat.status == SeatStatus.ACTIVE:
        from placements import days
        seat.placement = placement
        days.generate_on_accept(seat, now)
    _notify(placement.business.user, "APPLICATION_ACCEPTED", f"قبل العامل مقعده: {placement.title}",
            "قبل العامل مقعده في فرصة العمل الممتدة. تظهر أيام عمله يومًا بيوم في «المهام».", "PlacementSeat",
            str(seat.pk))
    return seat


@transaction.atomic
def decline(seat, worker, ip=None):
    seat = PlacementSeat.objects.select_for_update().select_related("application").get(pk=seat.pk)
    if seat.status != SeatStatus.OFFERED or seat.worker_id != worker.pk:
        raise PlacementError("not_offered")
    application = seat.application
    application.status = PlacementApplicationStatus.WITHDRAWN
    application.reviewed_at = timezone.now()
    application.save(update_fields=["status", "reviewed_at"])
    _drop_offer(seat, worker, "placement_offer_declined", ip)
    return application


def _notify(recipient, kind, title, body, related_model, related_id):
    from assignments.views import _notify as notify
    notify(recipient, kind, title, body, related_model, related_id)


# ── JSON ─────────────────────────────────────────────────────────────────────────

def monthly_estimate_display(agorot):
    """«١٬٧٣٣ ₪»: a whole number of shekels (the nearest), grouped by thousands, for a line that is only an estimate."""
    from yawmiyati.money import SHEKEL_SIGN, format_amount
    whole = (int(agorot) + 50) // 100 * 100
    return format_amount(whole, SHEKEL_SIGN, grouping=True, arabic=True)


def placement_json(p, viewer=None):
    from placements.days import gaza_iso
    from yawmiyati.money import format_money
    data = {
        "id": p.pk, "programme_id": p.programme_id, "programme_name": p.programme.name, "business_id": p.business_id,
        "business_name": p.business.legal_name, "title": p.title, "description": p.description,
        "speciality": p.speciality.code if p.speciality else None,
        "speciality_display": p.speciality.name_ar if p.speciality else "", "category": p.category,
        "location_address": p.location_address, "location_city": p.location_city,
        "start_date": p.start_date.isoformat(), "end_date": p.end_date.isoformat(), "working_weekdays": p.weekdays,
        "start_time": p.start_time.isoformat(timespec="minutes"), "end_time": p.end_time.isoformat(timespec="minutes"),
        "daily_hours": str(p.daily_hours()) if p.daily_hours() is not None else None,
        "daily_wage": p.daily_wage, "daily_wage_display": format_money(p.daily_wage),
        "monthly_estimate": {"amount": p.monthly_estimate(), "display": monthly_estimate_display(p.monthly_estimate()),
                             "label": "تقدير شهري للاطلاع"},
        "seat_count": p.seat_count, "seats_held": seats_held(p), "status": p.status, "status_display": p.get_status_display(),
        "published_at": gaza_iso(p.published_at),
        "pay_period": p.programme.pay_period, "pay_grace_days": p.programme.pay_grace_days,
        "kind_display": "فرصة عمل ممتدة",
    }
    if viewer is not None and viewer.role == "WORKER":
        app = PlacementApplication.objects.filter(placement=p, worker=viewer).first()
        data["my_application"] = application_json(app) if app else None
        seat = PlacementSeat.objects.filter(placement=p, worker=viewer).first()
        data["my_seat"] = seat_json(seat) if seat else None
    return data


def application_json(a):
    from placements.days import gaza_iso
    profile = getattr(a.worker, "worker_profile", None)
    return {"id": a.pk, "placement_id": a.placement_id, "worker_id": str(a.worker_id),
            "worker_name": profile.full_name if profile else "", "status": a.status, "status_display": a.get_status_display(),
            "cover_note": a.cover_note, "applied_at": gaza_iso(a.applied_at),
            "reviewed_at": gaza_iso(a.reviewed_at),
            "seat_id": getattr(getattr(a, "seat", None), "pk", None) if hasattr(a, "seat") else None}


def seat_json(s, with_days=False):
    from placements import days
    from placements.days import gaza_iso
    profile = getattr(s.worker, "worker_profile", None)
    data = {"id": s.pk, "placement_id": s.placement_id, "placement_title": s.placement.title, "worker_id": str(s.worker_id),
            "worker_name": profile.full_name if profile else "", "status": s.status, "status_display": s.get_status_display(),
            "offered_at": gaza_iso(s.offered_at), "accepted_at": gaza_iso(s.accepted_at),
            "ended_at": gaza_iso(s.ended_at), "terms_snapshot": s.terms_snapshot,
            "payee_wallet_last4": (s.payee_wallet or "")[-4:], "payee_wallet_provider": s.payee_wallet_provider,
            "days_generated": s.day_listings.count(), "end_reason": s.end_reason,
            "days_absent": s.absences.count(), "days_excused": s.absences.exclude(excuse_kind="").count()}
    if with_days:
        data["days"] = days.seat_days(s)
    return data
