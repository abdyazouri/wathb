"""Every CSV the server writes goes through write(), so it is safe and readable when opened in Excel.

- A text cell that starts with =, +, -, @, a tab or a carriage return gets a leading ' (business and programme names,
  notes and anything else people typed), so Excel never runs it as a formula.
- Wallet numbers and transaction references made only of digits (with an optional leading +) are written as
  ="0599123456" in the columns named in AS_TEXT: Excel shows and copies them exactly, without dropping the leading
  zero or switching to scientific notation. The formula holds nothing but those digits.
- Numbers (counts, ids) are written as they are.
"""
import csv
import re

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")
DIGITS = re.compile(r"\+?[0-9]+")
AS_TEXT = frozenset({"wallet", "reference"})


def text(value):
    if isinstance(value, str) and value.startswith(FORMULA_START):
        return "'" + value
    return value


def digits_as_text(value):
    if isinstance(value, str) and DIGITS.fullmatch(value):
        return f'="{value}"'
    return text(value)


def write(out, header, rows, as_text=AS_TEXT):
    """Header and rows to the file-like out; the cells of the columns named in as_text keep their digits."""
    writer = csv.writer(out)
    writer.writerow([text(h) for h in header])
    keep = [name in as_text for name in header]
    for row in rows:
        writer.writerow([digits_as_text(v) if i < len(keep) and keep[i] else text(v) for i, v in enumerate(row)])
