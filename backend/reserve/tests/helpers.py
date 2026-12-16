"""Shared fixtures for the reserved wage balance tests: a programme with a reference wage of 50 ₪ and support of
20 ₪ a day (business share 30 ₪), businesses of capacity 2, and the setting on."""
import datetime

from django.utils import timezone

from accounts.models import Role, User
from programmes import services as programme_services
from programmes.models import Institution, InstitutionKind
from programmes.tests.helpers import make_business, make_programme, make_worker

DAY = datetime.timedelta(days=1)
WAGE, SUPPORT = 5_000, 2_000
SHARE_PER_DAY = WAGE - SUPPORT


class Fixture:
    phone = 0

    def make_admin(self):
        return User.objects.create_user("+970599390001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)

    def business(self, name="منشأة", capacity=2, category="FOOD"):
        Fixture.phone += 1
        user, b = make_business(f"+97059938{Fixture.phone:04d}", name=name)
        b.capacity, b.category = capacity, category
        b.support_wallet, b.support_wallet_provider = f"0599{Fixture.phone:06d}", "JAWWAL_PAY"
        b.save(update_fields=["capacity", "category", "support_wallet", "support_wallet_provider"])
        return b

    def worker(self, name="عامل"):
        Fixture.phone += 1
        return make_worker(f"+97059937{Fixture.phone:04d}", name=name)

    def programme(self, start, weeks=4, fund=False, **extra):
        fields = dict(start=start, weeks=weeks, reference_daily_wage=WAGE, support_per_day=SUPPORT,
                      support_cap_per_day=SUPPORT, category="FOOD", operating_days_per_week=6)
        if fund:
            institution = Institution.objects.filter(kind=InstitutionKind.WATHB_FUND).first() or \
                Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
            fields.update(funding_path="FUND", institution=institution)
        else:
            fields.update(payer="WATHB")
        fields.update(extra)
        return make_programme(**fields)

    def join(self, programme, business, joined_on=None):
        return programme_services.add_business(programme, business, joined_on or programme.start_date)


def now():
    return timezone.now()
