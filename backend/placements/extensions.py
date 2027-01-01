"""Placements, phase 5 (docs/PLACEMENTS.md, section 11): extensions of a period pay's due date.

- Only the host of the seat asks, only before the effective due date, once per period pay, for a date after the
  current due date and at most MAX_EXTENSION_DAYS later.
- A technical reason (TECHNICAL_REASONS) is decided by the Wathb admin: approve, or reroute to the institution when
  it is not technical after all; the admin has no refuse. Every other reason, and a rerouted one, is decided by a
  MANAGER of the institution that owns the programme. ME and FINANCE read and never decide.
- Approval calls periods.extend_due_date and nothing else moves the date. A refused or unanswered request leaves it;
  a request still pending at the due date does not stop the pay from becoming LATE (periods._mark_late never looks
  here).
- The worker is told of every request and every decision with the new date; the worker's report of a short or
  missing payment is untouched. The institution's members see every request and decision, Wathb's included.
- Every request and decision is audited; stats() gives the donor-report counts (how many, which host, how many
  days) as data for phase 6.
"""
import datetime

from django.db import IntegrityError, transaction
from django.utils import timezone

from placements.models import (
    UNPAID_PERIOD_STATUSES, DecidedAs, ExtensionReason, ExtensionStatus, PayExtensionRequest, PeriodPay, PeriodPayStatus,
    TECHNICAL_REASONS,
)
from programmes.models import MemberRole
from programmes.services import audit
from yawmiyati.money import ar_date, format_money

MAX_EXTENSION_DAYS = 14  # one extension moves the due date at most two weeks past the current one

MESSAGES = {
    "not_host": "تطلب التمديد الجهة المستضيفة لهذا المقعد فقط.",
    "not_unpaid": "لا يُطلب تمديد لفترة حالتها «{status}».",
    "not_closed": "لا يُطلب التمديد قبل إغلاق الفترة: تُغلق بعد نهايتها، ثم يُطلب قبل موعد دفعها.",
    "after_due": "انقضى موعد الدفع ({due})؛ لا يُطلب التمديد بعده. يتبع الأجر المتأخر قواعده.",
    "already_requested": "طُلب تمديد لهذه الفترة مسبقًا (مرة واحدة لكل فترة).",
    "reason": "اختر سبب التمديد من القائمة.",
    "until_required": "حدّد التاريخ المطلوب للدفع.",
    "until_not_after": "التاريخ المطلوب يجب أن يكون بعد موعد الدفع الحالي ({due}).",
    "too_long": "أقصى تمديد في الطلب الواحد {n} يومًا بعد موعد الدفع الحالي ({max}).",
    "note_long": "الملاحظة حتى ٥٠٠ حرف.",
    "not_pending": "هذا الطلب ليس قيد النظر.",
    "not_admin_turn": "يقرر في هذا الطلب مدير البرنامج في المؤسسة، لا مشرف وَثْب.",
    "not_institution_turn": "يقرر في هذا الطلب مشرف وَثْب (سبب تقني)، ما لم يحوّله إلى المؤسسة.",
    "not_manager": "يقرر في طلبات التمديد مدير البرنامج في المؤسسة فقط.",
    "not_technical": "يُحوَّل إلى المؤسسة طلب بسبب تقني فقط.",
}

N = {
    "worker_requested": ("طلبت الجهة المستضيفة تمديد موعد أجر فترة {period}",
                         "طلبت {host} تأجيل دفع {amount} عن فترة {period} في «{title}» من {due} إلى {until}. السبب: {reason}. "
                         "يقرر فيه {decider}، ونخبرك بالنتيجة. حقك في الإبلاغ عن أجر ناقص أو لم يصل لا يتغير."),
    "worker_approved": ("قُبل تمديد موعد أجر فترة {period}",
                        "وافق {decided_as} على طلب {host}: يُدفع أجر فترة {period} ({amount}) في موعد أقصاه {until}. {note}"),
    "worker_refused": ("رُفض تمديد موعد أجر فترة {period}",
                       "رفضت المؤسسة طلب {host} تأجيل أجر فترة {period}. يبقى موعد الدفع {due}. {note}"),
    "worker_rerouted": ("حُوِّل طلب تمديد أجر فترة {period} إلى المؤسسة",
                        "رأى مشرف وَثْب أن سبب طلب {host} ليس تقنيًا، فحوّل الطلب إلى المؤسسة لتقرر فيه. موعد الدفع الحالي {due}."),
    "host_requested": ("أُرسل طلب التمديد",
                       "أُرسل طلبك تأجيل أجر فترة {period} في «{title}» إلى {until} إلى {decider}. حتى القرار يبقى موعد الدفع {due}، "
                       "وإن مرّ دون دفع يتوقف المقعد."),
    "host_approved": ("قُبل طلب التمديد", "وافق {decided_as} على تأجيل أجر فترة {period} في «{title}» إلى {until}. {note}"),
    "host_refused": ("رُفض طلب التمديد", "رفضت المؤسسة تأجيل أجر فترة {period} في «{title}». يبقى موعد الدفع {due}. {note}"),
    "host_rerouted": ("حُوِّل طلب التمديد إلى المؤسسة",
                      "رأى مشرف وَثْب أن سبب طلبك عن فترة {period} ليس تقنيًا، فحوّله إلى المؤسسة ليقرر فيه مدير البرنامج. "
                      "موعد الدفع الحالي {due}."),
    "admin_requested": ("طلب تمديد بسبب تقني: {host}",
                        "طلبت {host} تأجيل أجر فترة {period} للعامل في «{title}» (برنامج {programme}) إلى {until}. السبب: {reason}. "
                        "{note_line}وافق أو حوّله إلى المؤسسة إن لم يكن السبب تقنيًا."),
}
EMAILS = {
    "requested": {"ar": ("طلب تمديد موعد دفع في «{programme}»",
                         "طلبت الجهة المستضيفة {host} تأجيل أجر فترة {period} ({amount}) للعامل {worker} في فرصة العمل الممتدة "
                         "«{title}» من {due} إلى {until}. السبب: {reason}. {note_line}يقرر فيه مدير البرنامج من صفحة «طلبات التمديد» في حساب المؤسسة."),
                  "en": ("Request to extend a pay due date in «{programme}»",
                         "The host {host} asked to pay the period {period} ({amount}) of worker {worker} in the placement «{title}» "
                         "by {until} instead of {due}. Reason: {reason}. {note_line}The programme manager decides on the "
                         "«Extension requests» page of the institution account.")},
    "rerouted": {"ar": ("طلب تمديد حوّله مشرف وَثْب إلى مؤسستكم في «{programme}»",
                        "رأى مشرف وَثْب أن طلب {host} تأجيل أجر فترة {period} للعامل {worker} في «{title}» إلى {until} ليس بسبب تقني، "
                        "فحوّله إليكم. السبب المذكور: {reason}. يقرر فيه مدير البرنامج من صفحة «طلبات التمديد»."),
                 "en": ("An extension request rerouted to your institution in «{programme}»",
                        "The Wathb admin found that the host {host}'s request to pay the period {period} of worker {worker} in "
                        "«{title}» by {until} is not technical and rerouted it to you. Stated reason: {reason}. The programme "
                        "manager decides on the «Extension requests» page.")},
}


class ExtensionError(Exception):
    def __init__(self, code, field=None, **fmt):
        self.code, self.field = code, field
        self.detail = MESSAGES[code].format(**fmt)
        super().__init__(self.detail)


def decider_label(req):
    return "مشرف وَثْب" if req.decider == DecidedAs.WATHB else "مدير البرنامج في المؤسسة"


# ── the host asks ────────────────────────────────────────────────────────────────

@transaction.atomic
def request_extension(pp, host_user, reason_kind, requested_until, note="", ip=None, now=None):
    from placements.days import GAZA
    now = now or timezone.now()
    today = timezone.localtime(now, GAZA).date()
    pp = PeriodPay.objects.select_for_update(of=("self",)).select_related("seat__placement__programme__institution",
                                                                           "seat__placement__business__user", "seat__worker").get(pk=pp.pk)
    if pp.seat.placement.business.user_id != host_user.pk:
        raise ExtensionError("not_host")
    if pp.status == PeriodPayStatus.OPEN:
        raise ExtensionError("not_closed")
    if pp.status != PeriodPayStatus.DUE:
        raise ExtensionError("not_unpaid", status=pp.get_status_display())
    due = pp.effective_due_date
    if today > due:
        raise ExtensionError("after_due", due=ar_date(due))
    if PayExtensionRequest.objects.filter(period_pay=pp).exists():
        raise ExtensionError("already_requested")
    if reason_kind not in ExtensionReason.values:
        raise ExtensionError("reason", "reason_kind")
    if requested_until is None:
        raise ExtensionError("until_required", "requested_until")
    if requested_until <= due:
        raise ExtensionError("until_not_after", "requested_until", due=ar_date(due))
    limit = due + datetime.timedelta(days=MAX_EXTENSION_DAYS)
    if requested_until > limit:
        raise ExtensionError("too_long", "requested_until", n=MAX_EXTENSION_DAYS, max=ar_date(limit))
    note = (note or "").strip()
    if len(note) > 500:
        raise ExtensionError("note_long", "note")
    try:
        req = PayExtensionRequest.objects.create(period_pay=pp, requested_by=host_user, reason_kind=reason_kind, note=note,
                                                 from_due_date=due, requested_until=requested_until,
                                                 days_requested=(requested_until - due).days)
    except IntegrityError:
        raise ExtensionError("already_requested")
    audit(host_user, "extension_requested", "PayExtensionRequest", req.pk, ip=ip, period_pay_id=pp.pk, seat_id=pp.seat_id,
          reason_kind=reason_kind, technical=req.technical, from_due_date=str(due), requested_until=str(requested_until),
          days_requested=req.days_requested, decider=req.decider)
    _notify(pp.seat.worker, "WAGE_DUE", "worker_requested", req)
    _notify(host_user, "ADMIN_ANNOUNCEMENT", "host_requested", req)
    if req.decider == DecidedAs.WATHB:
        _notify_admins("admin_requested", req)
    else:
        _email_members(req, "requested")
    return req


# ── decisions ────────────────────────────────────────────────────────────────────

def _locked(req):
    return (PayExtensionRequest.objects.select_for_update(of=("self",))
            .select_related("period_pay__seat__placement__programme__institution", "period_pay__seat__placement__business__user",
                            "period_pay__seat__worker").get(pk=req.pk))


def _finish(req, actor, decided_as, approved, note, ip, now):
    from placements import periods
    note = (note or "").strip()[:300]
    req.status = ExtensionStatus.APPROVED if approved else ExtensionStatus.REFUSED
    req.decided_by = actor
    req.decided_as = decided_as
    req.decided_at = now
    req.decision_note = note
    req.save(update_fields=["status", "decided_by", "decided_as", "decided_at", "decision_note"])
    audit(actor, "extension_approved" if approved else "extension_refused", "PayExtensionRequest", req.pk, ip=ip,
          period_pay_id=req.period_pay_id, decided_as=decided_as, requested_until=str(req.requested_until),
          days_requested=req.days_requested, note=note)
    if approved:
        periods.extend_due_date(req.period_pay, req.requested_until, actor, ip=ip, now=now)
    key = "approved" if approved else "refused"
    extra = {"note": f"ملاحظة: {note}" if note else ""}
    _notify(req.period_pay.seat.worker, "WAGE_DUE", f"worker_{key}", req, **extra)
    _notify(req.period_pay.seat.placement.business.user, "ADMIN_ANNOUNCEMENT", f"host_{key}", req, **extra)
    return req


@transaction.atomic
def admin_decide(req, admin, approve, note="", ip=None, now=None):
    """The Wathb admin on a technical request: approve, or reroute to the institution. No refuse."""
    now = now or timezone.now()
    req = _locked(req)
    if req.status != ExtensionStatus.PENDING:
        raise ExtensionError("not_pending")
    if req.decider != DecidedAs.WATHB:
        raise ExtensionError("not_admin_turn")
    if approve:
        return _finish(req, admin, DecidedAs.WATHB, True, note, ip, now)
    if not req.technical:
        raise ExtensionError("not_technical")
    req.status = ExtensionStatus.REROUTED
    req.rerouted_by = admin
    req.rerouted_at = now
    req.decision_note = (note or "").strip()[:300]
    req.save(update_fields=["status", "rerouted_by", "rerouted_at", "decision_note"])
    audit(admin, "extension_rerouted", "PayExtensionRequest", req.pk, ip=ip, period_pay_id=req.period_pay_id,
          note=req.decision_note)
    _notify(req.period_pay.seat.worker, "WAGE_DUE", "worker_rerouted", req)
    _notify(req.period_pay.seat.placement.business.user, "ADMIN_ANNOUNCEMENT", "host_rerouted", req)
    _email_members(req, "rerouted")
    return req


def may_decide(member, req):
    return (member is not None and member.role == MemberRole.MANAGER
            and member.institution_id == req.period_pay.seat.placement.programme.institution_id)


@transaction.atomic
def institution_decide(req, member, approve, note="", ip=None, now=None):
    """A MANAGER of the institution on a non-technical or rerouted request: approve or refuse."""
    now = now or timezone.now()
    req = _locked(req)
    if not may_decide(member, req):
        raise ExtensionError("not_manager")
    if req.status not in (ExtensionStatus.PENDING, ExtensionStatus.REROUTED):
        raise ExtensionError("not_pending")
    if req.decider != DecidedAs.INSTITUTION:
        raise ExtensionError("not_institution_turn")
    return _finish(req, member.user, DecidedAs.INSTITUTION, approve, note, ip, now)


# ── the donor-report counts (data only; the pages are phase 6) ───────────────────

def stats(programme):
    from collections import defaultdict
    rows = PayExtensionRequest.objects.filter(period_pay__seat__placement__programme=programme).select_related(
        "period_pay__seat__placement__business")
    total = {"requests": 0, "pending": 0, "approved": 0, "refused": 0, "rerouted": 0, "technical": 0,
             "decided_by_wathb": 0, "decided_by_institution": 0, "days_requested": 0, "days_granted": 0}
    by_host = defaultdict(lambda: {"business_id": None, "host": "", "requests": 0, "approved": 0, "refused": 0,
                                   "pending": 0, "days_requested": 0, "days_granted": 0})
    for r in rows:
        business = r.period_pay.seat.placement.business
        h = by_host[business.pk]
        h["business_id"], h["host"] = business.pk, business.legal_name
        total["requests"] += 1
        h["requests"] += 1
        total["days_requested"] += r.days_requested
        h["days_requested"] += r.days_requested
        total["technical"] += int(r.technical)
        if r.rerouted_at is not None:
            total["rerouted"] += 1
        if r.status == ExtensionStatus.APPROVED:
            total["approved"] += 1
            h["approved"] += 1
            total["days_granted"] += r.days_requested
            h["days_granted"] += r.days_requested
        elif r.status == ExtensionStatus.REFUSED:
            total["refused"] += 1
            h["refused"] += 1
        else:
            total["pending"] += 1
            h["pending"] += 1
        if r.decided_as == DecidedAs.WATHB:
            total["decided_by_wathb"] += 1
        elif r.decided_as == DecidedAs.INSTITUTION:
            total["decided_by_institution"] += 1
    return {"totals": total, "by_host": sorted(by_host.values(), key=lambda h: h["host"])}


# ── telling people ───────────────────────────────────────────────────────────────

def _values(req, **extra):
    pp = req.period_pay
    seat = pp.seat
    placement = seat.placement
    from placements.periods import period_label
    v = {"period": period_label(pp), "title": placement.title, "amount": format_money(pp.total_amount),
         "due": ar_date(req.from_due_date), "until": ar_date(req.requested_until), "host": placement.business.legal_name,
         "programme": placement.programme.name, "reason": req.get_reason_kind_display(), "decider": decider_label(req),
         "decided_as": "مشرف وَثْب" if req.decided_as == DecidedAs.WATHB else "المؤسسة",
         "note_line": f"ملاحظة الجهة المستضيفة: {req.note}. " if req.note else "", "note": ""}
    v.update(extra)
    return v


def _notify(recipient, kind, key, req, **extra):
    from assignments.views import _notify as notify
    title, body = N[key]
    values = _values(req, **extra)
    notify(recipient, kind, title.format(**values)[:200], body.format(**values).strip(), "PayExtensionRequest", str(req.pk))


def _notify_admins(key, req):
    from accounts.models import Role, User
    for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
        _notify(admin, "ADMIN_ANNOUNCEMENT", key, req)


def _email_members(req, key):
    from fund import mailer
    from fund.models import OutboxEmail
    from placements.ending import _worker_label
    from programmes.views import Fmt
    from programmes.wathb import SENDER
    pp = req.period_pay
    programme = pp.seat.placement.programme
    members = programme.institution.members.filter(role__in=(MemberRole.MANAGER, MemberRole.ME), user__is_active=True).select_related("user")
    for member in members:
        if not member.user.email:
            continue
        lang = "en" if member.language == "en" else "ar"
        fmt = Fmt(lang)
        values = {"programme": programme.name, "host": pp.seat.placement.business.legal_name, "title": pp.seat.placement.title,
                  "amount": fmt.money(pp.total_amount), "period": fmt.period(pp.period_start, pp.period_end),
                  "due": fmt.date(req.from_due_date), "until": fmt.date(req.requested_until), "worker": _worker_label(pp.seat, lang),
                  "reason": req.get_reason_kind_display(),
                  "note_line": (f"ملاحظة الجهة المستضيفة: {req.note}. " if lang == "ar" else f"Host's note: {req.note}. ") if req.note else ""}
        subject, body = EMAILS[key][lang]
        email = OutboxEmail.objects.create(to_email=member.user.email, subject=subject.format(**values)[:200],
                                           body=body.format(**values), kind="placements", from_name=SENDER[lang], language=lang)
        mailer.queue(email)


# ── JSON ─────────────────────────────────────────────────────────────────────────

def request_json(req):
    from placements.days import gaza_iso
    pp = req.period_pay
    return {"id": req.pk, "period_pay_id": pp.pk, "seat_id": pp.seat_id, "placement_id": pp.seat.placement_id,
            "placement_title": pp.seat.placement.title, "business_name": pp.seat.placement.business.legal_name,
            "reason_kind": req.reason_kind, "reason_display": req.get_reason_kind_display(), "technical": req.technical,
            "note": req.note, "from_due_date": req.from_due_date.isoformat(), "requested_until": req.requested_until.isoformat(),
            "days_requested": req.days_requested, "status": req.status, "status_display": req.get_status_display(),
            "decider": req.decider if req.status in (ExtensionStatus.PENDING, ExtensionStatus.REROUTED) else "",
            "decider_display": decider_label(req) if req.status in (ExtensionStatus.PENDING, ExtensionStatus.REROUTED) else "",
            "rerouted_at": gaza_iso(req.rerouted_at),
            "decided_as": req.decided_as, "decided_as_display": req.get_decided_as_display() if req.decided_as else "",
            "decided_at": gaza_iso(req.decided_at), "decision_note": req.decision_note,
            "created_at": gaza_iso(req.created_at), "effective_due_date": pp.effective_due_date.isoformat(),
            "max_extension_days": MAX_EXTENSION_DAYS}
