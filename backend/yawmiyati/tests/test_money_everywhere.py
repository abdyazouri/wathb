"""One money formatter (yawmiyati.money.format_amount) behind every call site. Each site renders positive amounts as
it did before this change (the expected texts below are what the old code printed, recorded before it was
replaced), and negatives with the sign on the whole amount (-4999 → -49.99, never -50.01). The one intended change
in the notifications: an Arabic decimal point («٫») instead of an ASCII «.» between Arabic-Indic digits."""
from django.test import SimpleTestCase

from adminweb import forms as admin_forms
from adminweb import views as admin_views
from fund import services
from fund.web import Fmt as DonorFmt
from observers.views import wage_amount
from programmes import payout
from programmes.views import Fmt as PanelFmt
from yawmiyati.money import ALWAYS, TRIM, format_amount, format_money

# agorot: 6250 (62.50), 6205 (62.05), 123456 (1,234.56), 10000 (100), 1 (0.01), 0
SITES = {
    "payment file (payout.shekels)": (payout.shekels,
                                      ["62.50", "62.05", "1234.56", "100.00", "0.01", "0.00"], "-49.99"),
    "panel (Arabic)": (PanelFmt("ar").money,
                       ["٦٢٫٥٠ ₪", "٦٢٫٠٥ ₪", "١٬٢٣٤٫٥٦ ₪", "١٠٠ ₪", "٠٫٠١ ₪", "٠ ₪"], "-٤٩٫٩٩ ₪"),
    "panel (English)": (PanelFmt("en").money,
                        ["62.50 ₪", "62.05 ₪", "1,234.56 ₪", "100 ₪", "0.01 ₪", "0 ₪"], "-49.99 ₪"),
    "apps (format_money)": (format_money,
                            ["٦٢٫٥٠ ₪", "٦٢٫٠٥ ₪", "١٢٣٤٫٥٦ ₪", "١٠٠ ₪", "٠٫٠١ ₪", "٠ ₪"], "-٤٩٫٩٩ ₪"),
    "fund minor_display": (lambda a: services.minor_display(a, "USD"),
                           ["62.50 USD", "62.05 USD", "1,234.56 USD", "100.00 USD", "0.01 USD", "0.00 USD"],
                           "-49.99 USD"),
    "fund ils_display_en": (services.ils_display_en,
                            ["62.50 ILS", "62.05 ILS", "1,234.56 ILS", "100.00 ILS", "0.01 ILS", "0.00 ILS"],
                            "-49.99 ILS"),
    "donor email (English)": (lambda a: services.money_en(a, "GBP"),
                              ["£62.50", "£62.05", "£1,234.56", "£100.00", "£0.01", "£0.00"], "-£49.99"),
    "donor email (Arabic)": (lambda a: services.money_ar(a, "USD"),
                             ["٦٢٫٥٠ $", "٦٢٫٠٥ $", "١٬٢٣٤٫٥٦ $", "١٠٠٫٠٠ $", "٠٫٠١ $", "٠٫٠٠ $"], "-٤٩٫٩٩ $"),
    "donor pages (Arabic)": (DonorFmt("ar").money,
                             ["٦٢٫٥٠ ₪", "٦٢٫٠٥ ₪", "١٢٣٤٫٥٦ ₪", "١٠٠ ₪", "٠٫٠١ ₪", "٠ ₪"], "-٤٩٫٩٩ ₪"),
    "donor pages (English)": (DonorFmt("en").money,
                              ["₪62.50", "₪62.05", "₪1,234.56", "₪100", "₪0.01", "₪0"], "-₪49.99"),
    "donations import preview": (lambda a: admin_views._amount(a, "EUR"),
                                 ["62.50 EUR", "62.05 EUR", "1,234.56 EUR", "100.00 EUR", "0.01 EUR", "0.00 EUR"],
                                 "-49.99 EUR"),
    "panel form fields": (admin_forms.agorot_to_shekels,
                          ["62.5", "62.05", "1234.56", "100", "0.01", "0"], "-49.99"),
    "observer dashboard": (lambda a: wage_amount(a, "ILS"),
                           ["62.50 ₪", "62.05 ₪", "1234.56 ₪", "100 ₪", "0.01 ₪", "0 ₪"], "-49.99 ₪"),
    "notifications (fund week, support payment)": (lambda a: format_amount(a, arabic=True),
                                                   ["٦٢٫٥٠", "٦٢٫٠٥", "١٢٣٤٫٥٦", "١٠٠", "٠٫٠١", "٠"], "-٤٩٫٩٩"),
}
AMOUNTS = [6250, 6205, 123456, 10000, 1, 0]


class EveryCallSiteTests(SimpleTestCase):
    def test_positive_amounts_as_before(self):
        for site, (fn, expected, _) in SITES.items():
            self.assertEqual([fn(a) for a in AMOUNTS], expected, site)

    def test_negatives_with_the_sign_on_the_whole_amount(self):
        for site, (fn, _, negative) in SITES.items():
            self.assertEqual(fn(-4999), negative, site)

    def test_currencies_without_minor_units(self):
        self.assertEqual(services.minor_display(250000, "JPY"), "250,000 JPY")
        self.assertEqual(services.money_en(2500, "JPY"), "¥2,500")
        self.assertEqual(services.money_ar(2500, "JPY"), "٢٬٥٠٠ ¥")
        self.assertEqual(services.money_en(-2500, "JPY"), "-¥2,500")


class SharedFormatterTests(SimpleTestCase):
    def test_the_options(self):
        self.assertEqual(format_amount(-1), "-0.01")
        self.assertEqual(format_amount(-10000, decimals=ALWAYS), "-100.00")
        self.assertEqual(format_amount(6250, decimals=TRIM), "62.5")
        self.assertEqual(format_amount(123456, "₪", grouping=True, arabic=True), "١٬٢٣٤٫٥٦ ₪")
        self.assertEqual(format_amount(-123456, "$", before=True, grouping=True), "-$1,234.56")
        self.assertEqual(format_amount(5, places=0), "5")
