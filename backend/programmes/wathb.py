"""«وَثْب يدفع عنكم»: the money of a programme Wathb pays for the institution (programmes.payout.wathb_pays).

- The institution transfers the support budget to Wathb (ProgrammeMoney INCOMING; a carry from its previous programme,
  CARRY_IN, counts too). The programme runs only once the money received covers the budget (wathb_funded_on): no
  supported opportunity, no supported day before that day, and the end date stays as it is.
- Wathb pays each business-day from the programme's own balance (fund.daily): never above the budget, never above the
  money received less what went back. The balance never mixes with the fund or with another programme.
- Commitments: an opportunity is linked (supported) only if the money still covers it: paid + what the open
  business-days may still cost + this one ≤ the spend cap. Once the money is committed, supported opportunities
  pause until more arrives (a raised budget runs on the money received only).
- After the end (or a cancellation before the start): unconfirmed days without a dispute stay payable for 7 days (the
  admin can still confirm by phone), then close without support; days held by a dispute stay held until it is
  resolved. What is left goes back within 14 days, unless the institution asked in writing to keep it for its next
  programme (then it moves there with CARRY_OUT and CARRY_IN, or goes back later). Nothing ever moves to the fund.
"""
import datetime
from collections import defaultdict

from django.db.models import Sum
from django.utils import timezone

CLOSE_AFTER = datetime.timedelta(days=7)
RETURN_WITHIN = datetime.timedelta(days=14)
KEEP_REMINDER_AFTER = datetime.timedelta(days=60)


def last_day(programme):
    """The end date, or the cancellation day for a programme cancelled before its start."""
    return programme.cancelled_on or programme.end_date


def closes_on(programme):
    """After this day unconfirmed days without a dispute close without support."""
    return last_day(programme) + CLOSE_AFTER


def return_deadline(programme):
    return last_day(programme) + RETURN_WITHIN


def _sum(rows):
    return rows.aggregate(s=Sum("amount"))["s"] or 0


def money(programme):
    """{incoming, returned, carried_out, paid} in agorot: voided entries do not count. paid includes the support
    share of the wages Wathb sent from the reserved balance (reserve.payouts)."""
    from fund.models import DailyPayment
    from programmes.models import MoneyKind, ProgrammeMoney
    from reserve import support
    rows = ProgrammeMoney.objects.filter(programme=programme, voided_at__isnull=True)
    return {"incoming": _sum(rows.filter(kind__in=(MoneyKind.INCOMING, MoneyKind.CARRY_IN))),
            "returned": _sum(rows.filter(kind=MoneyKind.RETURN)),
            "carried_out": _sum(rows.filter(kind=MoneyKind.CARRY_OUT)),
            "paid": _sum(DailyPayment.objects.filter(programme=programme)) + support.sent_between(programme)}


def held_money(totals):
    """What Wathb holds for the programme now: received less what went back and what was paid."""
    return totals["incoming"] - totals["returned"] - totals["carried_out"] - totals["paid"]


def spend_cap(programme, totals=None):
    """The most the programme's payments may add up to: the budget, and the money received less what went back."""
    totals = totals or money(programme)
    return min(programme.support_budget, totals["incoming"] - totals["returned"] - totals["carried_out"])


def _expected(programme, today, extra_job=None):
    """{(business id, date): estimated amount} of the business-days not paid and not closed. Past days come from
    fund.daily (READY: its amount; HELD or WAITING: the workers who came, absent ones excluded; CLOSED: nothing);
    today's and later ones from the opportunities (the workers they ask for, or more if more took them). At most the
    business's daily capacity × the programme's rate."""
    from assignments.models import Assignment, AssignmentStatus
    from fund import daily
    from fund.models import DailyPayment, WorkerAbsence
    from jobs.models import JobListing, JobListingStatus
    out = {}
    for d in daily.business_days([programme], date_to=today - datetime.timedelta(days=1)):
        if d.state == daily.READY:
            out[(d.business.pk, d.date)] = d.amount
        elif d.state in (daily.HELD, daily.WAITING):
            came = sum(1 for w in d.workers if w.status != daily.ABSENT)
            capacity = d.business.capacity
            out[(d.business.pk, d.date)] = (min(came, capacity) if capacity else came) * programme.support_rate
    from reserve.linking import reserved_days
    reserved = reserved_days([programme])  # their support is counted by reserve.support.wathb_committed
    jobs = [j for j in JobListing.objects.filter(programme=programme, work_date__gte=today).exclude(
        status__in=[JobListingStatus.CANCELLED, JobListingStatus.DRAFT]).select_related("business")
        if (programme.pk, j.work_date) not in reserved]
    if extra_job is not None and extra_job.work_date >= today and all(j.pk != extra_job.pk for j in jobs):
        jobs.append(extra_job)
    taken = defaultdict(int)
    for job_id in (Assignment.objects.filter(job__in=[j for j in jobs if j.pk], status__in=[
            AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED])
            .exclude(pk__in=WorkerAbsence.objects.values("assignment_id")).values_list("job_id", flat=True)):
        taken[job_id] += 1
    workers, businesses = defaultdict(int), {}
    for job in jobs:
        key = (job.business_id, job.work_date)
        businesses[key] = job.business
        workers[key] += max(job.num_workers_needed, taken[job.pk])
    paid = set(DailyPayment.objects.filter(programme=programme, work_date__gte=today)
               .values_list("business_id", "work_date"))
    for key, n in workers.items():
        if key in paid:
            continue
        capacity = businesses[key].capacity
        out[key] = (min(n, capacity) if capacity else n) * programme.support_rate
    return out


def committed(programme, today=None, extra_job=None, totals=None, exclude_week=None):
    """Paid + what the open business-days may still cost (with extra_job as if linked) + what reserved weeks still
    need (their unused support, and the support of payouts not yet sent)."""
    from reserve import support
    today = today or timezone.localdate()
    totals = totals or money(programme)
    return totals["paid"] + sum(_expected(programme, today, extra_job).values()) + \
        support.wathb_committed(programme, exclude=exclude_week)


def can_link(programme, job, today=None):
    """A supported opportunity only if the programme is funded from on or before its day, and the money not yet
    committed covers it (fund.daily never pays above spend_cap)."""
    if programme.cancelled_on or programme.wathb_funded_on is None or job.work_date < programme.wathb_funded_on:
        return False
    totals = money(programme)
    return committed(programme, today, extra_job=job, totals=totals) <= spend_cap(programme, totals)


def returnable(programme, today=None):
    """What can go back now: the money held less what the open business-days may still cost."""
    from reserve import support
    today = today or timezone.localdate()
    totals = money(programme)
    return max(0, held_money(totals) - sum(_expected(programme, today).values()) - support.wathb_committed(programme))


def balance(programme, today=None):
    """Everything «رصيد البرنامج» shows, in agorot: the money in and out, what the open days may still cost (and of
    that, what disputes hold), what can go back now, and the deadlines."""
    from fund import daily
    from reserve import support
    today = today or timezone.localdate()
    totals = money(programme)
    expected = _expected(programme, today)
    reserved = support.wathb_committed(programme)  # reserved weeks: unused support and payouts not yet sent
    held_days = {(d.business.pk, d.date) for d in daily.business_days([programme], date_to=today) if d.state == daily.HELD}
    left = held_money(totals)
    can_return = max(0, left - sum(expected.values()) - reserved)
    kept = programme.keep_for_next_at is not None
    finished = programme.cancelled_on is not None or today > last_day(programme)
    return {**totals, "budget": programme.support_budget, "held": left,
            "open_days": sum(expected.values()) + reserved, "reserved_weeks": reserved,
            "held_for_disputes": sum(v for k, v in expected.items() if k in held_days)
            + support.held_for_disputes(programme),
            "returnable": can_return, "spend_cap": spend_cap(programme, totals),
            "funded_on": programme.wathb_funded_on, "cancelled_on": programme.cancelled_on,
            "last_day": last_day(programme), "closes_on": closes_on(programme),
            "return_deadline": return_deadline(programme),
            "kept_for_next": can_return if kept else 0,
            "return_due": finished and not kept and can_return > 0,
            "overdue": finished and not kept and can_return > 0 and today > return_deadline(programme)}


def refresh_funding(programme, actor=None, after_void=False):
    """After money in or a void: the programme is funded from the day the money received first covers the budget
    (businesses are told and their open opportunities relinked); new money after a pause relinks them too. Only a
    void (after_void) can unfund it, and only while nothing was paid: a budget raised later never unfunds it, the
    programme runs on the money received."""
    from fund.models import DailyPayment
    from programmes import services
    totals = money(programme)
    changed = False
    if programme.wathb_funded_on is None and totals["incoming"] >= programme.support_budget \
            and not programme.cancelled_on:
        programme.wathb_funded_on = timezone.localdate()
        programme.save(update_fields=["wathb_funded_on"])
        services.audit(actor, "wathb_programme_funded", "Programme", programme.pk, incoming=totals["incoming"],
                       budget=programme.support_budget)
        _tell_businesses(programme)
        changed = True
    elif after_void and programme.wathb_funded_on is not None and totals["incoming"] < programme.support_budget \
            and not DailyPayment.objects.filter(programme=programme).exists():
        programme.wathb_funded_on = None
        programme.save(update_fields=["wathb_funded_on"])
        services.audit(actor, "wathb_programme_unfunded", "Programme", programme.pk, incoming=totals["incoming"])
        changed = True
    for m in programme.memberships.select_related("business"):
        services.relink_open_jobs(m.business, actor, reason="wathb_money")
    return changed


def _tell_businesses(programme):
    from notifications.models import Notification, NotificationType
    for m in programme.memberships.select_related("business__user").filter(left_on__isnull=True):
        Notification.objects.create(
            recipient=m.business.user, notification_type=NotificationType.FUND_WEEK_ACTIVATED,
            title="برنامج مدعوم جاهز",
            body=(f"وصل تمويل «{programme.name}» من {programme.institution.name}. فرص العمل التي تنشرها في أيام "
                  "البرنامج صارت مدعومة، ويدفع وَثْب حصة المؤسسة يوميًا بعد أن يؤكد العمال استلام أجورهم."),
            related_model="Programme", related_id=str(programme.pk))


# ── money actions (admin): every one locks the programme row, is audited and tells the institution ─────────────

class MoneyError(Exception):
    pass


ERRORS = {
    "not_wathb": "هذا البرنامج لا يدفعه وَثْب.",
    "amount": "اكتب المبلغ بالأغورة، أكبر من صفر.",
    "reference": "اكتب رقم التحويل.",
    "duplicate_reference": "رقم التحويل هذا مسجّل لهذا البرنامج من قبل.",
    "future_date": "التاريخ لا يكون في المستقبل.",
    "over_returnable": "المبلغ أكبر مما يمكن إعادته الآن (بعد ما قد تكلّفه الأيام المفتوحة).",
    "note": "اكتب الملاحظة.",
    "same_institution": "البرنامج القادم يجب أن يكون للمؤسسة نفسها، ويدفعه وَثْب، ولم ينتهِ.",
    "already_voided": "أُلغي هذا القيد من قبل.",
    "void_spent": "لا يُلغى هذا القيد: صُرف من ماله أو أُعيد.",
    "started": "بدأ البرنامج، فلا يُلغى. يمكن إنهاؤه بتقديم تاريخ النهاية.",
    "already_cancelled": "أُلغي البرنامج من قبل.",
}


def _lock(*programmes):
    """Lock the rows in id order (no deadlock between two moves)."""
    from programmes.models import Programme
    ids = sorted({p.pk for p in programmes})
    rows = {p.pk: p for p in Programme.objects.select_for_update().filter(pk__in=ids).select_related("institution")}
    return [rows[p.pk] for p in programmes]


def _check(programme):
    from programmes import payout
    if not payout.wathb_pays(programme):
        raise MoneyError("not_wathb")


def _amount(amount):
    if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
        raise MoneyError("amount")
    return amount


def _date(on_date):
    if on_date > timezone.localdate():
        raise MoneyError("future_date")
    return on_date


def _reference(programme, reference):
    from programmes.models import ProgrammeMoney
    reference = (reference or "").strip()[:100]
    if not reference:
        raise MoneyError("reference")
    if ProgrammeMoney.objects.filter(programme=programme, reference__iexact=reference, voided_at__isnull=True).exists():
        raise MoneyError("duplicate_reference")
    return reference


def _audit(actor, action, entry, **details):
    from programmes import services
    services.audit(actor, action, "ProgrammeMoney", entry.pk, programme_id=entry.programme_id, kind=entry.kind,
                   amount=entry.amount, on_date=str(entry.on_date), reference=entry.reference, **details)


def record_incoming(programme, amount, on_date, reference, actor, note=""):
    from django.db import transaction
    from programmes.models import MoneyKind, ProgrammeMoney
    with transaction.atomic():
        (programme,) = _lock(programme)
        _check(programme)
        entry = ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.INCOMING, amount=_amount(amount),
                                              on_date=_date(on_date), reference=_reference(programme, reference),
                                              note=(note or "")[:300], recorded_by=actor)
        _audit(actor, "wathb_money_recorded", entry)
        tell_institution(entry)
        refresh_funding(programme, actor)
    return entry


def record_return(programme, amount, on_date, reference, actor, note=""):
    from django.db import transaction
    from programmes.models import MoneyKind, ProgrammeMoney
    with transaction.atomic():
        (programme,) = _lock(programme)
        _check(programme)
        amount = _amount(amount)
        if amount > returnable(programme):
            raise MoneyError("over_returnable")
        entry = ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.RETURN, amount=amount,
                                              on_date=_date(on_date), reference=_reference(programme, reference),
                                              note=(note or "")[:300], recorded_by=actor)
        _audit(actor, "wathb_money_returned", entry)
        tell_institution(entry)
    return entry


def keep_for_next(programme, note, actor):
    """The institution asked in writing to keep what is left for its next programme: it stays held (no return
    deadline) until the admin moves it (carry) or returns it."""
    from django.db import transaction
    from programmes import services
    note = (note or "").strip()[:300]
    if not note:
        raise MoneyError("note")
    with transaction.atomic():
        (programme,) = _lock(programme)
        _check(programme)
        programme.keep_for_next_at, programme.keep_for_next_by, programme.keep_for_next_note = \
            timezone.now(), actor, note
        programme.save(update_fields=["keep_for_next_at", "keep_for_next_by", "keep_for_next_note"])
        services.audit(actor, "wathb_keep_for_next", "Programme", programme.pk, note=note)
    return programme


def carry(programme, to_programme, amount, actor, note=""):
    """What is left moves to the institution's next programme (CARRY_OUT here, CARRY_IN there, which counts toward
    its funding)."""
    from django.db import transaction
    from programmes import payout
    from programmes.models import MoneyKind, ProgrammeMoney
    with transaction.atomic():
        programme, to_programme = _lock(programme, to_programme)
        _check(programme)
        if (to_programme.pk == programme.pk or to_programme.institution_id != programme.institution_id
                or not payout.wathb_pays(to_programme) or to_programme.cancelled_on
                or to_programme.end_date < timezone.localdate()):
            raise MoneyError("same_institution")
        amount = _amount(amount)
        if amount > returnable(programme):
            raise MoneyError("over_returnable")
        today = timezone.localdate()
        out = ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.CARRY_OUT, amount=amount,
                                            on_date=today, note=(note or "")[:300], recorded_by=actor)
        into = ProgrammeMoney.objects.create(programme=to_programme, kind=MoneyKind.CARRY_IN, amount=amount,
                                             on_date=today, note=(note or "")[:300], recorded_by=actor,
                                             counterpart=out)
        out.counterpart = into
        out.save(update_fields=["counterpart"])
        _audit(actor, "wathb_money_carried", out, to_programme_id=to_programme.pk)
        _audit(actor, "wathb_money_carried", into, from_programme_id=programme.pk)
        tell_institution(out)
        refresh_funding(to_programme, actor)
    return out


def void(entry, reason, actor):
    """A mistake: the entry no longer counts (never deleted). Money already spent or sent back cannot be voided; a
    carry is voided on both sides. The institution gets a short correction."""
    from django.db import transaction
    from programmes.models import MoneyKind, ProgrammeMoney
    reason = (reason or "").strip()[:300]
    if not reason:
        raise MoneyError("note")
    with transaction.atomic():
        entry = ProgrammeMoney.objects.select_related("programme", "counterpart").get(pk=entry.pk)
        pair = [entry] + ([entry.counterpart] if entry.counterpart_id else [])
        locked = _lock(*[e.programme for e in pair])
        entries = list(ProgrammeMoney.objects.select_for_update().filter(pk__in=[e.pk for e in pair]))
        if any(e.voided_at for e in entries):
            raise MoneyError("already_voided")
        now = timezone.now()
        for e in entries:
            e.voided_at, e.voided_by, e.void_reason = now, actor, reason
            e.save(update_fields=["voided_at", "voided_by", "void_reason"])
        for p in locked:  # money in that was voided must not have been spent or sent back
            if held_money(money(p)) < 0:
                raise MoneyError("void_spent")
        for e in entries:
            _audit(actor, "wathb_money_voided", e, reason=reason)
        tell_institution(entry, correction=True)
        for p in locked:
            if any(e.programme_id == p.pk and e.kind in (MoneyKind.INCOMING, MoneyKind.CARRY_IN) for e in entries):
                refresh_funding(p, actor, after_void=True)
    return entry


def cancel(programme, actor, note=""):
    """Cancelled before its start: nothing is supported, and the whole amount goes back within 14 days."""
    from django.db import transaction
    from programmes import services
    with transaction.atomic():
        (programme,) = _lock(programme)
        _check(programme)
        if programme.cancelled_on:
            raise MoneyError("already_cancelled")
        if timezone.localdate() >= programme.start_date:
            raise MoneyError("started")
        programme.cancelled_on = timezone.localdate()
        programme.save(update_fields=["cancelled_on"])
        services.audit(actor, "wathb_programme_cancelled", "Programme", programme.pk, note=(note or "")[:300])
        for m in programme.memberships.select_related("business"):
            services.relink_open_jobs(m.business, actor, reason="wathb_cancelled")
    return programme


# ── emails to the institution (fund.mailer) ─────────────────────────────────────

def _last4(reference):
    return f"••••{reference[-4:]}" if reference else ""


SENDER = {"ar": "وَثْب", "en": "Wathb"}  # never the fund's name: this money is not the fund's
FEE_LINE = {"ar": "رسوم وَثْب بفاتورة منفصلة، ولا تُخصم من هذا الرصيد.",
            "en": "Wathb's fee is invoiced separately and never taken from this balance."}


def institution_email(entry, lang, correction=False):
    """(subject, body) of a balance email in one language ("ar" or "en"): the amount, the date and the reference's
    last 4 characters, or a short correction; always the fee line."""
    from programmes.models import MoneyKind
    from programmes.views import Fmt
    programme = entry.programme
    fmt = Fmt(lang)
    amount, day, ref = fmt.money(entry.amount), fmt.date(entry.on_date), _last4(entry.reference)
    name = programme.name
    other = entry.counterpart.programme.name if entry.counterpart_id else ""
    if lang == "en":
        with_ref = f", reference {ref}" if ref else ""
        if correction:
            subject = f"Correction to the balance of «{name}»"
            body = (f"Correction: the entry of {amount} dated {day}{with_ref} in the balance of «{name}» was "
                    "recorded by mistake and has been voided; it no longer counts. We apologise.")
        elif entry.kind == MoneyKind.INCOMING:
            subject = f"Your transfer to the balance of «{name}»"
            body = (f"Wathb recorded your transfer to the balance of «{name}»: {amount} on {day}{with_ref}. "
                    "It appears on «Programme balance».")
        elif entry.kind == MoneyKind.RETURN:
            subject = f"Returned from the balance of «{name}»"
            body = (f"Wathb returned to your institution from the balance of «{name}»: {amount} on {day}{with_ref}. "
                    "It appears on «Programme balance».")
        else:
            subject = f"Moved from the balance of «{name}»"
            body = (f"At your request, {amount} moved on {day} from the balance of «{name}» to the balance of "
                    f"«{other}». It appears on «Programme balance» of both programmes.")
    else:
        with_ref = f"، رقمه {ref}" if ref else ""
        if correction:
            subject = f"تصحيح في رصيد «{name}»"
            body = (f"تصحيح: القيد المسجّل في رصيد برنامج «{name}» بمبلغ {amount} بتاريخ {day}{with_ref} "
                    "سُجّل خطأً وأُلغي، فلم يعد يُحسب في الرصيد. نعتذر عن ذلك.")
        elif entry.kind == MoneyKind.INCOMING:
            subject = f"وصل تحويلكم إلى رصيد «{name}»"
            body = (f"سجّل وَثْب تحويلكم إلى رصيد برنامج «{name}»: {amount} بتاريخ {day}{with_ref}. "
                    "يظهر في صفحة «رصيد البرنامج».")
        elif entry.kind == MoneyKind.RETURN:
            subject = f"إعادة من رصيد «{name}»"
            body = (f"أعاد وَثْب إلى مؤسستكم من رصيد برنامج «{name}»: {amount} بتاريخ {day}{with_ref}. "
                    "يظهر في صفحة «رصيد البرنامج».")
        else:
            subject = f"نقل من رصيد «{name}»"
            body = (f"نُقل بطلبكم من رصيد برنامج «{name}» إلى رصيد برنامج «{other}»: {amount} بتاريخ {day}. "
                    "يظهر في صفحة «رصيد البرنامج» للبرنامجين.")
    return subject[:200], f"{body}\n\n{FEE_LINE[lang]}"


def tell_institution(entry, correction=False):
    """An email to each MANAGER and FINANCE member of the institution, in the member's language, from «وَثْب» /
    "Wathb" (fund.mailer, the same outbox and address)."""
    from fund import mailer
    from fund.models import OutboxEmail
    from programmes.models import MemberRole
    members = entry.programme.institution.members.filter(
        role__in=(MemberRole.MANAGER, MemberRole.FINANCE), user__is_active=True).select_related("user")
    for member in members:
        if not member.user.email:
            continue
        lang = "en" if member.language == "en" else "ar"
        subject, body = institution_email(entry, lang, correction)
        email = OutboxEmail.objects.create(to_email=member.user.email, subject=subject, body=body,
                                           kind="programme_money", from_name=SENDER[lang], language=lang)
        mailer.queue(email)


# ── reminders to the admins (the lazy cycle, fund.weekly.lazy) ──────────────────

RETURN_SOON = datetime.timedelta(days=4)


def send_reminders(now=None):
    """Once each, to every admin: 4 days before the return deadline and on the day, while money is still to go back
    (and not kept for the next programme); 60 days after the last day, money still kept for the next programme."""
    from django.db import IntegrityError, transaction
    from accounts.models import Role, User
    from notifications.models import Notification, NotificationType
    from programmes import payout
    from programmes.models import Programme, WathbReminder
    from programmes.views import Fmt
    from yawmiyati.money import format_money
    today = (now or timezone.now()).astimezone(timezone.get_current_timezone()).date()
    fmt = Fmt("ar")
    sent = 0
    for p in Programme.objects.filter(payout.daily_paid_q()).select_related("institution"):
        if not payout.wathb_pays(p):
            continue
        finished = p.cancelled_on is not None or today > p.end_date
        if not finished:
            continue
        b = balance(p, today)
        due = []
        if b["return_due"]:
            deadline = b["return_deadline"]
            if today >= deadline:
                due.append(("return_due", f"اليوم آخر موعد لإعادة {format_money(b['returnable'])} إلى "
                                          f"{p.institution.name} من رصيد «{p.name}»."))
            elif today >= deadline - RETURN_SOON:
                due.append(("return_soon", f"أعِد {format_money(b['returnable'])} إلى {p.institution.name} من رصيد "
                                           f"«{p.name}» قبل {fmt.date(deadline)}."))
        if b["kept_for_next"] and today >= last_day(p) + KEEP_REMINDER_AFTER:
            due.append(("kept_60", f"مضى ٦٠ يومًا على نهاية «{p.name}» و{format_money(b['kept_for_next'])} ما زال "
                                   f"محجوزًا لبرنامج {p.institution.name} القادم. انقله إليه أو أعِده."))
        for kind, body in due:
            try:
                with transaction.atomic():
                    WathbReminder.objects.create(programme=p, kind=kind)
            except IntegrityError:
                continue
            notification_type = (NotificationType.WATHB_KEPT_MONEY if kind == "kept_60"
                                 else NotificationType.WATHB_RETURN_DUE)
            for admin in User.objects.filter(role=Role.ADMIN, is_active=True):
                Notification.objects.create(recipient=admin, notification_type=notification_type,
                                            title="رصيد برنامج", body=body, related_model="Programme",
                                            related_id=str(p.pk))
            sent += 1
    return sent
