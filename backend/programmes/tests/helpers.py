"""Shared fixtures for the institution programme tests."""
import datetime

from django.utils import timezone

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from programmes import services
from programmes.models import Institution, MemberRole, Programme

HASH_KEY = "test-eligibility-key"


def make_business(phone, name="منشأة", approved=True, is_test=False):
    user = User.objects.create_user(phone, "P@ss1234", role=Role.BUSINESS, is_verified=True)
    bp = BusinessProfile.objects.create(
        user=user, legal_name=name, trade_name=name, location_city="غزة", location_address="غزة",
        contact_name=name, contact_phone=phone, is_test=is_test,
        verification_status="APPROVED" if approved else "PENDING")
    return user, bp


def make_worker(phone, name="عامل", is_test=False):
    user = User.objects.create_user(phone, "P@ss1234", role=Role.WORKER, is_verified=True)
    WorkerProfile.objects.create(user=user, full_name=name, location_city="غزة", is_test=is_test)
    return User.objects.get(pk=user.pk)


def make_programme(start=None, weeks=4, **overrides):
    start = start or timezone.localdate() - datetime.timedelta(days=14)
    institution = overrides.pop("institution", None) or Institution.objects.create(name="جمعية الأمل")
    fields = dict(institution=institution, name="برنامج دعم الأجور", donor="مانح", region="غزة",
                  start_date=start, end_date=start + datetime.timedelta(days=7 * weeks - 1),
                  reference_daily_wage=5000, support_per_day=2500, support_cap_per_day=3000,
                  support_budget=500000, share_payment_method="تعويض أسبوعي للمنشأة من قناة المؤسسة",
                  eligibility="LIST")
    fields.update(overrides)
    return Programme.objects.create(**fields)


def make_member(programme, role=MemberRole.MANAGER, email=None, password="Strong-Pass-2026!"):
    member, _ = services.create_member(institution=programme.institution, name=f"عضو {role}",
                                       email=email or f"{role.lower()}@example.org", role=role)
    member.user.set_password(password)
    member.user.save(update_fields=["password"])
    return member


def make_day(programme, business, worker, work_date, wage_status=None, proof="", wage=5000, title="فرصة"):
    """A programme day: a supported job on work_date, an accepted task with frozen terms and, optionally,
    a wage in wage_status (with proof_level when VERIFIED_PAID)."""
    from assignments.models import Assignment, AssignmentStatus
    from jobs.models import ApplicationStatus, JobApplication, JobListing
    from wages.models import WageObligation
    job = JobListing.objects.create(
        business=business, title=title, description="d", location_address="غزة", location_city="غزة",
        work_date=work_date, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=wage,
        status="FILLED", programme=programme, published_at=timezone.now())
    app = JobApplication.objects.create(job=job, worker=worker, status=ApplicationStatus.ACCEPTED)
    task = Assignment.objects.create(job=job, worker=worker, application=app, terms_snapshot=job.material_terms_snapshot(),
                                     status=AssignmentStatus.COMPLETED if wage_status else AssignmentStatus.ACCEPTED)
    if wage_status:
        WageObligation.objects.create(assignment=task, amount=wage, currency="ILS", due_date=work_date,
                                      status=wage_status, proof_level=proof)
    return task


def saturday_on_or_before(day):
    return day - datetime.timedelta(days=(day.weekday() - 5) % 7)
