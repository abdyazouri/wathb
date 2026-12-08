"""seed_institution_demo — a fictional institution and programme to see /org/ locally.

    DEBUG=True (or ALLOW_DEMO_SEED=1) and ELIGIBILITY_HASH_KEY set:
    python manage.py seed_institution_demo

Creates «جمعية العرض التجريبية» with one four-week programme, 6 businesses, 24 workers on the list, days with
every proof level and state (worker confirmed, admin phone call, resolved dispute, awaiting the worker, an
open dispute, not finished), weeks paid (confirmed, awaiting the business, «لم أستلمها») and unpaid, and a late
day that becomes an adjustment. Everything is test data (is_test) with phone numbers from the test range
059004xxxx / 059005xxxx, so it never counts and real users never see it.

Never runs in production (IS_PRODUCTION), even with ALLOW_DEMO_SEED. Prints one-time set-password links for
the three demo users (manager, M&E, finance); no password is printed.
"""
import datetime
import os
import random

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import BusinessProfile, Role, User, WorkerProfile

INSTITUTION = "جمعية العرض التجريبية"
BUSINESSES = ["مخبز الأمل", "بقالة الحيّ", "ورشة النجارة", "مطعم البحر", "مشتل الزيتون", "محل الخياطة"]
CATEGORIES = ["FOOD", "RETAIL", "CONSTRUCTION", "FOOD", "AGRICULTURE", "OTHER"]
BUSINESS_PHONE = "05900400{:02d}"
WORKER_PHONE = "05900500{:02d}"
WORKERS = 24
WEEKS = 4


def demo_allowed():
    if getattr(settings, "IS_PRODUCTION", False):
        return False
    return bool(settings.DEBUG) or os.environ.get("ALLOW_DEMO_SEED") == "1"


class Command(BaseCommand):
    help = "Create fictional demo data for the institution account (never in production)."

    def handle(self, *args, **options):
        if not demo_allowed():
            raise CommandError("Refused: demo data only with DEBUG=True or ALLOW_DEMO_SEED=1, and never in production.")
        if not settings.ELIGIBILITY_HASH_KEY:
            raise CommandError("Set ELIGIBILITY_HASH_KEY (any local value) first.")
        from programmes.models import Institution
        if Institution.objects.filter(name=INSTITUTION).exists():
            raise CommandError("The demo institution already exists; nothing was changed.")
        phones = [BUSINESS_PHONE.format(i + 1) for i in range(len(BUSINESSES))] + \
                 [WORKER_PHONE.format(i + 1) for i in range(WORKERS)]
        from accounts.utils import normalize_phone
        if User.objects.filter(phone__in=[normalize_phone(p) for p in phones]).exists():
            raise CommandError("Demo phone numbers are already registered; nothing was changed.")
        random.seed(20261205)
        with transaction.atomic():
            links = self.seed()
        self.stdout.write(self.style.SUCCESS("Demo institution created (test data). One-time set-password links:"))
        for role, email, link in links:
            self.stdout.write(f"  {role:<8} {email}\n    {link}")
        self.stdout.write("Then sign in at /org/login/.")

    def seed(self):
        from programmes import ledger as L
        from programmes import services
        from programmes.models import BusinessConfirmation, InstitutionKind, MemberRole, SupportPayment

        today = timezone.localdate()
        start = L.week_start(today) - datetime.timedelta(days=7 * (WEEKS - 1))  # this week is the 4th
        institution = services.create_institution(name=INSTITUTION, kind=InstitutionKind.ASSOCIATION,
                                                  notes="بيانات عرض وهمية")
        programme = services.create_programme(
            institution=institution, name="دعم الأجور اليومية — عرض", donor="مانح تجريبي", region="مدينة غزة",
            start_date=start, end_date=start + datetime.timedelta(days=7 * WEEKS - 1), reference_daily_wage=6000,
            support_per_day=3000, support_cap_per_day=2500, support_budget=180000, weekly_days_cap_per_business=6,
            share_payment_method="تعويض أسبوعي للمنشأة من قناة المؤسسة", mou_signed=True, data_sharing_signed=False,
            eligibility="LIST")
        links = []
        for role, email in ((MemberRole.MANAGER, "demo-manager@example.org"), (MemberRole.ME, "demo-me@example.org"),
                            (MemberRole.FINANCE, "demo-finance@example.org")):
            member, link = services.create_member(institution=institution, name=f"عضو العرض — {role.label}",
                                                  email=email, role=role)
            links.append((role.value, email, link))

        businesses = []
        for i, name in enumerate(BUSINESSES):
            phone = normalize(BUSINESS_PHONE.format(i + 1))
            user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            bp = BusinessProfile.objects.create(user=user, is_test=True, legal_name=name, trade_name=name,
                                                location_city="غزة", location_address="غزة", contact_name=name,
                                                contact_phone=phone, verification_status="APPROVED")
            services.add_business(programme, bp, start)
            businesses.append(bp)
        workers = []
        for i in range(WORKERS - 4):  # 4 listed numbers stay unregistered
            phone = normalize(WORKER_PHONE.format(i + 1))
            user = User.objects.create_user(phone, None, role=Role.WORKER, is_verified=True)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            WorkerProfile.objects.create(user=user, is_test=True, full_name=f"عامل تجريبي {i + 1}", location_city="غزة")
            workers.append(user)
        csv_text = "phone,ref\n" + "\n".join(f"{WORKER_PHONE.format(i + 1)},REF-{i + 1:03d}" for i in range(WORKERS))
        services.import_workers(programme, csv_text)

        finance = User.objects.get(email="demo-finance@example.org")
        n = 0
        for week in range(WEEKS):
            for b, business in enumerate(businesses):
                for k in range(random.randint(3, 6)):
                    day = start + datetime.timedelta(days=7 * week + (k + b) % 7)
                    if day > today:
                        continue
                    state = self.pick_state(week, day, today)
                    self.make_day(programme, business, CATEGORIES[b], workers[n % len(workers)], day, state, n)
                    n += 1
        # Weeks 1 and 2 are paid: confirmed, awaiting the business, and one «لم أستلمها».
        for week in range(2):
            ws = start + datetime.timedelta(days=7 * week)
            for b, business in enumerate(businesses):
                line = L.Ledger(programme).line(ws, business.pk)
                if line is None or line.amount_due <= 0 or line.frozen is not None:
                    continue
                payment = L.record_payment(programme, ws, business.pk, f"DEMO-{week + 1}{b + 1:02d}", finance)
                if week == 0 and b != 2:
                    L.respond_to_payment(payment, business.user, received=True)
                elif week == 0 and b == 2:
                    L.respond_to_payment(payment, business.user, received=False)
        # A week-1 day confirmed after its week was paid: an adjustment on week 3.
        self.make_day(programme, businesses[0], CATEGORIES[0], workers[1], start + datetime.timedelta(days=2),
                      "WORKER_ACK", n + 1)
        assert SupportPayment.objects.filter(business_status=BusinessConfirmation.NOT_RECEIVED).exists()
        return links

    @staticmethod
    def pick_state(week, day, today):
        if (today - day).days <= 1:
            return random.choice(["NOT_FINISHED", "AWAITING_ACK", "WORKER_ACK"])
        return random.choices(["WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED", "AWAITING_ACK", "OPEN_DISPUTE"],
                              weights=[70, 8, 5, 10, 7])[0]

    @staticmethod
    def make_day(programme, business, category, worker, day, state, n):
        from assignments.models import Assignment, AssignmentStatus, CompletionRecord
        from disputes.models import Dispute
        from jobs.models import ApplicationStatus, JobApplication, JobListing
        from wages.models import PaymentDeclaration, WageObligation

        wage = random.choice([5000, 6000, 7000])
        job = JobListing.objects.create(
            business=business, category=category, title=f"فرصة عمل تجريبية {n + 1}", description="بيانات عرض",
            location_address="غزة", location_city="غزة", work_date=day, start_time=datetime.time(8),
            end_time=datetime.time(14), wage_amount=wage, status="FILLED", programme=programme,
            published_at=timezone.now())
        app = JobApplication.objects.create(job=job, worker=worker, status=ApplicationStatus.ACCEPTED,
                                            terms_at_apply=job.material_terms_snapshot())
        finished = state != "NOT_FINISHED"
        task = Assignment.objects.create(job=job, worker=worker, application=app,
                                         terms_snapshot=job.material_terms_snapshot(), accepted_at=timezone.now(),
                                         status=AssignmentStatus.COMPLETED if finished else AssignmentStatus.ACCEPTED)
        if not finished:
            return
        CompletionRecord.objects.create(assignment=task, submitted_by=worker, status="CONFIRMED", confirmed_at=timezone.now())
        statuses = {"WORKER_ACK": ("VERIFIED_PAID", "WORKER_ACK", "ACKNOWLEDGED"),
                    "ADMIN_PHONE": ("VERIFIED_PAID", "ADMIN_PHONE", "VERIFIED"),
                    "DISPUTE_RESOLVED": ("VERIFIED_PAID", "DISPUTE_RESOLVED", "VERIFIED"),
                    "AWAITING_ACK": ("AWAITING_ACK", "", "SUBMITTED"),
                    "OPEN_DISPUTE": ("DISPUTED", "", "DISPUTED")}
        wage_status, proof, declaration_status = statuses[state]
        obligation = WageObligation.objects.create(assignment=task, amount=wage, currency="ILS", due_date=day,
                                                   status=wage_status, proof_level=proof)
        PaymentDeclaration.objects.create(
            wage_obligation=obligation, declared_amount=wage, currency="ILS", payment_date=day,
            payment_method="JAWWAL_PAY", transaction_reference=f"JP-DEMO-{n:05d}", declared_by=business.user,
            status=declaration_status)
        if state in ("OPEN_DISPUTE", "DISPUTE_RESOLVED"):
            Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=task, wage_obligation=obligation,
                                   raised_by=worker, description="نص اعتراض تجريبي لا يظهر للمؤسسة",
                                   status="OPEN" if state == "OPEN_DISPUTE" else "RESOLVED")


def normalize(local):
    from accounts.utils import normalize_phone
    return normalize_phone(local)
