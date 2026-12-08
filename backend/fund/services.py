"""The Wathb Fund's money rules. Every money write is audited; every amount is an integer.

Money path: a donation (Chuffed) is "in transit" until a TransferBatch records the ILS that reached the fund's
account; the batch is split over its donations by converted amount (largest remainder, so the parts add up
exactly). A received donation with a category enters that category's pool (CREDIT, net of Wathb's declared fee,
which is booked as FEE); without one it waits as "unassigned" and, after the fallback days, goes to the category
whose waiting fund programmes lack the most money (FALLBACK), and the donor is told. The weekly check (fund.weekly)
reserves programme quorums from the pools and releases what a settled week did not spend.
"""
import datetime
import hashlib
import hmac
import logging
import secrets
from collections import defaultdict

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from fund.models import (
    FEE_ACCOUNT, CategorySource, Donation, Donor, EntryKind, FundSettings, OutboxEmail, PoolEntry, TransferBatch,
)

logger = logging.getLogger(__name__)
CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class FundError(Exception):
    pass


def audit(actor, action, model_name, object_id, **details):
    from programmes.services import audit as write
    write(actor, action, model_name, object_id, **details)


def fund_settings():
    row = FundSettings.objects.first()
    return row or FundSettings.objects.create()


def categories():
    from jobs.models import JobCategory
    return JobCategory


# ── donors and reference codes ─────────────────────────────────────────────────

def donor_for(email, first_name="", language="en"):
    """The donor with this email (lower-case), created if new. Only email, first name and language are kept."""
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise FundError("donor_email_required")
    donor, created = Donor.objects.get_or_create(
        email=email, defaults={"first_name": (first_name or "").strip()[:100],
                               "language": language if language in ("en", "ar") else "en"})
    if not created and first_name and not donor.first_name:
        donor.first_name = first_name.strip()[:100]
        donor.save(update_fields=["first_name"])
    return donor


def new_reference_code():
    """WTHB-XXXX-XXXX in Crockford base32, cryptographically random (40 bits)."""
    chars = "".join(secrets.choice(CROCKFORD) for _ in range(8))
    return f"WTHB-{chars[:4]}-{chars[4:]}"


def normalise_code(code):
    """«wthb 4hx2 9vtc», «4HX29VTC», «WTHB-4HX2-9VTC» → «WTHB-4HX2-9VTC»: spaces and hyphens dropped, upper case, the
    WTHB prefix optional, and Crockford's look-alikes read as digits (O → 0, I and L → 1). None when it is not 8
    characters of Crockford base32 after that."""
    raw = "".join(ch for ch in (code or "").upper() if ch not in " -_\t")
    if len(raw) == 12 and raw.startswith("WTHB"):
        raw = raw[4:]
    body = raw.replace("O", "0").replace("I", "1").replace("L", "1")
    if len(body) != 8 or any(ch not in CROCKFORD for ch in body):
        return None
    return f"WTHB-{body[:4]}-{body[4:]}"


def reference_hash(code):
    """HMAC-SHA256 of the normalised code (every variant of the same code gives the same hash)."""
    key = settings.DONOR_REF_HASH_KEY
    if not key:
        raise ImproperlyConfigured("DONOR_REF_HASH_KEY is not set.")
    normalised = normalise_code(code) or code.strip().upper()
    return hmac.new(key.encode(), normalised.encode(), hashlib.sha256).hexdigest()


def find_by_reference(code):
    return Donation.objects.filter(reference_hash=reference_hash(code)).first()


def issue_reference(donation, actor=None, kind="donation_thanks"):
    """A new code for the donation (the old one stops matching), emailed through the outbox. Returns the code,
    which is never stored."""
    code = new_reference_code()
    donation.reference_hash = reference_hash(code)
    donation.reference_issued_at = timezone.now()
    donation.reference_last4 = code[-4:]
    donation.save(update_fields=["reference_hash", "reference_issued_at", "reference_last4"])
    audit(actor, "fund_reference_issued", "Donation", donation.pk, kind=kind)
    outbox_thanks(donation, code, renewed=kind != "donation_thanks")
    return code


# ── amounts ─────────────────────────────────────────────────────────────────────

ZERO_DECIMAL = {"JPY", "KRW"}


def minor_display(amount, currency):
    if currency in ZERO_DECIMAL:
        return f"{amount:,} {currency}"
    return f"{amount // 100:,}.{amount % 100:02d} {currency}"


def ils_display_en(agorot):
    return f"{agorot // 100:,}.{agorot % 100:02d} ILS"


def split_largest_remainder(total, weights):
    """total split over the keys of weights (non-negative ints) in proportion; the parts add up to total exactly.
    Ties in the remainder go to the larger weight, then to the earlier key."""
    keys = list(weights)
    whole = sum(weights[k] for k in keys)
    if whole <= 0:
        raise FundError("nothing_to_split")
    parts, remainders = {}, []
    for i, k in enumerate(keys):
        q, r = divmod(total * weights[k], whole)
        parts[k] = q
        remainders.append((-r, -weights[k], i, k))
    for _, _, _, k in sorted(remainders)[: total - sum(parts.values())]:
        parts[k] += 1
    return parts


# ── pools ───────────────────────────────────────────────────────────────────────

def balance(account):
    return PoolEntry.objects.filter(account=account).aggregate(s=Sum("amount"))["s"] or 0


def append_entry(account, kind, amount, donation=None, programme=None, note="", programme_week=None):
    """The only way to write the ledger. A category never goes below zero."""
    if account != FEE_ACCOUNT and balance(account) + amount < 0:
        raise FundError("pool_below_zero")
    return PoolEntry.objects.create(account=account, kind=kind, amount=amount, donation=donation,
                                    programme=programme, programme_week=programme_week, note=note[:200])


def credit(donation, actor=None, reason=""):
    """A received donation with a category enters its pool once: CREDIT net of the fee, and FEE."""
    if donation.ils_received is None or not donation.category or donation.entries.exists():
        return None
    fee = donation.ils_received * fund_settings().fee_percent // 100
    net = donation.ils_received - fee
    entry = append_entry(donation.category, EntryKind.CREDIT, net, donation=donation, note=reason)
    if fee:
        append_entry(FEE_ACCOUNT, EntryKind.FEE, fee, donation=donation, note=donation.category)
    audit(actor, "fund_pool_credited", "Donation", donation.pk, category=donation.category, net=net, fee=fee,
          reason=reason)
    return entry


def unassigned_total():
    return Donation.objects.filter(transfer__isnull=False, category="").aggregate(s=Sum("ils_received"))["s"] or 0


def in_transit():
    """Donations not yet transferred, per currency (minor units) and in the campaign currency."""
    rows = Donation.objects.filter(transfer__isnull=True)
    by_currency = defaultdict(int)
    for currency, amount in rows.values_list("currency", "amount"):
        by_currency[currency] += amount
    return {"count": rows.count(), "by_currency": dict(by_currency)}


# ── transfers ───────────────────────────────────────────────────────────────────

@transaction.atomic
def record_transfer(received_on, ils_received, bank_reference, donations, actor=None):
    donations = list(donations)
    if ils_received <= 0:
        raise FundError("ils_required")
    if not (bank_reference or "").strip():
        raise FundError("bank_reference_required")
    if not donations:
        raise FundError("no_donations")
    if any(d.transfer_id for d in donations):
        raise FundError("already_transferred")
    if any(d.converted_amount is None for d in donations):
        raise FundError("converted_amount_missing")
    batch = TransferBatch.objects.create(received_on=received_on, ils_received=ils_received,
                                         bank_reference=bank_reference.strip()[:100], recorded_by=actor)
    shares = split_largest_remainder(ils_received, {d.pk: d.converted_amount for d in donations})
    for d in donations:
        d.transfer, d.ils_received = batch, shares[d.pk]
        d.save(update_fields=["transfer", "ils_received"])
        credit(d, actor, reason="transfer")
    audit(actor, "fund_transfer_recorded", "TransferBatch", batch.pk, ils_received=ils_received,
          donations=len(donations), received_on=str(received_on))
    return batch


@transaction.atomic
def set_category(donation, category, source, actor=None):
    if category not in categories().values:
        raise FundError("unknown_category")
    if donation.entries.exists():
        raise FundError("already_in_pool")
    donation.category, donation.category_source = category, source
    donation.save(update_fields=["category", "category_source"])
    audit(actor, "fund_category_set", "Donation", donation.pk, category=category, source=source)
    credit(donation, actor, reason=f"category_{source.lower()}")
    return donation


# ── fallback (lazy, like the auto-confirm jobs) ─────────────────────────────────

def neediest_category():
    """The category whose waiting fund programmes (not ended) lack the most money: their budgets minus what the
    category's pool already holds. None when no fund programme is waiting."""
    from programmes.models import FundingPath
    from programmes.models import Programme
    today = timezone.localdate()
    need = defaultdict(int)
    for p in Programme.objects.filter(funding_path=FundingPath.FUND, end_date__gte=today).exclude(category=""):
        need[p.category] += p.support_budget
    if not need:
        return None
    return max(sorted(need), key=lambda c: need[c] - balance(c))


def apply_fallbacks(today=None):
    """Received donations still without a category after the fallback days go to the neediest category, and the
    donor is told. Each in its own transaction; a failure is logged and retried on the next request."""
    from yawmiyati.lazy import run_item
    today = today or timezone.localdate()
    cutoff = today - datetime.timedelta(days=fund_settings().fallback_days)
    due = list(Donation.objects.filter(transfer__isnull=False, category="", transfer__received_on__lte=cutoff))
    if not due:
        return 0
    category = neediest_category()
    if category is None:
        return 0
    done = 0
    for donation in due:
        def action(d=donation):
            set_category(d, category, CategorySource.FALLBACK)
            outbox_fallback(d)
        done += run_item("fund fallback", donation.pk, action)
    return done


# ── outbox ──────────────────────────────────────────────────────────────────────

def _labels(category):
    from jobs.models import JobCategory
    ar = dict(JobCategory.choices).get(category, category)
    en = category.replace("_", " ").title()
    return en, ar


def outbox_thanks(donation, code, renewed=False):
    first = donation.donor.first_name or "friend"
    amount = minor_display(donation.amount, donation.currency)
    portal = settings.DONOR_PORTAL_URL
    if renewed:
        subject = "Your new Wathb Fund reference code / رقمك المرجعي الجديد في صندوق وَثْب"
        intro_en = f"Here is your new reference code for your donation of {amount}. The previous code no longer works."
        intro_ar = f"هذا رقمك المرجعي الجديد لتبرعك بمبلغ {amount}. الرقم السابق لم يعد يعمل."
    else:
        subject = "Thank you for supporting daily wages in Gaza / شكرًا لدعمك أجور اليومية في غزة"
        intro_en = (f"Thank you for your donation of {amount} to the Wathb Fund. It pays part of the daily wage of "
                    "workers in Gaza, through small businesses, and only for days the worker confirmed.")
        intro_ar = (f"شكرًا لتبرعك بمبلغ {amount} لصندوق وَثْب. يدفع جزءًا من أجر اليومية لعمال في غزة، "
                    "عبر منشآت صغيرة، وعن الأيام التي أكّدها العامل فقط.")
    body = (f"Dear {first},\n\n{intro_en}\n\nYour reference code: {code}\n"
            f"Follow where your donation goes: {portal}\n"
            "To sign in, open the link and enter this email and your reference code.\n\n— The Wathb Fund\n\n"
            f"────────\n\n{donation.donor.first_name or 'عزيزنا'}،\n\n{intro_ar}\n\n"
            f"رقمك المرجعي: {code}\nتابع أين يذهب تبرعك: {portal}\n"
            "للدخول افتح الرابط واكتب عنوان بريدك هذا ورقمك المرجعي.\n\n— صندوق وَثْب")
    return _queued(OutboxEmail.objects.create(to_email=donation.donor.email, subject=subject, body=body,
                                              kind="reference_renewed" if renewed else "donation_thanks",
                                              donation=donation))


def _queued(email):
    from fund import mailer
    mailer.queue(email)
    return email


def outbox_fallback(donation):
    en, ar = _labels(donation.category)
    body = (f"Dear {donation.donor.first_name or 'friend'},\n\nYou did not choose a category for your donation, so "
            f"after {fund_settings().fallback_days} days it went to «{en}», where fund programmes need the most "
            "money now.\n\n— The Wathb Fund\n\n────────\n\n"
            f"{donation.donor.first_name or 'عزيزنا'}،\n\nلم تختر فئة لتبرعك، فذهب بعد "
            f"{fund_settings().fallback_days} يومًا إلى «{ar}»، حيث تحتاج برامج الصندوق المال أكثر الآن.\n\n— صندوق وَثْب")
    return _queued(OutboxEmail.objects.create(to_email=donation.donor.email, kind="category_fallback",
                                              donation=donation, subject="Your donation's category / فئة تبرعك",
                                              body=body))
