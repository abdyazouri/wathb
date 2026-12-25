import hashlib
import hmac
import re
import unicodedata

_MOBILE_NINE = ("59", "56")  # 9-digit form (after stripping leading 0 from local)


DASHES = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212"


def tidy_phone(raw):
    """A number as people write it, made plain: spaces and dashes dropped, Arabic-Indic (٠١٢…) and Persian (۰۱۲…)
    digits read as 0-9, and invisible direction marks (spreadsheets add them around numbers in Arabic text)
    dropped. Nothing else changes: whether the result is a Palestinian mobile is still normalize_phone's call."""
    out = []
    for ch in str(raw or ""):
        if ch.isspace() or ch in DASHES or unicodedata.category(ch) == "Cf":
            continue
        out.append(str(unicodedata.decimal(ch, ch)))
    return "".join(out)


def latin_digits(text):
    """Every decimal digit (Arabic-Indic ٠١٢…, Persian ۰۱۲…, any other) read as 0-9, as tidy_phone does; nothing else
    changes."""
    return "".join(str(unicodedata.decimal(ch, ch)) for ch in text)


ARABIC_INDIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def password_forms(raw):
    """The forms of a password to check, in order and each once: its digits as 0-9 (how passwords are saved now),
    as typed, then with Arabic-Indic digits (a password saved before may hold either)."""
    latin = latin_digits(raw)
    forms = [latin]
    for form in (raw, latin.translate(ARABIC_INDIC)):
        if form not in forms:
            forms.append(form)
    return forms


def normalize_phone(raw: str) -> str:
    """
    Normalize a Palestinian mobile number to E.164 (+970XXXXXXXXX).

    Accepted input formats:
      0599xxxxxx   — local with leading zero
      +970599xxxxxx — E.164 with Gaza code
      00970599xxxxxx — ITU-T 00 prefix
      +972599xxxxxx  — Israeli SIM, same physical network

    Written as people write them first (tidy_phone): Arabic-Indic digits, spaces and dashes are fine.
    Raises ValueError for invalid or non-Palestinian-mobile numbers.
    """
    s = tidy_phone(raw)

    if s.startswith("+972"):
        nine = s[4:]
    elif s.startswith("+970"):
        nine = s[4:]
    elif s.startswith("00970"):
        nine = s[5:]
    elif s.startswith("0"):
        nine = s[1:]
    else:
        raise ValueError("رقم الهاتف غير صالح.")

    if not re.fullmatch(r"\d{9}", nine):
        raise ValueError("رقم الهاتف يجب أن يتكون من 10 أرقام بعد صفر البداية.")

    if not any(nine.startswith(p) for p in _MOBILE_NINE):
        raise ValueError("يُقبل فقط أرقام الهاتف المحمول الفلسطيني (059، 056).")

    return "+970" + nine


def normalize_national_id(raw: str) -> str:
    """Strip whitespace/dashes and validate a 9-digit Palestinian national ID."""
    cleaned = re.sub(r"[\s\-]", "", raw.strip())
    if not re.fullmatch(r"\d{9}", cleaned):
        raise ValueError("رقم الهوية يجب أن يتكون من 9 أرقام.")
    return cleaned


def hash_national_id(raw: str) -> str:
    """Return HMAC-SHA256 hex digest of the normalized national ID."""
    from django.conf import settings
    key = getattr(settings, "NATIONAL_ID_HMAC_KEY", "")
    if not key:
        raise ValueError("NATIONAL_ID_HMAC_KEY غير مضبوط.")
    normalized = normalize_national_id(raw)
    return hmac.new(key.encode(), normalized.encode(), hashlib.sha256).hexdigest()
