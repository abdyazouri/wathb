"""Shared money formatting for user-facing *_display fields.

Display only: raw agorot fields, money calculations and CSV/report exports
must keep using the integer minor-unit values.
"""

_ARABIC_INDIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_ARABIC_DECIMAL_SEPARATOR = "٫"
SHEKEL_SIGN = "₪"


def to_arabic_indic(text):
    return str(text).translate(_ARABIC_INDIC_DIGITS)


def format_money(minor_units):
    """Agorot → "٢٥٠ ₪" or "٢٥٫٥٠ ₪". Exact integer math, never rounds."""
    minor_units = int(minor_units)
    sign = "-" if minor_units < 0 else ""
    major, agorot = divmod(abs(minor_units), 100)
    number = str(major) if agorot == 0 else f"{major}{_ARABIC_DECIMAL_SEPARATOR}{agorot:02d}"
    return f"{sign}{to_arabic_indic(number)} {SHEKEL_SIGN}"


def workers_count(n):
    """A worker count with Arabic number agreement: «عامل واحد», «عاملَين», «٣ عمال» … «١٠ عمال», «١١ عاملًا» and up."""
    n = int(n)
    if n == 1:
        return "عامل واحد"
    if n == 2:
        return "عاملَين"
    if 3 <= n <= 10:
        return f"{to_arabic_indic(n)} عمال"
    return f"{to_arabic_indic(n)} عاملًا"


def days_count(n, case="genitive"):
    """A count of days with Arabic number agreement: «يوم واحد», the dual «يومين» (genitive, after «أجور») or
    «يومان» (nominative, after «منها»), «٣ أيام» … «١٠ أيام», «١١ يومًا» and up."""
    n = int(n)
    if n == 1:
        return "يوم واحد"
    if n == 2:
        return "يومان" if case == "nominative" else "يومين"
    if 3 <= n <= 10:
        return f"{to_arabic_indic(n)} أيام"
    return f"{to_arabic_indic(n)} يومًا"


def track_record_label(total, on_time):
    """The business's record on job cards: how many days of wages it paid, and how many on time."""
    if not total:
        return "منشأة جديدة"
    if total == 1:
        return "دفعت أجور يوم واحد في الموعد" if on_time else "دفعت أجور يوم واحد بعد الموعد"
    paid = f"دفعت أجور {days_count(total)}"
    every = "كلاهما" if total == 2 else "كلها"
    if on_time >= total:
        return f"{paid}، {every} في الموعد"
    if not on_time:
        return f"{paid}، {every} بعد الموعد"
    return f"{paid}، منها {days_count(on_time, 'nominative')} في الموعد"


def ar_date(day):
    """«٣ يناير ٢٠٢٧»: a date in an Arabic text (programmes.views.Fmt), never 2027-01-03."""
    from programmes.views import Fmt
    return Fmt("ar").date(day)
