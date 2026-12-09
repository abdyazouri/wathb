"""Every SMS template fits one Arabic SMS (70 characters or fewer) with the longest realistic values."""
import datetime

from django.test import SimpleTestCase

from sms import texts


class TextLengthTests(SimpleTestCase):
    def test_every_template_fits_one_arabic_sms(self):
        year = [datetime.date(2026, 1, 1) + datetime.timedelta(days=n) for n in range(365)]
        rendered = {"TEST": [texts.TEST],
                    "wage_worker": [texts.wage_worker(d) for d in year],
                    "wage_business": [texts.wage_business(d) for d in year]}
        for name, bodies in rendered.items():
            longest = max(bodies, key=len)
            self.assertLessEqual(len(longest), texts.ONE_SEGMENT, f"{name}: {len(longest)} «{longest}»")

    def test_no_names_or_amounts_on_the_lock_screen(self):
        for body in (texts.wage_worker(datetime.date(2026, 12, 28)), texts.wage_business(datetime.date(2026, 12, 28))):
            self.assertTrue(body.startswith("وَثْب: "))
            self.assertNotIn("₪", body)
