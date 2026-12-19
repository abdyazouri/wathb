"""The donor's side of the fund (a web portal only): sign-in with email + reference code, the category chooser, the
fund programmes running today, and each donation's impact. never a worker's name, phone, wallet or location, a dispute text, a payment
reference or another donor; a business by name only with its public_name_consent."""
import datetime
from collections import defaultdict

from django.db import transaction
from django.db.models import Sum

from fund import attribution, services
from fund.models import EntryKind, FEE_ACCOUNT, Donation, PoolEntry, ProgrammeWeek

MOST_NEEDED = "MOST_NEEDED"
LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_MAX_FAILURES = 5
SESSION_SECONDS = 7 * 24 * 3600

def category_label(code, lang):
    """The admin's names (jobs.Category): English on the donor portal by default, Arabic when switched."""
    from jobs import categories
    return categories.label(code, "ar" if lang == "ar" else "en")


# ── sign-in ─────────────────────────────────────────────────────────────────────

def authenticate(email, code):
    """The donor whose donation carries this reference code, if the email matches; else None."""
    email = (email or "").strip().lower()
    if not email or not code:
        return None
    try:
        donation = services.find_by_reference(code)
    except Exception:
        return None
    if donation is None or donation.donor.email != email:
        return None
    return donation.donor


def recent_failures(email, ip):
    from audit.models import AuditEvent
    from django.utils import timezone
    since = timezone.now() - datetime.timedelta(seconds=LOGIN_WINDOW_SECONDS)
    recent = AuditEvent.objects.filter(action="donor_login_failed", timestamp__gte=since)
    by_email = recent.filter(details__email=email).count() if email else 0
    by_ip = recent.filter(ip_address=ip).count() if ip else 0
    return max(by_email, by_ip)


# ── categories ──────────────────────────────────────────────────────────────────

def choosable_categories():
    """The categories that have fund programmes still running or to come (a cancelled one does not count)."""
    from django.utils import timezone
    from programmes.models import FundingPath, Programme
    from jobs import categories
    active = set(categories.codes(active_only=True))  # a stopped category is no longer offered to donors
    return sorted(set(Programme.objects.filter(funding_path=FundingPath.FUND, end_date__gte=timezone.localdate(),
                                               cancelled_on__isnull=True)
                      .exclude(category="").values_list("category", flat=True)) & active)


def can_change(donation, uses):
    """Until the donation is first used."""
    use = uses.get(donation.pk)
    return not use or use.used == 0


@transaction.atomic
def choose_category(donation, choice, uses):
    """The donor picks a category (or MOST_NEEDED, resolved at once with the fallback rule). A donation already in
    a pool and not yet used moves its credit (append-only: the old pool gives it back, the new one receives it)."""
    from fund.models import CategorySource
    if not can_change(donation, uses):
        raise services.FundError("already_used")
    if donation.reversed_at:
        raise services.FundError("reversed")
    source = CategorySource.DONOR
    if choice == MOST_NEEDED:
        choice, source = services.neediest_category(), CategorySource.FALLBACK
        if choice is None:
            raise services.FundError("no_programme")
    if choice not in choosable_categories():
        raise services.FundError("unknown_category")
    if choice == donation.category:
        return donation
    credit = PoolEntry.objects.filter(donation=donation, kind=EntryKind.CREDIT).exclude(account=FEE_ACCOUNT)
    if not credit.exists():
        donation.category = ""
        return services.set_category(donation, choice, source)
    net = credit.aggregate(s=Sum("amount"))["s"] or 0
    old = donation.category
    services.append_entry(old, EntryKind.CREDIT, -net, donation=donation, note=f"donor moved to {choice}")
    services.append_entry(choice, EntryKind.CREDIT, net, donation=donation, note=f"donor moved from {old}")
    donation.category, donation.category_source = choice, source
    donation.save(update_fields=["category", "category_source"])
    services.audit(None, "fund_category_moved_by_donor", "Donation", donation.pk, before=old, after=choice, net=net)
    return donation


# ── what the donor sees ─────────────────────────────────────────────────────────

def business_names(lang):
    """{business_id: label}: the name with public_name_consent, otherwise «Construction business 2» (numbered
    within the category among the fund programmes' businesses)."""
    from programmes.models import FundingPath, ProgrammeBusiness
    rows = ProgrammeBusiness.objects.filter(programme__funding_path=FundingPath.FUND).select_related(
        "business", "programme").order_by("business_id")
    labels, counters, seen = {}, defaultdict(int), set()
    for m in rows:
        if m.business_id in seen:
            continue
        seen.add(m.business_id)
        category = m.business.category or m.programme.category
        counters[category] += 1
        if m.business.public_name_consent:
            labels[m.business_id] = m.business.legal_name
        else:
            n = counters[category]
            from yawmiyati.money import to_arabic_indic
            labels[m.business_id] = (f"منشأة {category_label(category, 'ar')} {to_arabic_indic(n)}" if lang == "ar"
                                     else f"{category_label(category, 'en')} business {n}")
    return labels


def timeline(donation, use):
    """[(key, done, date or None)]: received on Chuffed → in transit → in the Gaza fund → being paid as wages →
    fully used. A direct donation: arrived directly in the Gaza fund → being paid as wages → fully used."""
    received = donation.transfer is not None
    used = use.used if use else 0
    if donation.is_direct:
        return [
            ("direct", True, donation.transfer.received_on),
            ("wages", used > 0, None),
            ("used", bool(use and use.fully_used), None),
        ]
    return [
        ("chuffed", True, donation.donated_at.date()),
        ("transit", True, None),
        ("fund", received, donation.transfer.received_on if received else None),
        ("wages", used > 0, None),
        ("used", bool(use and use.fully_used), None),
    ]


def donation_card(donation, uses, lang, names):
    from programmes.models import Programme
    use = uses.get(donation.pk)
    by_week = defaultdict(lambda: {"amount": 0, "days": 0})
    for part in (use.parts if use else []):
        by_week[part.week_start]["amount"] += part.amount
        by_week[part.week_start]["days"] += part.days
    programmes = dict(Programme.objects.filter(pk__in=use.programme_ids if use else []).values_list("pk", "name"))
    return {
        "id": donation.pk, "amount": services.minor_display(donation.amount, donation.currency),
        "date": donation.donated_at.date(), "direct": donation.is_direct,
        "campaign": (None if donation.campaign is None
                     else donation.campaign.title_ar if lang == "ar" else donation.campaign.title_en),
        "category": donation.category, "category_label": category_label(donation.category, lang) if donation.category else "",
        "can_change": can_change(donation, uses), "in_transit": donation.transfer is None,
        "ils_received": donation.ils_received, "credited": use.credited if use else 0, "used": use.used if use else 0,
        # Its share of the broker's fee in Gaza (Chuffed donations; never the crypto id or the receipt reference).
        "broker_fee": donation.broker_fee_share if not donation.is_direct else None,
        "days_funded": use.days_funded if use else 0, "fully_used": bool(use and use.fully_used),
        "weeks": [{"start": w, "amount": v["amount"], "days": float(round(v["days"] * 10 + 0) / 10) if v["days"] else 0}
                  for w, v in sorted(by_week.items())],
        "programmes": [programmes[p] for p in (use.programme_ids if use else []) if p in programmes],
        "businesses": [names.get(b, "—") for b in (use.business_ids if use else [])],
        "timeline": timeline(donation, use),
    }


def running_programmes(donor, lang):
    """Every fund programme running today, the donor's categories first: name, kind of work, and the last week
    the fund ran it (None: waiting for funding). No business or worker names."""
    from django.utils import timezone
    from programmes.models import FundingPath, Programme
    today = timezone.localdate()
    mine = {d.category for d in Donation.objects.filter(donor=donor, reversed_at__isnull=True).exclude(category="")}
    rows = []
    for p in Programme.objects.filter(funding_path=FundingPath.FUND, start_date__lte=today, end_date__gte=today,
                                      cancelled_on__isnull=True):
        last = ProgrammeWeek.objects.filter(programme=p, week_start__lte=today).order_by("-week_start").first()
        rows.append({"id": p.pk, "name": p.name, "category": p.category,
                     "category_label": category_label(p.category, lang), "mine": p.category in mine,
                     "last_week": last.week_start if last else None})
    return sorted(rows, key=lambda r: (not r["mine"], r["category_label"], r["name"]))


def donor_donations(donor):
    return list(Donation.objects.filter(donor=donor, reversed_at__isnull=True).select_related("campaign", "transfer")
                .order_by("-donated_at"))


def load_uses():
    uses, _ = attribution.load()
    return uses
