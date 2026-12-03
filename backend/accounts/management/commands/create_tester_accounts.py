"""
create_tester_accounts — accounts for the Google Play closed-test testers (run once, by the product owner).

For each tester N (from --start, --count of them): a verified test business «مختبر N – منشأة» on
05900100NN and a verified test worker «مختبر N – عامل» on 05900200NN. All are test data (is_test, see
accounts/test_data.py): left out of the pilot summary and the observer dashboard, invisible to real
workers, and the tester workers only see test businesses' work opportunities. No work opportunity is
created; the testers publish their own.

    python manage.py create_tester_accounts                       # testers 1–14
    python manage.py create_tester_accounts --start 15 --count 3  # testers 15–17

Every account gets a strong random password, printed once to this terminal in a table and stored only
hashed. Refuses to run if any of the phone numbers already has an account, so it never touches a real one.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.consent import CONSENT_VERSION
from accounts.management.commands.create_review_accounts import strong_password
from accounts.models import BusinessProfile, Role, User, VerificationStatus, WorkerProfile
from accounts.utils import normalize_phone

BUSINESS_PHONE = "05900100{:02d}"
WORKER_PHONE = "05900200{:02d}"
LAST_TESTER = 99  # two digits in the phone numbers


def business_name(n):
    return f"مختبر {n} – منشأة"


def worker_name(n):
    return f"مختبر {n} – عامل"


class Command(BaseCommand):
    help = "Create a verified test business and test worker for each Google Play closed-test tester."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=14)
        parser.add_argument("--start", type=int, default=1)

    def handle(self, *args, **options):
        from audit.models import AuditEvent

        start, count = options["start"], options["count"]
        if start < 1 or count < 1 or start + count - 1 > LAST_TESTER:
            raise CommandError(f"Testers must be numbered 1–{LAST_TESTER} (--start ≥ 1, --count ≥ 1).")
        testers = range(start, start + count)
        phones = {n: (BUSINESS_PHONE.format(n), WORKER_PHONE.format(n)) for n in testers}
        normalized = [normalize_phone(p) for pair in phones.values() for p in pair]
        taken = list(User.objects.filter(phone__in=normalized).values_list("phone", flat=True))
        if taken:
            raise CommandError(f"Already registered, nothing was changed: {', '.join(sorted(taken))}")

        now = timezone.now()
        rows = []
        with transaction.atomic():
            for n in testers:
                business_phone, worker_phone = phones[n]
                business_password, worker_password = strong_password(), strong_password()
                business_user = User.objects.create_user(
                    normalize_phone(business_phone), business_password, role=Role.BUSINESS, is_verified=True,
                    consent_version=CONSENT_VERSION, accepted_at=now)
                BusinessProfile.objects.create(
                    user=business_user, is_test=True, legal_name=business_name(n), trade_name=business_name(n),
                    location_city="غزة", location_address="مدينة غزة",
                    contact_name=business_name(n), contact_phone=business_user.phone,
                    verification_status=VerificationStatus.APPROVED)
                worker_user = User.objects.create_user(
                    normalize_phone(worker_phone), worker_password, role=Role.WORKER, is_verified=True,
                    consent_version=CONSENT_VERSION, accepted_at=now)
                WorkerProfile.objects.create(user=worker_user, is_test=True, full_name=worker_name(n),
                                             location_city="غزة")
                for user in (business_user, worker_user):
                    AuditEvent.objects.create(actor=None, action="tester_account_created", model_name="User",
                                              object_id=str(user.pk),
                                              details={"role": user.role, "is_test": True, "tester": n})
                rows.append((n, business_phone, business_password, worker_phone, worker_password))

        self.stdout.write(f"Created {count} tester(s), a business and a worker each (test data). "
                          "Passwords are shown ONCE:\n")
        self.stdout.write(f"  {'Tester':<7}{'Business phone':<16}{'Business password':<21}"
                          f"{'Worker phone':<14}Worker password")
        for n, business_phone, business_password, worker_phone, worker_password in rows:
            self.stdout.write(f"  {n:<7}{business_phone:<16}{business_password:<21}"
                              f"{worker_phone:<14}{worker_password}")
        self.stdout.write("\nSend each tester their two lines privately. Do not save them in the repository.")
