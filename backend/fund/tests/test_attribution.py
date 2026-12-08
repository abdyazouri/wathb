"""Attribution: FIFO per category, the parts add up, several categories, a donation used across weeks."""
import datetime
from fractions import Fraction

from django.test import SimpleTestCase

from fund.attribution import Credit, Payment, attribute

D = datetime.date
T = datetime.datetime


def credit(i, amount, category="CONSTRUCTION", received=D(2026, 12, 1), day=1):
    return Credit(i, category, amount, received, T(2026, 11, day, 9, tzinfo=datetime.timezone.utc))


def pay(i, amount, category="CONSTRUCTION", rate=2000, week=D(2026, 11, 28), when=1, programme=10, business=100):
    return Payment(i, category, amount, rate, T(2026, 12, when, 12, tzinfo=datetime.timezone.utc), week, programme,
                   business)


class AttributionTests(SimpleTestCase):
    def test_first_in_first_out_and_the_parts_add_up(self):
        credits = [credit(2, 10_000, day=5), credit(1, 10_000, day=3), credit(3, 10_000, received=D(2026, 12, 2))]
        payments = [pay(1, 7_000, when=4), pay(2, 6_000, when=5, business=101)]
        uses, unattributed = attribute(credits, payments)
        self.assertEqual((uses[1].used, uses[2].used, uses[3].used), (10_000, 3_000, 0))  # oldest donated first
        self.assertEqual(sum(u.used for u in uses.values()), 13_000)
        self.assertEqual(unattributed, {})
        self.assertTrue(uses[1].fully_used)
        self.assertEqual(uses[1].business_ids, [100, 101])
        self.assertEqual(uses[1].days, Fraction(10_000, 2000))
        self.assertEqual(uses[2].days_funded, 1.5)

    def test_transfer_date_comes_before_donation_date(self):
        uses, _ = attribute([credit(1, 5_000, received=D(2026, 12, 9), day=1), credit(2, 5_000, day=20)],
                            [pay(1, 5_000)])
        self.assertEqual((uses[1].used, uses[2].used), (0, 5_000))

    def test_several_categories_never_mix(self):
        credits = [credit(1, 8_000), credit(2, 8_000, category="CLEANING")]
        payments = [pay(1, 3_000), pay(2, 2_500, category="CLEANING", rate=2500), pay(3, 1_000, category="FOOD")]
        uses, unattributed = attribute(credits, payments)
        self.assertEqual((uses[1].used, uses[2].used), (3_000, 2_500))
        self.assertEqual(uses[2].days_funded, 1.0)
        self.assertEqual(unattributed, {"FOOD": 1_000})  # no FOOD credits: reported, never dropped
        for category, paid in (("CONSTRUCTION", 3_000), ("CLEANING", 2_500), ("FOOD", 1_000)):
            used = sum(u.used for u in uses.values() if u.category == category)
            self.assertEqual(used + unattributed.get(category, 0), paid)

    def test_a_donation_used_across_weeks_and_programmes(self):
        payments = [pay(1, 4_000, week=D(2026, 11, 28), when=1),
                    pay(2, 3_000, week=D(2026, 12, 5), when=8, programme=11, rate=3000, business=102)]
        uses, _ = attribute([credit(1, 9_000)], payments)
        u = uses[1]
        self.assertEqual((u.used, u.days_funded, u.fully_used), (7_000, 3.0, False))
        self.assertEqual(u.weeks, [D(2026, 11, 28), D(2026, 12, 5)])
        self.assertEqual((u.programme_ids, u.business_ids), ([10, 11], [100, 102]))

    def test_sums_add_up_on_a_larger_case(self):
        credits = [credit(i, 1_000 + 137 * i, day=1 + i % 25) for i in range(1, 40)]
        payments = [pay(i, 900 + 71 * i, when=1 + i % 9, rate=2000 + i) for i in range(1, 30)]
        uses, unattributed = attribute(credits, payments)
        self.assertEqual(sum(u.used for u in uses.values()) + sum(unattributed.values()),
                         sum(p.amount for p in payments))
        self.assertTrue(all(0 <= u.used <= u.credited for u in uses.values()))
