"""
create_review_accounts — the Google Play review accounts (run once, by the product owner).

Creates a verified test business «مراجعة Google – منشأة», a verified test worker «مراجعة Google – عامل»
and one published work opportunity from that business. All are test data (is_test, see
accounts/test_data.py): left out of the pilot summary and the observer dashboard, invisible to real
workers, and the review worker can only apply to test opportunities.

    python manage.py create_review_accounts --business-phone 0599… --worker-phone 0599…

Both accounts get a strong random password, printed once to this terminal and stored only hashed.
Refuses to run if either phone number already has an account, so it never touches a real one.
"""
import datetime
import secrets

from django.contrib.auth.password_validation import validate_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.consent import CONSENT_VERSION
from accounts.models import BusinessProfile, Role, User, VerificationStatus, WorkerProfile
from accounts.utils import normalize_phone

BUSINESS_NAME = "مراجعة Google – منشأة"
WORKER_NAME = "مراجعة Google – عامل"
# No look-alike characters, so the password can be typed from the screen into the Play Console.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
LENGTH = 18
OPPORTUNITY_DAYS_AHEAD = 30


def strong_password():
    while True:
        password = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
        if any(c.isdigit() for c in password) and any(c.isupper() for c in password) and any(c.islower() for c in password):
            validate_password(password)
            return password


class Command(BaseCommand):
    help = "Create the Google Play review business, worker and work opportunity (test data)."

    def add_arguments(self, parser):
        parser.add_argument("--business-phone", required=True)
        parser.add_argument("--worker-phone", required=True)

    def handle(self, *args, **options):
        from audit.models import AuditEvent
        from jobs.models import JobCategory, JobListing, JobListingStatus

        try:
            business_phone = normalize_phone(options["business_phone"])
            worker_phone = normalize_phone(options["worker_phone"])
        except ValueError as exc:
            raise CommandError(f"Invalid phone number: {exc}")
        if business_phone == worker_phone:
            raise CommandError("The two accounts need different phone numbers.")
        taken = list(User.objects.filter(phone__in=[business_phone, worker_phone]).values_list("phone", flat=True))
        if taken:
            raise CommandError(f"Already registered, nothing was changed: {', '.join(taken)}")

        now = timezone.now()
        business_password, worker_password = strong_password(), strong_password()
        with transaction.atomic():
            business_user = User.objects.create_user(
                business_phone, business_password, role=Role.BUSINESS, is_verified=True,
                consent_version=CONSENT_VERSION, accepted_at=now)
            business = BusinessProfile.objects.create(
                user=business_user, is_test=True, legal_name=BUSINESS_NAME, trade_name=BUSINESS_NAME,
                location_city="غزة", location_address="مدينة غزة",
                contact_name=BUSINESS_NAME, contact_phone=business_phone,
                verification_status=VerificationStatus.APPROVED)
            worker_user = User.objects.create_user(
                worker_phone, worker_password, role=Role.WORKER, is_verified=True,
                consent_version=CONSENT_VERSION, accepted_at=now)
            WorkerProfile.objects.create(user=worker_user, is_test=True, full_name=WORKER_NAME, location_city="غزة")
            job = JobListing.objects.create(
                business=business, category=JobCategory.CLEANING,
                title="تنظيف وترتيب مستودع (فرصة عمل للمراجعة)",
                description="فرصة عمل تجريبية لمراجعة Google Play: تنظيف مستودع صغير وترتيب الرفوف.",
                location_address="مدينة غزة", location_city="غزة",
                work_date=timezone.localdate() + datetime.timedelta(days=OPPORTUNITY_DAYS_AHEAD),
                start_time=datetime.time(8, 0), end_time=datetime.time(14, 0), num_workers_needed=1,
                wage_amount=5000, wage_currency="ILS", wage_basis="PER_DAY", payment_method="JAWWAL_PAY",
                status=JobListingStatus.PUBLISHED, published_at=now)
            for user in (business_user, worker_user):
                AuditEvent.objects.create(actor=None, action="review_account_created", model_name="User",
                                          object_id=str(user.pk), details={"role": user.role, "is_test": True})

        self.stdout.write("Created the Google Play review accounts (test data). Passwords are shown ONCE:\n")
        self.stdout.write(f"  Business  «{BUSINESS_NAME}»  phone {business_phone}  password {business_password}")
        self.stdout.write(f"  Worker    «{WORKER_NAME}»  phone {worker_phone}  password {worker_password}")
        self.stdout.write(f"\n  Work opportunity «{job.title}» on {job.work_date}, published.")
        self.stdout.write("\nPut them in Play Console → App content → App access. Do not save them in the repository.")
