"""The support side in the books: a fund week owes the support share of the wages Wathb paid from the reserved
balance (settlement), and each one sent is one worker-day a donation funded (the donor portal); a «وَثْب يدفع عنكم»
programme counts the support sent as paid and what its reserved weeks still need as committed, so it never links or
returns money a reserved week needs, and «رصيد البرنامج» shows it (disputed days included)."""
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from fund import attribution, chuffed, daily, services
from programmes import wathb
from reserve import support
from reserve.models import PayoutStatus, ReserveWeek, WagePayout
from reserve.tests.helpers import DAY, SUPPORT, PastWeekFixture
from reserve.tests.test_weeks import ON


def send(admin, payout, reference):
    api = APIClient()
    api.force_authenticate(admin)
    return api.post(f"/api/v1/admin/reserve/payouts/{payout.pk}/sent/", {"reference": reference}, format="json")


@ON
class FundTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(fund=True)

    def test_the_week_owes_the_payouts_support_and_donors_see_the_days(self):
        from fund.models import Campaign
        parsed = chuffed.Parsed(donation_id="d-1", campaign_id="", amount=10_000, currency="USD",
                                converted_amount=10_000, donated_at=timezone.now(), email="a@example.com",
                                first_name="A", category="FOOD")
        campaign = Campaign.objects.create(fund=self.p.institution, title_ar="ح", title_en="C", status="LIVE")
        donation = chuffed.record(parsed, campaign, "CSV")[0]
        services.record_transfer(self.start - 5 * DAY, 50_000, "B", [donation])
        _create_wage_obligation(self.assignment())
        payout = WagePayout.objects.get()
        self.assertEqual(daily.week_due(self.p, self.start), SUPPORT)  # queued: already owed
        self.assertEqual(daily.totals(self.p), {"due": SUPPORT, "paid": 0})
        self.assertNotIn(donation.pk, {k for k, v in attribution.load()[0].items() if v.used})
        send(self.admin, payout, "JP-1")
        self.assertEqual(daily.totals(self.p), {"due": SUPPORT, "paid": SUPPORT})
        use = attribution.load()[0][donation.pk]
        self.assertEqual((use.used, use.days_funded, use.business_ids), (SUPPORT, 1.0, [self.members[0].pk]))


@ON
class WathbTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup(money=200_000)

    def test_paid_and_committed_include_the_reserved_weeks(self):
        reserved = self.week.support_reserved
        self.assertEqual(wathb.committed(self.p), reserved)  # the running week's unused support
        self.assertEqual(wathb.returnable(self.p), 200_000 - reserved)
        _create_wage_obligation(self.assignment())
        payout = WagePayout.objects.get()
        self.assertEqual(wathb.committed(self.p), reserved)  # moved from unused to queued: the same
        send(self.admin, payout, "JP-2")
        self.assertEqual(wathb.money(self.p)["paid"], SUPPORT)
        self.assertEqual(wathb.committed(self.p), reserved)  # now paid
        balance = wathb.balance(self.p)
        self.assertEqual((balance["held"], balance["reserved_weeks"]), (200_000 - SUPPORT, reserved - SUPPORT))

    def test_disputed_days_show_as_held_for_disputes(self):
        _create_wage_obligation(self.assignment())
        WagePayout.objects.update(status=PayoutStatus.HELD)
        self.assertEqual(wathb.balance(self.p)["held_for_disputes"], SUPPORT)

    def test_nothing_links_beyond_what_reserved_weeks_leave(self):
        ReserveWeek.objects.filter(pk=self.week.pk).update(support_reserved=200_000)  # the whole money
        outsider = self.business("خارج الأسبوع")
        self.join(self.p, outsider)
        later = self.start + 14 * DAY
        later += DAY if later.weekday() == 4 else 0 * DAY
        self.assertIsNone(self.job(outsider, later).programme)
        self.assertEqual(wathb.returnable(self.p), 0)
        self.assertEqual(support.wathb_committed(self.p), 200_000)


@ON
class BalancePageTests(PastWeekFixture, TestCase):
    def test_the_institution_sees_what_reserved_weeks_hold(self):
        self.past_setup(money=200_000)
        from programmes.wathb_api import balance_json
        self.assertEqual(balance_json(self.p)["reserved_weeks"]["amount"], self.week.support_reserved)
