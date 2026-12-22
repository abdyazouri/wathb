"""Negative amounts in the two shared money formatters, and the payment file. Splitting a signed number of agorot
with // and % gives -50.01 for -4999 agorot (-4999 // 100 is -50, -4999 % 100 is 1); the sign now goes on the
whole amount. The payment file is what someone transfers money from: its amounts are this formatter's, and a line
with nothing due (zero or below) never reaches it."""
import csv
import datetime
import io
from unittest import mock

from django.test import SimpleTestCase, TestCase

from programmes import ledger as L
from programmes import payout
from programmes.tests.helpers import make_programme
from programmes.views import Fmt
from yawmiyati import csv_safe

CASES = [  # agorot, the payment file's text, the panel in English, the panel in Arabic
    (-4999, "-49.99", "-49.99 ₪", "-٤٩٫٩٩ ₪"),
    (-1, "-0.01", "-0.01 ₪", "-٠٫٠١ ₪"),
    (-10000, "-100.00", "-100 ₪", "-١٠٠ ₪"),
    (0, "0.00", "0 ₪", "٠ ₪"),
    (1, "0.01", "0.01 ₪", "٠٫٠١ ₪"),
    (4999, "49.99", "49.99 ₪", "٤٩٫٩٩ ₪"),
    (6250, "62.50", "62.50 ₪", "٦٢٫٥٠ ₪"),
    (10000, "100.00", "100 ₪", "١٠٠ ₪"),
    (123456, "1234.56", "1,234.56 ₪", "١٬٢٣٤٫٥٦ ₪"),
]


class FormatterTests(SimpleTestCase):
    def test_the_payment_file_formatter(self):
        for agorot, text, _, _ in CASES:
            self.assertEqual(payout.shekels(agorot), text, agorot)

    def test_the_panel_formatter_in_both_languages(self):
        for agorot, _, en, ar in CASES:
            self.assertEqual(Fmt("en").money(agorot), en, agorot)
            self.assertEqual(Fmt("ar").money(agorot), ar, agorot)


def line(programme, business_id, amount_due):
    return L.Line(programme.pk, programme.start_date, business_id, f"منشأة {business_id}", 0, 0, 0, 0, 0, 0,
                  programme.support_rate, amount_due)


class PaymentFileTests(TestCase):
    def test_the_file_amounts_and_no_line_with_nothing_due(self):
        programme = make_programme()
        week = programme.start_date
        lines = [line(programme, n, agorot) for n, (agorot, *_) in enumerate(CASES, start=1)]
        fake = mock.Mock(week_lines=lambda w: lines)
        with mock.patch.object(L, "Ledger", return_value=fake):
            rows = payout.statement_rows(programme, week)
        out = io.StringIO()
        csv_safe.write(out, payout.STATEMENT_HEADER, rows)
        written = list(csv.DictReader(io.StringIO(out.getvalue())))
        expected = [(f"منشأة {n}", text) for n, (agorot, text, *_) in enumerate(CASES, start=1) if agorot > 0]
        self.assertEqual([(r["business"], r["amount_ils"]) for r in written], expected)
        self.assertEqual([r["amount_ils"] for r in written], ["0.01", "49.99", "62.50", "100.00", "1234.56"])
        self.assertEqual(written[0]["week_end"], (week + datetime.timedelta(days=6)).isoformat())
