"""Demo data of the Wathb Fund (seed_org_demo, demo service only): «صندوق وَثْب», one LIVE campaign, 20 donations in
USD, GBP, EUR and AUD (most for «بناء وترميم», some without a category) and one transfer batch covering the first 16.
Donors are fictional (example.com); amounts are fixed, so the demo shows the same numbers on every build."""
import datetime

from django.utils import timezone

from fund import chuffed, services
from fund.models import Campaign, CampaignKind, CampaignStatus, DonationSource

RATES_TO_USD = {"USD": 1.0, "GBP": 1.27, "EUR": 1.08, "AUD": 0.66}
DONATIONS = [  # (first name, amount in minor units, currency, category)
    ("Amira", 5000, "USD", "CONSTRUCTION"), ("Ben", 2500, "GBP", "CONSTRUCTION"), ("Chloe", 10000, "EUR", "CONSTRUCTION"),
    ("Daniel", 7500, "AUD", ""), ("Elif", 3000, "USD", "CONSTRUCTION"), ("Farah", 15000, "GBP", "CONSTRUCTION"),
    ("George", 2000, "EUR", "CLEANING"), ("Hana", 25000, "USD", "CONSTRUCTION"), ("Isaac", 5000, "AUD", "CONSTRUCTION"),
    ("Jana", 1000, "GBP", ""), ("Karim", 12000, "USD", "CONSTRUCTION"), ("Lena", 4000, "EUR", "CONSTRUCTION"),
    ("Malik", 20000, "AUD", "CONSTRUCTION"), ("Nora", 6000, "USD", "AGRICULTURE"), ("Omar", 3500, "GBP", "CONSTRUCTION"),
    ("Priya", 8000, "EUR", ""), ("Quinn", 4500, "USD", "CONSTRUCTION"), ("Rania", 10000, "AUD", "CONSTRUCTION"),
    ("Sami", 2500, "EUR", ""), ("Tala", 30000, "USD", "CONSTRUCTION"),
]
TRANSFERRED = 16
ILS_PER_USD = 3.65


def seed_fund():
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
    for i, (name, amount, currency, category) in enumerate(DONATIONS):
        parsed = chuffed.Parsed(
            donation_id=f"demo-seed-{i + 1:03d}", campaign_id="demo-campaign", amount=amount, currency=currency,
            converted_amount=round(amount * RATES_TO_USD[currency]), donated_at=start + datetime.timedelta(days=i, hours=i),
            email=f"{name.lower()}@example.com", first_name=name, category=category)
        donations.append(chuffed.record(parsed, campaign, DonationSource.DEMO)[0])
    covered = donations[:TRANSFERRED]
    ils = round(sum(d.converted_amount for d in covered) * ILS_PER_USD)  # agorot (USD cents × rate)
    services.record_transfer(datetime.date(2026, 12, 3), ils, "BOP-DEMO-0001", covered)
    return campaign
