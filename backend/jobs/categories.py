"""The sectors (jobs.Category), managed by the admin: the only place their names live. Records keep the code; labels
are read here (a stopped category still shows on old records); new choices take only active ones."""
import re

from jobs.models import Category

OTHER = Category.OTHER


def all_rows():
    return list(Category.objects.all())


def active_rows():
    return list(Category.objects.filter(active=True))


def codes(active_only=False):
    rows = Category.objects.filter(active=True) if active_only else Category.objects.all()
    return list(rows.values_list("code", flat=True))


def exists(code):
    return bool(code) and Category.objects.filter(code=code).exists()


def choosable(code):
    """For anything new: an active category."""
    return bool(code) and Category.objects.filter(code=code, active=True).exists()


def label(code, lang="ar"):
    row = Category.objects.filter(code=code).first() if code else None
    if row is None:
        return code or ""
    return row.name_en if lang == "en" else row.name_ar


def labels(lang="ar"):
    return {c.code: (c.name_en if lang == "en" else c.name_ar) for c in Category.objects.all()}


def options(lang="ar", active_only=True):
    rows = active_rows() if active_only else all_rows()
    return [{"value": c.code, "label": c.name_en if lang == "en" else c.name_ar} for c in rows]


def words(category):
    """What a donor's answer may say for it: its names, their words, and its keywords."""
    found = {category.code.lower(), category.name_ar.strip().lower(), category.name_en.strip().lower()}
    for text in (category.name_ar, category.name_en):
        found |= {w for w in re.split(r"[\s,،/و&-]+", text.lower()) if len(w) >= 3 and w not in ("and", "the")}
    found |= {k.strip().lower() for k in re.split(r"[,،\n]", category.keywords) if k.strip()}
    return {w for w in found if w}


def match(value):
    """A donor's answer («Construction», «بناء وترميم», "CONSTRUCTION") → an active category's code, or ""."""
    if not isinstance(value, str) or not value.strip():
        return ""
    text = value.strip().lower()
    rows = active_rows()
    for c in rows:  # the code or a full name first
        if text in (c.code.lower(), c.name_ar.strip().lower(), c.name_en.strip().lower()):
            return c.code
    for c in rows:
        if c.code != OTHER and any(w in text for w in words(c)):
            return c.code
    return ""


def generate_code(name_en, name_ar=""):
    """Upper-case letters from the English name (≤ 20), unique: «Shops and repairs» → SHOPS_AND_REPAIRS."""
    base = re.sub(r"[^A-Z0-9]+", "_", (name_en or "").upper()).strip("_")[:16] or "SECTOR"
    code, n = base, 2
    while Category.objects.filter(code=code).exists():
        code = f"{base[:16]}_{n}"
        n += 1
    return code


def usage(code):
    """{what: how many} records using the code (a category in use is stopped, never deleted)."""
    from accounts.models import BusinessProfile
    from fund.models import Donation, PoolEntry
    from jobs.models import JobListing
    from programmes.models import Programme
    from django.db.models import Q
    from placements.services import enabled as placements_enabled
    jobs = JobListing.objects.filter(category=code, placement_seat__isnull=True).count()  # never a generated placement day
    if placements_enabled():  # a placement is an opportunity in the category too (docs/PLACEMENTS.md, section 12)
        from placements.models import Placement
        jobs += Placement.objects.filter(category=code).count()
    counts = {
        "jobs": jobs,
        "businesses": BusinessProfile.objects.filter(category=code).count(),
        "programmes": Programme.objects.filter(category=code).count(),
        "donations": Donation.objects.filter(Q(category=code) | Q(suggested_category=code)).count(),
        "fund_entries": PoolEntry.objects.filter(account=code).count(),
    }
    return {k: v for k, v in counts.items() if v}
