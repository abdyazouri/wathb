"""Demo service only (settings.DEMO_MODE): simulate one week of a programme for the «وَثْب تجريبي» iPhone build.

simulate_week creates, for each participating test business, accepted and completed tasks with wages the worker
acknowledged (VERIFIED_PAID, proof WORKER_ACK) on the programme's operating days of one week, up to each business's
capacity per day and never above its weekly cap. Nobody works twice on a date. Workers are test workers: the list's
in a LIST programme, otherwise the demo's own, plus new «عامل محاكاة» test workers when more are needed. Everything is
test data (is_test) and the run is audited.
"""
import datetime
from collections import defaultdict

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from programmes import ledger as L

SIM_WORKER_PHONE = "05900600{:02d}"
SIM_WORKERS_MAX = 99


class SimulationError(Exception):
    pass


def operating_dates(programme, week, today):
    """The week's operating days (the first operating_days_per_week days from Saturday: 6 = Saturday to
    Thursday) that fall within the programme, up to today."""
    return [d for d in (week + datetime.timedelta(days=i) for i in range(programme.operating_days_per_week))
            if programme.covers(d) and d <= today]


def _week_to_fill(programme, today, week=None):
    from jobs.models import JobListing
    from programmes.models import FundingPath
    if programme.funding_path == FundingPath.FUND:
        return _fund_week_to_fill(programme, today, week)
    weeks = [w for w in L.programme_weeks(programme) if operating_dates(programme, w, today)]
    if week is not None:
        if week not in weeks:
            raise SimulationError("الأسبوع ليس من أسابيع البرنامج التي بدأت.")
        return week
    used = set(JobListing.objects.filter(programme=programme).values_list("work_date", flat=True))
    for w in weeks:
        if not any(w <= d <= w + datetime.timedelta(days=6) for d in used):
            return w
    raise SimulationError("لا أسبوع فارغًا بدأ بعد في هذا البرنامج. أنشئ برنامجًا يبدأ في تاريخ مضى، أو اختر أسبوعًا.")


def _fund_week_to_fill(programme, today, week=None):
    """A FUND programme is supported only in the weeks the fund's check activated: the oldest ACTIVE week with no
    days yet (and operating days up to today)."""
    from fund.models import ProgrammeWeek, WeekStatus
    from jobs.models import JobListing
    active = list(ProgrammeWeek.objects.filter(programme=programme, status=WeekStatus.ACTIVE).order_by("week_start")
                  .values_list("week_start", flat=True))
    if week is not None:
        if week not in active:
            raise SimulationError("هذا الأسبوع غير مفعّل لهذا البرنامج.")
        return week
    used = set(JobListing.objects.filter(programme=programme).values_list("work_date", flat=True))
    for w in active:
        if operating_dates(programme, w, today) and not any(w <= d <= w + datetime.timedelta(days=6) for d in used):
            return w
    raise SimulationError("لا أسبوع مفعّل فارغ قد بدأ لهذا البرنامج. شغّل فحص الصندوق لأسبوع مضى أولًا.")


def _workers(programme):
    """Test workers who may work in the programme, in a stable order."""
    from accounts.models import Role, User
    from programmes.models import Eligibility, EligibleWorker
    if programme.eligibility == Eligibility.LIST:
        ids = EligibleWorker.objects.filter(programme=programme, worker__isnull=False, via_task=False).values("worker")
        qs = User.objects.filter(pk__in=ids)
    else:
        qs = User.objects.filter(role=Role.WORKER)
    return list(qs.filter(worker_profile__is_test=True, is_active=True, deleted_at__isnull=True).order_by("phone"))


def _new_worker(created):
    from accounts.models import Role, User, WorkerProfile
    from accounts.utils import normalize_phone
    for i in range(1, SIM_WORKERS_MAX + 1):
        phone = normalize_phone(SIM_WORKER_PHONE.format(i))
        if not User.objects.filter(phone=phone).exists():
            user = User.objects.create_user(phone, None, role=Role.WORKER, is_verified=True)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            WorkerProfile.objects.create(user=user, is_test=True, full_name=f"عامل محاكاة {i}", location_city="غزة")
            created.append(user)
            return user
    return None


@transaction.atomic
def simulate_week(programme, actor, week=None, ip=None):
    if not getattr(settings, "DEMO_MODE", False):
        raise SimulationError("متاح في الخدمة التجريبية فقط.")
    from assignments.models import Assignment, AssignmentStatus
    from programmes.management.commands.seed_org_demo import ACK, make_day
    from programmes.models import Eligibility
    from programmes.services import audit

    today = timezone.localdate()
    week = _week_to_fill(programme, today, week)
    dates = operating_dates(programme, week, today)
    if not dates:
        raise SimulationError("لا أيام عمل في هذا الأسبوع حتى اليوم.")
    from programmes.models import FundingPath
    if programme.funding_path == FundingPath.FUND and len(dates) > 1:
        dates = dates[:-1]  # a quiet last day, so settling the week shows money going back to the pool
    memberships = [m for m in programme.memberships.select_related("business").order_by("business__legal_name")
                   if m.business.is_test and any(m.covers(d) for d in dates)]
    if not memberships:
        raise SimulationError("لا منشآت تجريبية مشاركة في هذا الأسبوع.")
    pool = _workers(programme)
    busy = defaultdict(set)  # date → workers already working that day (anywhere)
    for worker_id, work_date in Assignment.objects.filter(
            job__work_date__in=dates, status__in=[AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE,
                                                  AssignmentStatus.COMPLETED]).values_list("worker_id", "job__work_date"):
        busy[work_date].add(worker_id)
    created_workers, by_business, n = [], [], 0
    for m in memberships:
        per_day = m.business.capacity or 1
        cap = m.weekly_cap or programme.weekly_days_cap_per_business or per_day * len(dates)
        made = 0
        for day in dates:
            if not m.covers(day):
                continue
            for _ in range(per_day):
                if made >= cap:
                    break
                worker = next((w for w in pool if w.pk not in busy[day]), None)
                if worker is None and programme.eligibility == Eligibility.OPEN:
                    worker = _new_worker(created_workers)
                    if worker is not None:
                        pool.append(worker)
                if worker is None:
                    break
                busy[day].add(worker.pk)
                make_day(programme, m.business, programme.category or m.business.category or "OTHER", worker, day,
                         ACK, n, wage=programme.reference_daily_wage, reference=f"JP-SIM-{programme.pk}-{day:%m%d}-{n:04d}",
                         title="يوم عمل (محاكاة)")
                made += 1
                n += 1
        by_business.append({"business_id": m.business_id, "name": m.business.legal_name, "days": made, "weekly_cap": cap})
    audit(actor, "demo_week_simulated", "Programme", programme.pk, ip=ip, week_start=str(week), days=n,
          workers_created=len(created_workers), businesses={str(b["business_id"]): b["days"] for b in by_business})
    return {"programme_id": programme.pk, "week_number": L.week_number(programme, week), "week_start": week.isoformat(),
            "dates": [d.isoformat() for d in dates], "days_created": n, "workers_created": len(created_workers),
            "businesses": by_business}
