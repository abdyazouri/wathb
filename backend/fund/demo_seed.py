"""Demo data of the Wathb Fund (seed_org_demo, demo service only): «صندوق وَثْب», one LIVE campaign, 20 donations in
USD, GBP, EUR and AUD (most for «بناء وترميم», some without a category), one transfer batch covering the first 16, and
two construction FUND programmes with their own test businesses: the first's quorum (960 ₪) fits the construction
pool (about 3,770 ₪), the second's (4,320 ₪) does not, so the first weekly check activates one and the other waits.
Donors are fictional (example.com); amounts are fixed, so the demo shows the same numbers on every build."""
import datetime

from django.utils import timezone

from fund import chuffed, services
from fund.models import Campaign, CampaignKind, CampaignStatus, DonationSource

RATES_TO_USD = {"USD": 1.0, "GBP": 1.27, "EUR": 1.08, "AUD": 0.66}
DONATIONS = [  # (first name, amount in minor units, currency, category)
    ("Amira", 5000, "USD", "CONSTRUCTION"), ("Ben", 2500, "GBP", "CONSTRUCTION"), ("Chloe", 10000, "EUR", "CONSTRUCTION"),
    ("Daniel", 7500, "AUD", ""), ("Elif", 3000, "USD", "CONSTRUCTION"), ("Farah", 15000, "GBP", "CONSTRUCTION"),
    ("George", 2000, "EUR", "AGRICULTURE"), ("Hana", 25000, "USD", "CONSTRUCTION"), ("Isaac", 5000, "AUD", "CONSTRUCTION"),
    ("Jana", 1000, "GBP", ""), ("Karim", 12000, "USD", "CONSTRUCTION"), ("Lena", 4000, "EUR", "CONSTRUCTION"),
    ("Malik", 20000, "AUD", "CONSTRUCTION"), ("Nora", 6000, "USD", "AGRICULTURE"), ("Omar", 3500, "GBP", "CONSTRUCTION"),
    ("Priya", 8000, "EUR", ""), ("Quinn", 4500, "USD", "CONSTRUCTION"), ("Rania", 10000, "AUD", "CONSTRUCTION"),
    ("Sami", 2500, "EUR", ""), ("Tala", 30000, "USD", "CONSTRUCTION"),
]
TRANSFERRED = 16
ILS_PER_USD = 3.65
FUND_PROGRAMMES = [  # (name, category, start, support per day in agorot, [(business, capacity)])
    # From 14 Nov: full past weeks (14 and 21 Nov) to check and simulate on the demo.
    ("صندوق وَثْب: ترميم البيوت", "CONSTRUCTION", datetime.date(2026, 11, 14), 2000,
     [("ورشة النخيل للبناء", 3), ("مقاولات الزيتونة", 5)]),
    ("صندوق وَثْب: إعمار الورش", "CONSTRUCTION", datetime.date(2026, 11, 28), 4000,
     [("ورشة الصخر", 8), ("بناء المستقبل", 10)]),
    # An empty pool of its own (quorum 120 ₪) and past weeks no check has used: a new donation for «تنظيف» can be
    # followed from Chuffed to wages in minutes.
    ("صندوق وَثْب: نظافة الأسواق", "CLEANING", datetime.date(2026, 11, 14), 2000, [("مغسلة الأمانة", 1)]),
]
DONOR_PAID_WEEK = datetime.date(2026, 11, 28)
FUND_BUSINESS_PHONE = "05900400{:02d}"
FIRST_FUND_BUSINESS = 11  # after the six programme and four construction businesses of seed_org_demo


def seed_fund(admin=None, donor=None):
    """donor: (email, reference code) of the demo donor (with admin, who records the week's payment)."""
    from programmes.models import InstitutionKind
    from programmes.services import create_institution
    fund = create_institution(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND, notes="بيانات عرض وهمية")
    campaign = Campaign.objects.create(
        fund=fund, title_ar="ادعم يوم عمل في غزة", title_en="Back a day of work in Gaza", kind=CampaignKind.PILOT,
        status=CampaignStatus.LIVE, currency="USD", display_target=2_000_000, chuffed_campaign_id="demo-campaign",
        start_date=datetime.date(2026, 11, 1))
    services.fund_settings()
    donations = []
    start = timezone.make_aware(datetime.datetime(2026, 11, 3, 9, 0))
    donor_donations = []
    if donor:  # the demo donor's two gifts: the first to reach the construction pool, and one without a category
        email, _ = donor
        for i, (amount, currency, category) in enumerate(((10000, "USD", "CONSTRUCTION"), (5000, "GBP", ""))):
            parsed = chuffed.Parsed(
                donation_id=f"demo-donor-{i + 1}", campaign_id="demo-campaign", amount=amount, currency=currency,
                converted_amount=round(amount * RATES_TO_USD[currency]),
                donated_at=start - datetime.timedelta(days=2 - i), email=email, first_name="Demo", category=category)
            donor_donations.append(chuffed.record(parsed, campaign, DonationSource.DEMO)[0])
        donations.extend(donor_donations)
    for i, (name, amount, currency, category) in enumerate(DONATIONS):
        parsed = chuffed.Parsed(
            donation_id=f"demo-seed-{i + 1:03d}", campaign_id="demo-campaign", amount=amount, currency=currency,
            converted_amount=round(amount * RATES_TO_USD[currency]), donated_at=start + datetime.timedelta(days=i, hours=i),
            email=f"{name.lower()}@example.com", first_name=name, category=category)
        donations.append(chuffed.record(parsed, campaign, DonationSource.DEMO)[0])
    covered = donations[:TRANSFERRED + len(donor_donations)]
    ils = round(sum(d.converted_amount for d in covered) * ILS_PER_USD)  # agorot (USD cents × rate)
    services.record_transfer(datetime.date(2026, 12, 3), ils, "BOP-DEMO-0001", covered)
    programmes = seed_fund_programmes(fund)
    if donor and admin:
        seed_donor(donor, donor_donations[0], programmes[0], admin)
    return campaign


def seed_donor(donor, donation, programme, admin):
    """The demo donor signs in with DEMO_DONOR_REF (set on their first donation; never emailed or printed). The
    construction programme's 28 Nov week is activated and worked, and its two days are paid day by day, which (first
    in, first out) uses part of that donation."""
    from fund import weekly
    from fund.models import CheckTrigger, OutboxEmail
    from programmes.management.commands.seed_org_demo import ACK, make_day
    _, code = donor
    OutboxEmail.objects.filter(donation=donation).delete()  # its random code is replaced below
    donation.reference_hash = services.reference_hash(code)
    donation.reference_last4 = services.normalise_code(code)[-4:]
    donation.save(update_fields=["reference_hash", "reference_last4"])
    weekly.run_check(DONOR_PAID_WEEK, CheckTrigger.DEMO)
    membership = programme.memberships.select_related("business").order_by("business__legal_name").first()
    business = membership.business
    from accounts.models import User
    workers = list(User.objects.filter(role="WORKER", worker_profile__is_test=True).order_by("phone")[:3])
    n = 0
    for day in (DONOR_PAID_WEEK + datetime.timedelta(days=3), DONOR_PAID_WEEK + datetime.timedelta(days=4)):
        for worker in workers:  # Tuesday 1 and Wednesday 2 December: after the Mayasem programme's last days
            make_day(programme, business, "CONSTRUCTION", worker, day, ACK, n, wage=programme.reference_daily_wage,
                     reference=f"JP-FUND-DEMO-{n:03d}", title="يوم عمل مدعوم (عرض)")
            n += 1
    from fund import daily
    for i, day in enumerate((DONOR_PAID_WEEK + datetime.timedelta(days=3), DONOR_PAID_WEEK + datetime.timedelta(days=4))):
        daily.record_payment(programme, business, day, f"FUND-DEMO-{i + 1:04d}", admin)  # paid day by day


def seed_fund_programmes(fund):
    from accounts.models import BusinessProfile, Role, User
    from accounts.utils import normalize_phone
    from programmes import services as programme_services
    from programmes.models import FundingPath
    end = datetime.date(2027, 1, 29)  # Saturdays to Fridays; past weeks too
    n = FIRST_FUND_BUSINESS
    created = []
    for name, category, start, support, businesses in FUND_PROGRAMMES:
        programme = programme_services.create_programme(
            institution=fund, name=name, funding_path=FundingPath.FUND, category=category, region="غزة",
            start_date=start, end_date=end, reference_daily_wage=5000, support_per_day=support,
            support_cap_per_day=support, support_budget=5_000_000, operating_days_per_week=6,
            share_payment_method="يدفع صندوق وَثْب حصة الدعم لكل منشأة أسبوعيًا من حساب الحملات المخصص، "
                                 "بعد كشف الأيام الموثّقة.")
        for business_name, capacity in businesses:
            phone = normalize_phone(FUND_BUSINESS_PHONE.format(n))
            n += 1
            user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            profile = BusinessProfile.objects.create(
                user=user, is_test=True, legal_name=business_name, trade_name=business_name, location_city="غزة",
                location_address="غزة", contact_name=business_name, contact_phone=phone,
                verification_status="APPROVED", category=category, capacity=capacity)
            programme_services.add_business(programme, profile, start)
        created.append(programme)
    return created
