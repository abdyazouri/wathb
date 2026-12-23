"""seed_org_demo — rebuild the isolated /org/ demo from scratch (settings.DEMO_MODE only, SQLite only).

    DEMO_ORG_NAME=… DEMO_ORG_LOGIN=… DEMO_ORG_PASSWORD=… DEMO_FINANCE_LOGIN=… DEMO_FINANCE_PASSWORD=… \
    DEMO_ADMIN_PHONE=… DEMO_ADMIN_PASSWORD=… DEMO_BUSINESS_PHONE=… DEMO_BUSINESS_PASSWORD=… \
    DEMO_WORKER_PHONE=… DEMO_WORKER_PASSWORD=… DEMO_DONOR_EMAIL=… DEMO_DONOR_REF=… python manage.py seed_org_demo
    (DEMO_PROGRAMME_NAME optional, default «برنامج دعم أجور اليومية»)

For the «وَثْب تجريبي» iPhone build, one phone plays every role: the demo admin, the business «مخبز السنابل» and one
of the 24 workers (one whose days are all acknowledged, so the dashboard's numbers stay as they are) sign in with
DEMO_*_PHONE and DEMO_*_PASSWORD (Palestinian mobile numbers, e.g. 0599xxxxxx). The six programme businesses get a
category and a capacity after joining (so their weekly caps, and the numbers, do not change), and four more
verified construction businesses in no programme make the admin's suggestions list non-empty.

Empties the demo database and creates the data of the example report handed to the association, number for
number: one programme from Sat 7 Nov to Fri 4 Dec 2026, six fictional businesses, 24 pseudonymous workers on
the list (all matched), 113 days (104 acknowledged by the worker, 3 admin phone, 2 disputes resolved for the
worker, 2 awaiting the worker, 2 open disputes), weeks 1–3 paid by finance and week 4 open (520 ILS). Every
work day is in November (week 4's on Sat 28 to Mon 30 Nov), so the November report matches the dashboard.

Nothing depends on the date it runs or is opened: every day is in the past, nothing is left that an automatic
action could change, and the payments carry their own dates. The organisation's name, login and password are
read from the environment and never printed, as are the finance member's login and password: the manager and
finance can sign in (finance records the week 4 payment live); the M&E member cannot.
"""
import datetime
import os
import random
from collections import defaultdict

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

DEFAULT_PROGRAMME_NAME = "برنامج دعم أجور اليومية"
PASSWORD_MIN_LENGTH = 12

START = datetime.date(2026, 11, 7)  # a Saturday
END = datetime.date(2026, 12, 4)  # a Friday
WEEKS = [START + datetime.timedelta(days=7 * w) for w in range(4)]
WORK_DAYS = [6, 6, 6, 3]  # per week: Saturday to Thursday; week 4 only Saturday to Monday (still November)
DAILY_WAGE = 4000  # agorot (40 ILS, per day)
SUPPORT_PER_DAY = 2000  # agorot (20 ILS per worker-acknowledged day)
BUDGET = 1800000  # agorot (18,000 ILS)

BUSINESSES = [  # (name, category)
    ("مخبز السنابل", "FOOD"),
    ("بقالة الصفا", "RETAIL"),
    ("مشتل الزيتون", "AGRICULTURE"),
    ("ورشة الأمل للنجارة", "CONSTRUCTION"),
    ("مغسلة الندى", "CLEANING"),
    ("مستودع البيدر", "LOADING"),
]
BUSINESS_PHONE = "05900400{:02d}"
WORKER_PHONE = "05900500{:02d}"
WORKERS = 24
FIVE_DAY_WORKERS = 17  # the other 7 work 4 days: 17 × 5 + 7 × 4 = 113
CAPACITIES = [2, 1, 2, 2, 1, 3]  # B1–B6, workers per day; set after joining, so no weekly cap applies
CONSTRUCTION = [("ورشة الإعمار للبناء", 3), ("مقاولات السنديان", 5), ("ورشة الحجر الأبيض", 8), ("بنّاؤو الشاطئ", 10)]
APP_LOGINS = (("admin", "DEMO_ADMIN_PHONE", "DEMO_ADMIN_PASSWORD"),
              ("business", "DEMO_BUSINESS_PHONE", "DEMO_BUSINESS_PASSWORD"),
              ("worker", "DEMO_WORKER_PHONE", "DEMO_WORKER_PASSWORD"))

ACK, PHONE, RESOLVED, AWAITING, OPEN = "WORKER_ACK", "ADMIN_PHONE", "DISPUTE_RESOLVED", "AWAITING_ACK", "OPEN_DISPUTE"

# Days per business (B1–B6) per week (W1–W4), as in the example report.
PLAN = {
    (0, 0): {ACK: 5}, (0, 1): {ACK: 5}, (0, 2): {ACK: 5, PHONE: 1}, (0, 3): {ACK: 3},
    (1, 0): {ACK: 2}, (1, 1): {ACK: 3}, (1, 2): {ACK: 3}, (1, 3): {ACK: 4},
    (2, 0): {ACK: 6}, (2, 1): {ACK: 4, PHONE: 1, RESOLVED: 1}, (2, 2): {ACK: 6}, (2, 3): {ACK: 3, PHONE: 1},
    (3, 0): {ACK: 4}, (3, 1): {ACK: 4}, (3, 2): {ACK: 4}, (3, 3): {ACK: 5},
    (4, 0): {ACK: 3}, (4, 1): {ACK: 1, RESOLVED: 1}, (4, 2): {ACK: 2}, (4, 3): {ACK: 3},
    (5, 0): {ACK: 7}, (5, 1): {ACK: 6}, (5, 2): {ACK: 8}, (5, 3): {ACK: 8},
}
# Days on a given date, on top of PLAN.
FIXED = {
    (0, 3): [(datetime.date(2026, 11, 29), AWAITING), (datetime.date(2026, 11, 30), AWAITING)],
    (2, 3): [(datetime.date(2026, 11, 28), OPEN)],
    (3, 2): [(datetime.date(2026, 11, 24), OPEN)],
}
# Finance paid weeks 1–3 on the Sunday after each; the businesses that have not confirmed week 3.
PAID_ON = {0: datetime.date(2026, 11, 15), 1: datetime.date(2026, 11, 22), 2: datetime.date(2026, 11, 29)}
UNCONFIRMED = {(2, 1), (2, 4)}  # (week, business): W3, B2 and B5


def at(day, hour, minute=0):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)))


def schedule():
    """[(date, business index, state, worker index)]: every planned day with a worker. Nobody works in two
    places on the same date; 17 workers get 5 days and 7 get 4."""
    slots = []
    for (b, w), states in sorted(PLAN.items()):
        fixed = FIXED.get((b, w), [])
        taken = {(d - WEEKS[w]).days for d, _ in fixed}
        week_days = WORK_DAYS[w]
        rotation = [(2 * b + w + k) % week_days for k in range(week_days)]
        order = [o for o in rotation if o not in taken] + [o for o in rotation if o in taken]
        offsets = [order[i % week_days] for i in range(sum(states.values()))]  # extra days double up on a date
        flat = [s for s, n in states.items() for _ in range(n)]
        slots += [(WEEKS[w] + datetime.timedelta(days=o), b, s) for o, s in zip(sorted(offsets), flat)]
        slots += [(d, b, s) for d, s in fixed]
    left = [5 if i < FIVE_DAY_WORKERS else 4 for i in range(WORKERS)]
    at_business = defaultdict(int)
    by_date = defaultdict(list)
    for slot in slots:
        by_date[slot[0]].append(slot)
    result = []
    for day in sorted(by_date):
        busy = set()
        for d, b, s in sorted(by_date[day], key=lambda x: x[1]):
            worker = min((i for i in range(WORKERS) if i not in busy and left[i] > 0),
                         key=lambda i: (-left[i], at_business[(b, i)], (i - day.toordinal()) % WORKERS))
            busy.add(worker)
            left[worker] -= 1
            at_business[(b, worker)] += 1
            result.append((d, b, s, worker))
    assert not any(left), "the schedule must give every worker their days"
    return result


class Command(BaseCommand):
    help = "Rebuild the isolated /org/ demo (DEMO_MODE and SQLite only). Reads DEMO_ORG_* from the environment."

    def handle(self, *args, **options):
        if not getattr(settings, "DEMO_MODE", False):
            raise CommandError("Refused: seed_org_demo runs only with the demo settings (DEMO_MODE).")
        if connection.vendor != "sqlite":
            raise CommandError("Refused: the demo runs on SQLite only.")
        name = os.environ.get("DEMO_ORG_NAME", "").strip()
        login = os.environ.get("DEMO_ORG_LOGIN", "").strip().lower()
        password = os.environ.get("DEMO_ORG_PASSWORD", "")
        finance_login = os.environ.get("DEMO_FINANCE_LOGIN", "").strip().lower()
        finance_password = os.environ.get("DEMO_FINANCE_PASSWORD", "")
        programme_name = os.environ.get("DEMO_PROGRAMME_NAME", "").strip() or DEFAULT_PROGRAMME_NAME
        missing = [v for v, value in (("DEMO_ORG_NAME", name), ("DEMO_ORG_LOGIN", login),
                                      ("DEMO_ORG_PASSWORD", password), ("DEMO_FINANCE_LOGIN", finance_login),
                                      ("DEMO_FINANCE_PASSWORD", finance_password)) if not value]
        if missing:
            raise CommandError(f"Set {', '.join(missing)} first.")
        for variable, value in (("DEMO_ORG_LOGIN", login), ("DEMO_FINANCE_LOGIN", finance_login)):
            if "@" not in value:
                raise CommandError(f"{variable} must be an email address.")
        if login == finance_login:
            raise CommandError("DEMO_ORG_LOGIN and DEMO_FINANCE_LOGIN must be different.")
        for variable, value in (("DEMO_ORG_PASSWORD", password), ("DEMO_FINANCE_PASSWORD", finance_password)):
            if len(value) < PASSWORD_MIN_LENGTH:
                raise CommandError(f"{variable} must have at least {PASSWORD_MIN_LENGTH} characters.")
        app_logins = {}
        for role, phone_var, password_var in APP_LOGINS:
            phone, secret = os.environ.get(phone_var, "").strip(), os.environ.get(password_var, "")
            if not phone or not secret:
                raise CommandError(f"Set {phone_var} and {password_var} first.")
            try:
                from accounts.utils import normalize_phone
                phone = normalize_phone(phone)
            except ValueError:
                raise CommandError(f"{phone_var} must be a Palestinian mobile number, e.g. 0599xxxxxx.")
            if len(secret) < PASSWORD_MIN_LENGTH:
                raise CommandError(f"{password_var} must have at least {PASSWORD_MIN_LENGTH} characters.")
            app_logins[role] = (phone, secret)
        donor_email = os.environ.get("DEMO_DONOR_EMAIL", "").strip().lower()
        from fund.services import normalise_code
        donor_ref = os.environ.get("DEMO_DONOR_REF", "")
        if not donor_email or not donor_ref:
            raise CommandError("Set DEMO_DONOR_EMAIL and DEMO_DONOR_REF first.")
        if "@" not in donor_email:
            raise CommandError("DEMO_DONOR_EMAIL must be an email address.")
        if normalise_code(donor_ref) is None:
            raise CommandError("DEMO_DONOR_REF must look like WTHB-XXXX-XXXX (digits and capital letters except "
                               "I, L, O and U).")
        donor_ref = normalise_code(donor_ref)
        if len({phone for phone, _ in app_logins.values()}) != len(app_logins):
            raise CommandError("DEMO_ADMIN_PHONE, DEMO_BUSINESS_PHONE and DEMO_WORKER_PHONE must be different.")
        if timezone.localdate() <= END:
            raise CommandError("The demo programme ends on 4 Dec 2026; run this after that date.")
        call_command("flush", interactive=False, verbosity=0)
        try:
            with transaction.atomic():
                build(name, login, password, programme_name, finance_login, finance_password, app_logins,
                      donor=(donor_email, donor_ref))
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS(
            "Demo rebuilt: 1 programme, 6 businesses (+4 construction), 24 workers, 113 days, weeks 1-3 paid, week 4 "
            "open. Sign in at /org/login/ with DEMO_ORG_LOGIN (manager) or DEMO_FINANCE_LOGIN (finance); the iPhone "
            "demo build with DEMO_ADMIN_PHONE, DEMO_BUSINESS_PHONE or DEMO_WORKER_PHONE."))


def build(org_name, login, password, programme_name, finance_login, finance_password, app_logins=None, donor=None):
    """Creates the whole demo; returns the programme. Used by the command and its tests. app_logins:
    {"admin" | "business" | "worker": (normalised phone, password)}."""
    from accounts.models import BusinessProfile, Role, User, WorkerProfile
    from accounts.utils import normalize_phone
    from programmes import ledger as L
    from programmes import services
    from programmes.models import InstitutionKind, MemberRole, StatementLine, SupportPayment

    random.seed(20261206)  # the pseudonyms come out the same on every build
    institution = services.create_institution(name=org_name, kind=InstitutionKind.ASSOCIATION, notes="بيانات عرض وهمية")
    programme = services.create_programme(
        institution=institution, name=programme_name, donor="", region="غزة", start_date=START, end_date=END,
        reference_daily_wage=DAILY_WAGE, support_per_day=SUPPORT_PER_DAY, support_cap_per_day=SUPPORT_PER_DAY,
        support_budget=BUDGET, weekly_days_cap_per_business=None,
        share_payment_method="تعويض أسبوعي للمنشأة من قناة المؤسسة", mou_signed=True, data_sharing_signed=False,
        eligibility="LIST")
    manager, _ = services.create_member(institution=institution, name="مدير البرنامج (حساب العرض)", email=login,
                                        role=MemberRole.MANAGER)
    manager.user.set_password(password)
    manager.user.save(update_fields=["password"])
    services.create_member(institution=institution, name="موظف المتابعة والتقييم (مثال)",
                           email="demo-me@wathb.invalid", role=MemberRole.ME)  # unusable password
    finance, _ = services.create_member(institution=institution, name="موظف المالية (مثال)",
                                        email=finance_login, role=MemberRole.FINANCE)
    finance.user.set_password(finance_password)
    finance.user.save(update_fields=["password"])

    businesses = []
    for i, (name, _category) in enumerate(BUSINESSES):
        phone = normalize_phone(BUSINESS_PHONE.format(i + 1))
        user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        profile = BusinessProfile.objects.create(
            user=user, is_test=True, legal_name=name, trade_name=name, location_city="غزة", location_address="غزة",
            contact_name=name, contact_phone=phone, verification_status="APPROVED")
        services.add_business(programme, profile, START)
        businesses.append(profile)
    workers = []
    for i in range(WORKERS):
        user = User.objects.create_user(normalize_phone(WORKER_PHONE.format(i + 1)), None, role=Role.WORKER,
                                        is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        WorkerProfile.objects.create(user=user, is_test=True, full_name=f"عامل تجريبي {i + 1}", location_city="غزة")
        workers.append(user)
    services.import_workers(programme, "phone,ref\n" + "\n".join(
        f"{WORKER_PHONE.format(i + 1)},REF-{i + 1:03d}" for i in range(WORKERS)))

    plan = schedule()
    for n, (day, b, state, w) in enumerate(plan):
        make_day(programme, businesses[b], BUSINESSES[b][1], workers[w], day, state, n)

    for week, paid_on in PAID_ON.items():
        for b, business in enumerate(businesses):
            payment = L.record_payment(programme, WEEKS[week], business.pk, f"TRF-DEMO-{paid_on:%m%d}-{b + 1:02d}",
                                       finance.user)
            SupportPayment.objects.filter(pk=payment.pk).update(recorded_at=at(paid_on, 10))
            StatementLine.objects.filter(pk=payment.line_id).update(frozen_at=at(paid_on, 10))
            if (week, b) not in UNCONFIRMED:
                L.respond_to_payment(payment, business.user, received=True)
                SupportPayment.objects.filter(pk=payment.pk).update(
                    business_responded_at=at(paid_on + datetime.timedelta(days=1), 12))

    # For the admin app: categories and capacities (after joining: no weekly cap, same numbers), and four
    # construction businesses in no programme for the suggestions list.
    for (name, category), business, capacity in zip(BUSINESSES, businesses, CAPACITIES):
        business.category, business.capacity = category, capacity
        business.save(update_fields=["category", "capacity"])
    for i, (name, capacity) in enumerate(CONSTRUCTION):
        phone = normalize_phone(BUSINESS_PHONE.format(len(BUSINESSES) + i + 1))
        user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        BusinessProfile.objects.create(
            user=user, is_test=True, legal_name=name, trade_name=name, location_city="غزة", location_address="غزة",
            contact_name=name, contact_phone=phone, verification_status="APPROVED", category="CONSTRUCTION",
            capacity=capacity)
    admin = None
    if app_logins:
        pending = {w for _, _, s, w in plan if s != ACK}
        settle_app_logins(app_logins, businesses[0], workers[min(set(range(WORKERS)) - pending)])
        admin = User.objects.get(phone=app_logins["admin"][0])
    from fund.demo_seed import seed_fund
    seed_fund(admin, donor)  # «صندوق وَثْب»: campaign, donations, transfer, fund programmes, demo donor
    from reserve import demo as reserve_demo
    # «وَثْب يدفع عنكم» with «مخبز السنابل», under its own institution (no members): the /org/ demo is unchanged.
    reserve_demo.seed(services.create_institution(name="مؤسسة تجريبية (وَثْب يدفع عنكم)", kind=InstitutionKind.ASSOCIATION,
                                                  notes="بيانات عرض وهمية"), businesses[0], admin or manager.user)
    # The sample programme opened from «البداية» (programmes/sample_seed.py): last, so every number above stays.
    from programmes import sample_seed
    sample_seed.seed(admin or manager.user)
    return programme


def settle_app_logins(app_logins, business, worker):
    """The iPhone demo logins: a new admin, and the phone and password of «مخبز السنابل» and of one worker."""
    from accounts.consent import CONSENT_VERSION
    from accounts.models import Role, User
    for role, (phone, password) in app_logins.items():
        user = {"admin": None, "business": business.user, "worker": worker}[role]
        if User.objects.filter(phone=phone).exclude(pk=getattr(user, "pk", None)).exists():
            raise ValueError(f"The DEMO_{role.upper()}_PHONE number is already used by the demo data; choose another.")
        if user is None:
            user = User.objects.create_user(phone, None, role=Role.ADMIN, is_verified=True)
        user.phone = phone
        user.set_password(password)
        user.consent_version = CONSENT_VERSION if role != "admin" else user.consent_version
        user.save(update_fields=["phone", "password", "consent_version"])
        if role == "business":
            business.contact_phone = phone
            business.save(update_fields=["contact_phone"])


def make_day(programme, business, category, worker, day, state, n, wage=DAILY_WAGE, reference=None,
             title=None):
    from assignments.models import Assignment, AssignmentStatus, CompletionRecord
    from disputes.models import Dispute, DisputeCategory, DisputeStatus
    from jobs.models import ApplicationStatus, JobApplication, JobListing
    from wages.models import PaymentDeclaration, WageObligation

    job = JobListing.objects.create(
        business=business, category=category, title=title or f"يوم عمل في {business.legal_name}",
        description="بيانات عرض", location_address="غزة", location_city="غزة", work_date=day,
        start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=wage, wage_basis="PER_DAY", status="FILLED",
        programme=programme, published_at=at(day - datetime.timedelta(days=1), 9))
    application = JobApplication.objects.create(job=job, worker=worker, status=ApplicationStatus.ACCEPTED,
                                                terms_at_apply=job.material_terms_snapshot())
    task = Assignment.objects.create(job=job, worker=worker, application=application,
                                     terms_snapshot=job.material_terms_snapshot(),
                                     accepted_at=at(day - datetime.timedelta(days=1), 12),
                                     status=AssignmentStatus.COMPLETED)
    if state == "NOT_FINISHED":
        task.status = AssignmentStatus.ACCEPTED
        task.save(update_fields=["status"])
        return task
    CompletionRecord.objects.create(assignment=task, submitted_by=worker, status="CONFIRMED", confirmed_at=at(day, 15))
    wage_status, proof, declaration_status = {
        ACK: ("VERIFIED_PAID", "WORKER_ACK", "ACKNOWLEDGED"),
        PHONE: ("VERIFIED_PAID", "ADMIN_PHONE", "VERIFIED"),
        RESOLVED: ("VERIFIED_PAID", "DISPUTE_RESOLVED", "VERIFIED"),
        AWAITING: ("AWAITING_ACK", "", "SUBMITTED"),
        OPEN: ("DISPUTED", "", "DISPUTED"),
    }[state]
    obligation = WageObligation.objects.create(assignment=task, amount=wage, currency="ILS", due_date=day,
                                               status=wage_status, proof_level=proof)
    PaymentDeclaration.objects.create(
        wage_obligation=obligation, declared_amount=wage, currency="ILS", payment_date=day,
        payment_method="JAWWAL_PAY", transaction_reference=reference or f"JP-DEMO-{n:05d}", declared_by=business.user,
        status=declaration_status)
    if state in (OPEN, RESOLVED):
        Dispute.objects.create(
            category=DisputeCategory.PAYMENT_NOT_RECEIVED, assignment=task, wage_obligation=obligation,
            raised_by=worker, description="نص اعتراض تجريبي لا يظهر للمؤسسة",
            status=DisputeStatus.OPEN if state == OPEN else DisputeStatus.RESOLVED,
            resolved_at=at(day + datetime.timedelta(days=2), 13) if state == RESOLVED else None,
            resolution_notes="حُسم لصالح العامل (بيانات عرض)" if state == RESOLVED else "")
    return task
