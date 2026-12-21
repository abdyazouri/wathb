"""Form helpers for the admin web panel's create and edit pages.

- Money is entered and shown in shekels, never agorot: «62.5» is 6250 agorot exactly (Decimal, at most two decimals,
  Arabic-Indic digits and «٫» accepted; a comma is refused, never guessed), and 6250 shows as «62.5» again, so a
  form reopened shows the number typed.
- A stale form changes nothing: the page carries a fingerprint of the record as it was shown (version), and a post
  whose fingerprint no longer matches is refused with the record shown again as it is now.
- Errors are one message per field: FieldErrors collects them, and the page shows each next to its field while
  keeping what was typed.
"""
import datetime
import hashlib
import json
import re
import unicodedata
from decimal import Decimal


AMOUNT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,2})?")  # up to 999,999,999.99 ₪; no sign, exponent or separators


def _ascii(raw):
    return "".join(str(unicodedata.decimal(ch, ch)) for ch in str(raw or "").strip()).replace("٫", ".")


def shekels_to_agorot(raw):
    """«62.5» → 6250; None when empty; raises ValueError when it is not an amount of at most two decimals ≥ 0."""
    text = _ascii(raw).replace(" ", "")
    if not text:
        return None
    if not AMOUNT.fullmatch(text):  # «1,250» is refused rather than guessed
        raise ValueError("amount")
    return int(Decimal(text) * 100)


def agorot_to_shekels(agorot):
    """6250 → «62.5», 6205 → «62.05», 6200 → «62»; «» for None."""
    if agorot is None:
        return ""
    major, minor = divmod(int(agorot), 100)
    return str(major) if minor == 0 else f"{major}.{minor:02d}".rstrip("0")


def whole_number(raw, low=None, high=None):
    """«7» → 7; None when empty; raises ValueError outside [low, high] or when not a whole number."""
    text = _ascii(raw).replace(" ", "")
    if not text:
        return None
    if not text.isdigit():
        raise ValueError("number")
    n = int(text)
    if (low is not None and n < low) or (high is not None and n > high):
        raise ValueError("range")
    return n


def date_value(raw):
    text = _ascii(raw)
    return datetime.date.fromisoformat(text) if text else None


def version(values):
    """A fingerprint of what a form was opened on."""
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()[:20]


class FieldErrors(dict):
    def add(self, field, message):
        self.setdefault(field, message)  # one message per field: the first
