"""The Wathb Fund's money rules. Every money write is audited; every amount is an integer.

Money path: a donation (Chuffed) is "in transit" until a TransferBatch records the ILS that reached the fund's
account; the batch is split over its donations by converted amount (largest remainder, so the parts add up
exactly). A received donation with a category enters that category's pool (CREDIT, net of Wathb's declared fee,
which is booked as FEE); without one it waits as "unassigned". A donation recorded without a category keeps the
neediest category of that moment as its suggested_category; fallback_hours after it was made (in transit or
received) it gets that category while it still has a fund programme, else the neediest one (FALLBACK), and the donor
is told. The weekly check (fund.weekly) reserves programme quorums from the pools and releases what a settled week
did not spend.
"""
import datetime
import hashlib
import hmac
import logging
import re
import secrets
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from fund.models import (
    FEE_ACCOUNT, CategorySource, Donation, DonationSource, Donor, EntryKind, FundSettings, OutboxEmail, PoolEntry,
    TransferBatch,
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
    from jobs import categories as sectors
    return sectors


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
    return Donation.objects.filter(reference_hash=reference_hash(code), reversed_at__isnull=True).first()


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


def places(currency):
    """Minor-unit digits: none for currencies without minor units (JPY, KRW)."""
    return 0 if currency in ZERO_DECIMAL else 2


def minor_display(amount, currency):
    """«1,025.50 USD», «2,500 JPY»: the currency code after, always two decimals, thousands separated."""
    from yawmiyati.money import ALWAYS, format_amount
    return format_amount(amount, currency, grouping=True, decimals=ALWAYS, places=places(currency))


def ils_display_en(agorot):
    from yawmiyati.money import ALWAYS, format_amount
    return format_amount(agorot, "ILS", grouping=True, decimals=ALWAYS)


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
    if donation.ils_received is None or not donation.category or donation.reversed_at or donation.entries.exists():
        return None
    # A direct donation: only the fee the admin entered.
    fee = donation.direct_fee if donation.is_direct else donation.ils_received * fund_settings().fee_percent // 100
    net = donation.ils_received - fee
    entry = append_entry(donation.category, EntryKind.CREDIT, net, donation=donation, note=reason)
    if fee:
        append_entry(FEE_ACCOUNT, EntryKind.FEE, fee, donation=donation, note=donation.category)
    audit(actor, "fund_pool_credited", "Donation", donation.pk, category=donation.category, net=net, fee=fee,
          reason=reason)
    return entry


def unassigned_total():
    return (Donation.objects.filter(transfer__isnull=False, category="", reversed_at__isnull=True)
            .aggregate(s=Sum("ils_received"))["s"] or 0)


def in_transit():
    """Donations not yet transferred, per currency (minor units) and in the campaign currency."""
    rows = Donation.objects.filter(transfer__isnull=True)
    by_currency = defaultdict(int)
    for currency, amount in rows.values_list("currency", "amount"):
        by_currency[currency] += amount
    return {"count": rows.count(), "by_currency": dict(by_currency)}


# ── transfers ───────────────────────────────────────────────────────────────────

ROUTE_FIELDS = ("crypto_transaction_id", "crypto_asset", "crypto_amount", "broker_rate_agorot", "broker_fee_agorot",
                "broker_receipt_reference")


def _optional_int(value, error, minimum):
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise FundError(error)
    return value


def transfer_route(data):
    """The optional crypto route of a transfer, checked: {field: value} for TransferBatch (ROUTE_FIELDS). The crypto
    amount is a decimal number as text (never a float), kept as stated."""
    data = data or {}
    tx = str(data.get("crypto_transaction_id") or "").strip()
    if len(tx) > 128:
        raise FundError("bad_crypto_transaction_id")
    asset = str(data.get("crypto_asset") or "").strip().upper()
    if len(asset) > 10 or not all(c.isascii() and (c.isalnum() or c in "-.") for c in asset):
        raise FundError("bad_crypto_asset")
    amount = data.get("crypto_amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, str, type(None))):
        raise FundError("bad_crypto_amount")
    amount = str(amount if amount is not None else "").strip()
    if amount and (len(amount) > 40 or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", amount) or Decimal(amount) <= 0):
        raise FundError("bad_crypto_amount")
    receipt = str(data.get("broker_receipt_reference") or "").strip()
    if len(receipt) > 100:
        raise FundError("bad_broker_receipt_reference")
    return {"crypto_transaction_id": tx, "crypto_asset": asset, "crypto_amount": amount,
            "broker_rate_agorot": _optional_int(data.get("broker_rate_agorot"), "bad_broker_rate", 1),
            "broker_fee_agorot": _optional_int(data.get("broker_fee_agorot"), "bad_broker_fee", 0),
            "broker_receipt_reference": receipt}


@transaction.atomic
def record_transfer(received_on, ils_received, bank_reference, donations, actor=None, route=None):
    """route: the optional crypto route (transfer_route). Its broker fee is split over the donations the same way as
    ils_received (each donation's broker_fee_share), for the donor portal."""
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
    route = transfer_route(route)
    batch = TransferBatch.objects.create(received_on=received_on, ils_received=ils_received,
                                         bank_reference=bank_reference.strip()[:100], recorded_by=actor, **route)
    weights = {d.pk: d.converted_amount for d in donations}
    shares = split_largest_remainder(ils_received, weights)
    fees = (split_largest_remainder(route["broker_fee_agorot"], weights)
            if route["broker_fee_agorot"] is not None else {})
    for d in donations:
        d.transfer, d.ils_received, d.broker_fee_share = batch, shares[d.pk], fees.get(d.pk)
        d.save(update_fields=["transfer", "ils_received", "broker_fee_share"])
        credit(d, actor, reason="transfer")
    audit(actor, "fund_transfer_recorded", "TransferBatch", batch.pk, ils_received=ils_received,
          donations=len(donations), received_on=str(received_on), **route)
    return batch


@transaction.atomic
def set_category(donation, category, source, actor=None):
    if not categories().choosable(category):
        raise FundError("unknown_category")
    if donation.reversed_at:
        raise FundError("reversed")
    if donation.entries.exists():
        raise FundError("already_in_pool")
    donation.category, donation.category_source = category, source
    donation.save(update_fields=["category", "category_source"])
    audit(actor, "fund_category_set", "Donation", donation.pk, category=category, source=source)
    credit(donation, actor, reason=f"category_{source.lower()}")
    return donation


# ── direct donations (money that reached the fund's wallet without Chuffed) ─────────

def _currency(code):
    code = (code or "").strip().upper()
    return code if len(code) == 3 and code.isalpha() else None


@transaction.atomic
def record_direct(*, ils_received, received_on, email, wallet_reference, first_name="", category="",
                  original_amount=None, original_currency="", fee=0, actor=None):
    """A donation received at once: its own one-donation transfer (direct), no Chuffed and no campaign. Its credit
    goes into the category's pool (a category with a fund programme), or waits for the donor's choice. The donor
    gets the usual thank-you email with a reference code. Returns the donation."""
    from fund import donor as D
    if not isinstance(ils_received, int) or isinstance(ils_received, bool) or ils_received <= 0:
        raise FundError("ils_required")
    reference = (wallet_reference or "").strip()[:100]
    if not reference:
        raise FundError("wallet_reference_required")
    if received_on > timezone.localdate():
        raise FundError("future_date")
    if not isinstance(fee, int) or isinstance(fee, bool) or not 0 <= fee < ils_received:
        raise FundError("bad_fee")
    if category and category not in D.choosable_categories():
        raise FundError("category_without_programme")
    if (original_amount is None) != (not original_currency):
        raise FundError("original_amount_and_currency")
    currency = "ILS"
    if original_amount is not None:
        currency = _currency(original_currency)
        if (currency is None or not isinstance(original_amount, int) or isinstance(original_amount, bool)
                or original_amount <= 0):
            raise FundError("original_amount_and_currency")
    if TransferBatch.objects.filter(direct=True, bank_reference=reference).exists():
        raise FundError("duplicate_wallet_reference")
    donor = donor_for(email, first_name)
    suggested = "" if category else (neediest_category() or "")
    batch = TransferBatch.objects.create(received_on=received_on, ils_received=ils_received, bank_reference=reference,
                                         recorded_by=actor, direct=True)
    moment = (timezone.now() if received_on == timezone.localdate()
              else timezone.make_aware(datetime.datetime.combine(received_on, datetime.time(12))))
    donation = Donation.objects.create(
        campaign=None, source=DonationSource.DIRECT, amount=original_amount or ils_received, currency=currency,
        donated_at=moment, donor=donor, transfer=batch, ils_received=ils_received, direct_fee=fee,
        suggested_category=suggested)
    audit(actor, "fund_direct_donation_recorded", "Donation", donation.pk, ils_received=ils_received, fee=fee,
          received_on=str(received_on), category=category, original_currency=currency if original_amount else "")
    if category:
        set_category(donation, category, CategorySource.ADMIN, actor)
    issue_reference(donation, actor)
    return donation


@transaction.atomic
def reverse_direct(donation, reason, actor=None):
    """A direct donation recorded by mistake, before it is used: the negative of what it put on each account
    (REVERSAL), its reference code stops working and an unsent thank-you is not sent. Nothing is deleted."""
    from fund import attribution
    from fund.models import OutboxEmail, OutboxStatus
    donation = Donation.objects.select_for_update().get(pk=donation.pk)
    if not donation.is_direct:
        raise FundError("not_direct")
    if donation.reversed_at:
        raise FundError("reversed")
    reason = (reason or "").strip()[:200]
    if not reason:
        raise FundError("reason_required")
    use = attribution.load()[0].get(donation.pk)
    if use and use.used:
        raise FundError("already_used")
    totals = defaultdict(int)
    for account, amount in PoolEntry.objects.filter(donation=donation).values_list("account", "amount"):
        totals[account] += amount
    for account, amount in sorted(totals.items()):
        if amount:
            append_entry(account, EntryKind.REVERSAL, -amount, donation=donation, note=f"reversal: {reason}")
    donation.reversed_at, donation.reversed_by, donation.reversal_reason = timezone.now(), actor, reason
    donation.save(update_fields=["reversed_at", "reversed_by", "reversal_reason"])
    from fund import mailer
    for email in OutboxEmail.objects.filter(donation=donation, status=OutboxStatus.PENDING):
        email.status, email.last_error, email.body = OutboxStatus.FAILED, "أُلغي التبرع بقيد عكسي.", mailer.mask(email.body)
        email.save(update_fields=["status", "last_error", "body"])
    audit(actor, "fund_direct_donation_reversed", "Donation", donation.pk, ils_received=donation.ils_received,
          reversed={k: -v for k, v in totals.items() if v}, reason=reason)
    return donation


# ── fallback (from the cron, the lazy run and the weekly check) ─────────────────

def neediest_category():
    """The category whose waiting fund programmes (not ended) lack the most money: their budgets minus what the
    category's pool already holds. None when no fund programme is waiting."""
    from programmes.models import FundingPath
    from programmes.models import Programme
    today = timezone.localdate()
    need = defaultdict(int)
    for p in Programme.objects.filter(funding_path=FundingPath.FUND, end_date__gte=today,
                                      cancelled_on__isnull=True).exclude(category=""):
        need[p.category] += p.support_budget
    if not need:
        return None
    return max(sorted(need), key=lambda c: need[c] - balance(c))


def apply_fallbacks(now=None):
    """Donations still without a category fallback_hours after both donated_at and created_at (in transit or
    received, not reversed) get their suggested_category while it still has a fund programme that has not ended,
    else the neediest category (none when no fund programme is waiting), and the donor is told. The later moment
    counts, so a late CSV import or a delayed webhook still gets the full hours its thank-you email promised. Each in
    its own transaction; a failure is logged and retried on the next run.

    Never on the demo service (DEMO_MODE): its seeded story («one programme activates, the other waits») has
    donations without a category dated weeks back, which would otherwise all be placed at once."""
    if getattr(settings, "DEMO_MODE", False):
        return 0
    from fund.donor import choosable_categories
    from yawmiyati.lazy import run_item
    now = now or timezone.now()
    hours = fund_settings().fallback_hours
    cutoff = now - datetime.timedelta(hours=hours)
    due = list(Donation.objects.filter(category="", reversed_at__isnull=True, donated_at__lte=cutoff,
                                       created_at__lte=cutoff).select_related("donor"))
    if not due:
        return 0
    open_categories = set(choosable_categories())
    neediest = []  # computed once, when a donation needs it
    done = 0
    for donation in due:
        category = donation.suggested_category
        if category not in open_categories:
            if not neediest:
                neediest.append(neediest_category())
            category = neediest[0]
        if category is None:
            continue

        def action(d=donation, c=category):
            set_category(d, c, CategorySource.FALLBACK)
            outbox_fallback(d, hours)
        done += run_item("fund fallback", donation.pk, action)
    return done


# ── the thank-you email's impact line (an estimate in work days) ───────────────

def _week_of(day):
    """The Saturday that starts day's week."""
    return day - datetime.timedelta(days=(day.weekday() - 5) % 7)


def daily_support(category, today=None):
    """Agorot per work day (Decimal): the support_rate of the category's fund programmes that have not ended. With
    several, weighted by weekly capacity-days: their total weekly quorum ÷ their total capacity-days, for the current
    week (or a programme's first week). None when there is none."""
    from fund import weekly
    from programmes.models import FundingPath, Programme
    today = today or timezone.localdate()
    programmes = list(Programme.objects.filter(funding_path=FundingPath.FUND, category=category, end_date__gte=today,
                                               cancelled_on__isnull=True))
    if not programmes:
        return None
    if len(programmes) == 1:
        return Decimal(programmes[0].support_rate) or None
    quorum, capacity_days = 0, 0
    for p in programmes:
        amount, details = weekly.quorum(p, _week_of(max(today, p.start_date)))
        quorum += amount
        capacity_days += details["worker_days"]
    if not capacity_days:  # no business with a capacity yet: a plain average
        return Decimal(sum(p.support_rate for p in programmes)) / len(programmes) or None
    return Decimal(quorum) / capacity_days or None


def realised_rate(currency):
    """Agorot per minor unit of a campaign currency (Decimal): in the latest non-direct transfer whose donations are
    all in that campaign currency, its ils_received ÷ their converted amounts. Before any, the setting
    estimated_rate_agorot (per whole unit). 0 when unknown."""
    others = Donation.objects.filter(transfer__isnull=False).exclude(campaign__currency=currency).values("transfer_id")
    batch = (TransferBatch.objects.filter(direct=False, donations__campaign__currency=currency)
             .exclude(pk__in=others).distinct().order_by("-received_on", "-created_at", "-pk").first())
    if batch is not None:
        converted = batch.donations.aggregate(s=Sum("converted_amount"))["s"] or 0
        if converted:
            return Decimal(batch.ils_received) / converted
    return Decimal(fund_settings().estimated_rate_agorot) / (1 if currency in ZERO_DECIMAL else 100)


def estimated_ils(donation):
    """Agorot the donation brings to its pool (Decimal), or None: a direct donation's received shekels minus its
    fee; otherwise converted_amount × the rate × (1 − fee_percent / 100)."""
    if donation.is_direct:
        return None if donation.ils_received is None else Decimal(donation.ils_received - donation.direct_fee)
    if donation.converted_amount is None or donation.campaign is None:
        return None
    rate = realised_rate(donation.campaign.currency)
    if not rate:
        return None
    return Decimal(donation.converted_amount) * rate * (100 - fund_settings().fee_percent) / 100


def impact(donation, today=None):
    """(work days, category) for the thank-you email, or None: D = the shekels ÷ the category's daily support, to
    one decimal (half up), shown only when D ≥ 0.1. The category is the donation's, else its suggested one."""
    category = donation.category or donation.suggested_category
    if not category:
        return None
    support = daily_support(category, today)
    ils = estimated_ils(donation)
    if not support or ils is None:
        return None
    days = ils / support
    if days < Decimal("0.1"):
        return None
    return days.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), category


# ── outbox ──────────────────────────────────────────────────────────────────────

CURRENCY_SIGNS = {"USD": "$", "EUR": "€", "GBP": "£", "ILS": "₪", "AUD": "A$", "CAD": "C$", "NZD": "NZ$",
                  "JPY": "¥"}


def _labels(category):
    """(English, Arabic) as the emails name a category: «Construction», «قطاع «بناء وترميم»» (the admin's names)."""
    from jobs import categories as sectors
    return sectors.label(category, "en"), f"قطاع «{sectors.label(category)}»"


def money_en(amount, currency):
    """«$10.00», «£1,025.50», «2,500 JPY»: the donor emails' English: the sign before the number (the code after when
    the currency has no sign), always two decimals, thousands separated."""
    from yawmiyati.money import ALWAYS, format_amount
    sign = CURRENCY_SIGNS.get(currency)
    return format_amount(amount, sign or currency, before=bool(sign), grouping=True, decimals=ALWAYS,
                         places=places(currency))


def money_ar(amount, currency):
    """«١٠٫٠٠ $», «١٬٠٢٥٫٥٠ £»: the donor emails' Arabic: Arabic-Indic digits and separators, the sign after."""
    from yawmiyati.money import ALWAYS, format_amount
    return format_amount(amount, CURRENCY_SIGNS.get(currency, currency), grouping=True, decimals=ALWAYS,
                         arabic=True, places=places(currency))


def hours_en(n):
    return "1 hour" if n == 1 else f"{n} hours"


def hours_ar(n):
    """With Arabic number agreement, after «خلال» or «بعد»: «ساعة واحدة»، «ساعتين»، «٣ ساعات»، «١٢ ساعة»."""
    from yawmiyati.money import to_arabic_indic
    if n == 1:
        return "ساعة واحدة"
    if n == 2:
        return "ساعتين"
    return f"{to_arabic_indic(n)} {'ساعات' if 3 <= n <= 10 else 'ساعة'}"


def _days(value):
    """Work days (float, Fraction or Decimal) to one decimal, half up: an int when whole, else a Decimal."""
    exact = (Decimal(value.numerator) / Decimal(value.denominator) if isinstance(value, Fraction)
             else Decimal(str(value)))
    d = exact.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return int(d) if d == d.to_integral_value() else d


def days_number_en(value):
    """«1», «1.5», «1,250»: whole numbers without a decimal, fractions with one."""
    n = _days(value)
    return f"{n:,}" if isinstance(n, int) else str(n)


def days_number_ar(value):
    """«١»، «١٫٥»: Arabic-Indic digits, whole numbers without a decimal, fractions with one."""
    from yawmiyati.money import to_arabic_indic
    return to_arabic_indic(str(_days(value)).replace(".", "٫"))


def work_days_en(value):
    """«1 work day», «2 work days», «1.5 work days»."""
    return f"{days_number_en(value)} work {'day' if _days(value) == 1 else 'days'}"


def work_days_ar(value, oblique=False):
    """With Arabic number agreement: «يوم عمل واحد»، «يوما عمل»، «٣ أيام عمل»، «١١ يوم عمل»، «١٫٥ يوم عمل». oblique: the
    dual after a preposition or as an object («من نحو يومي عمل»); the other forms do not change."""
    n = _days(value)
    if isinstance(n, int):
        if n == 1:
            return "يوم عمل واحد"
        if n == 2:
            return "يومي عمل" if oblique else "يوما عمل"
        if 3 <= n % 100 <= 10:
            return f"{days_number_ar(n)} أيام عمل"
    return f"{days_number_ar(n)} يوم عمل"


def _thanks_lines(donation):
    """The thank-you email's extra paragraphs: (impact or None, choose, after the code: the category or the
    fallback), each as (English, Arabic)."""
    estimate = impact(donation)
    impact_line = None
    if estimate:
        days, category = estimate
        en, ar = _labels(category)
        impact_line = (
            f"With today's numbers, your {money_en(donation.amount, donation.currency)} covers the fund's share of "
            f"about {work_days_en(days)} in {en}.",
            f"بأرقام اليوم، يغطي تبرعك بمبلغ {money_ar(donation.amount, donation.currency)} حصة الصندوق من نحو "
            f"{work_days_ar(days, oblique=True)} في {ar}.")
    choose = ("You can choose the type of work your donation supports: open the link below and sign in.",
              "يمكنك اختيار نوع العمل الذي يدعمه تبرعك: افتح الرابط في الأسفل وادخل.")
    if donation.category:
        en, ar = _labels(donation.category)
        after = (f"Your donation goes to {en}. You can change this from the link until your donation is first used.",
                 f"يذهب تبرعك إلى {ar}، ويمكنك تغيير ذلك من الرابط إلى أن يُستعمل تبرعك أول مرة.")
    else:
        hours = fund_settings().fallback_hours
        if donation.suggested_category:
            en, ar = _labels(donation.suggested_category)
            after = (f"If you don't choose within {hours_en(hours)}, we'll place it in {en}, where fund programmes "
                     "need it most right now.",
                     f"إن لم تختر خلال {hours_ar(hours)}، نضعه في {ar}، حيث تحتاجه برامج الصندوق أكثر الآن.")
        else:
            after = (f"If you don't choose within {hours_en(hours)}, we'll place it where fund programmes need it most.",
                     f"إن لم تختر خلال {hours_ar(hours)}، نضعه حيث تحتاجه برامج الصندوق أكثر.")
    return impact_line, choose, after


def outbox_thanks(donation, code, renewed=False):
    first = donation.donor.first_name or "friend"
    amount_en, amount_ar = money_en(donation.amount, donation.currency), money_ar(donation.amount, donation.currency)
    portal = settings.DONOR_PORTAL_URL
    before_en = before_ar = after_en = after_ar = ""
    if renewed:
        subject = "Your new Wathb Fund reference code / رقمك المرجعي الجديد في صندوق وَثْب"
        intro_en = (f"Here is your new reference code for your donation of {amount_en}. The previous code no longer "
                    "works.")
        intro_ar = f"هذا رقمك المرجعي الجديد لتبرعك بمبلغ {amount_ar}. الرقم السابق لم يعد يعمل."
    else:
        subject = "Thank you for supporting daily wages in Gaza / شكرًا لدعمك أجور اليومية في غزة"
        intro_en = (f"Thank you for your donation of {amount_en} to the Wathb Fund. It pays part of the daily wage of "
                    "workers in Gaza, through small businesses, and only for days the worker confirmed.")
        intro_ar = (f"شكرًا لتبرعك بمبلغ {amount_ar} لصندوق وَثْب. يدفع جزءًا من أجر اليومية لعمال في غزة، "
                    "عبر منشآت صغيرة، وعن الأيام التي أكّدها العامل فقط.")
        impact_line, choose, after = _thanks_lines(donation)
        before = [line for line in (impact_line, choose) if line]
        before_en = "".join(f"{en}\n\n" for en, _ in before)
        before_ar = "".join(f"{ar}\n\n" for _, ar in before)
        after_en, after_ar = f"\n{after[0]}\n", f"\n{after[1]}\n"
    body = (f"Dear {first},\n\n{intro_en}\n\n{before_en}Your reference code: {code}\n"
            f"Follow where your donation goes: {portal}\n"
            f"To sign in, open the link and enter this email and your reference code.\n{after_en}\n— The Wathb Fund\n\n"
            f"────────\n\n{donation.donor.first_name or 'عزيزنا'}،\n\n{intro_ar}\n\n{before_ar}"
            f"رقمك المرجعي: {code}\nتابع أين يذهب تبرعك: {portal}\n"
            f"للدخول افتح الرابط واكتب عنوان بريدك هذا ورقمك المرجعي.\n{after_ar}\n— صندوق وَثْب")
    return _queued(OutboxEmail.objects.create(to_email=donation.donor.email, subject=subject, body=body,
                                              kind="reference_renewed" if renewed else "donation_thanks",
                                              donation=donation))


def _queued(email):
    from fund import mailer
    mailer.queue(email)
    return email


def outbox_fallback(donation, hours=None):
    hours = fund_settings().fallback_hours if hours is None else hours
    en, ar = _labels(donation.category)
    portal = settings.DONOR_PORTAL_URL
    amount_en, amount_ar = money_en(donation.amount, donation.currency), money_ar(donation.amount, donation.currency)
    body = (f"Dear {donation.donor.first_name or 'friend'},\n\nYou did not choose a category for your donation of "
            f"{amount_en}, so after {hours_en(hours)} we placed it in {en}, where fund programmes need it most now.\n\n"
            f"You can still change it from the link until your donation is first used: {portal}\n"
            "To sign in, open the link and enter this email and your reference code.\n\n— The Wathb Fund\n\n"
            "────────\n\n"
            f"{donation.donor.first_name or 'عزيزنا'}،\n\nلم تختر فئة لتبرعك بمبلغ {amount_ar}، فوضعناه بعد {hours_ar(hours)} في {ar}، "
            "حيث تحتاجه برامج الصندوق أكثر الآن.\n\n"
            f"يمكنك تغيير الفئة من الرابط إلى أن يُستعمل تبرعك أول مرة: {portal}\n"
            "للدخول افتح الرابط واكتب عنوان بريدك هذا ورقمك المرجعي.\n\n— صندوق وَثْب")
    return _queued(OutboxEmail.objects.create(to_email=donation.donor.email, kind="category_fallback",
                                              donation=donation, subject="Your donation's category / فئة تبرعك",
                                              body=body))
