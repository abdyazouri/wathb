"""Chuffed intake: the signed webhook and the «Donation Data» CSV export.

Webhook (dev-portal.chuffed.org/guide/webhooks.html, docs.chuffed.org «Adding a Webhook to your Campaign»): a POST
of a JSON object with one top-level key, `data`, when a donation's payment is confirmed (the body has no event
field). In `data`: `id` (uint), `created_at` (ISO 8601, UTC), the money objects `donation`, `total` and
`donation_converted` as {"amount": <integer, minor units>, "currency": "<code>"}, `recurring…`, `payment_type`,
`payment_vendor`, `visibility`, `recipient`, `campaign` {id, title}, `identity` {email, first_name, last_name,
address, phone, subscriptions}, and `perk` (null or {title, multiplier, answer}).

- The `Signature` header is the HMAC-SHA256 of the raw body with the signing secret; hex or base64 are accepted
  (the page does not say which), compared in constant time.
- Amounts are minor units and must be integers: anything else is refused (400) and logged, never guessed.
- Answer 2xx within 10 seconds or Chuffed retries (5 attempts); the same donation id twice is a no-op.
- Only the id, campaign id and title, `donation` and `donation_converted`, `created_at`, the email and first name,
  and the perk (for the category) are read. Address, phone, last name and the raw payload are never stored.
- Webhooks are set per Chuffed campaign, and the partner's account has other campaigns: a payload is recorded only
  on the Campaign whose chuffed_campaign_id it carries (see webhook_campaign; the first one binds).

CSV: a human-readable export; amounts are whole units («12.95») converted exactly (Decimal) to minor units.
"""
import base64
import csv
import datetime
import hashlib
import hmac
import io
import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from fund import services
from fund.models import Campaign, CampaignStatus, CategorySource, Donation, DonationSource

logger = logging.getLogger(__name__)


class ParseError(Exception):
    """A webhook body that is not a donation we can record without guessing (the reason code is logged)."""


@dataclass
class Parsed:
    donation_id: str
    campaign_id: str
    amount: int  # minor units of currency
    currency: str
    converted_amount: object  # minor units of the campaign currency, or None
    donated_at: datetime.datetime
    email: str
    first_name: str
    category: str
    campaign_title: str = ""  # only for the audit when it binds or matches nothing


# ── signature ───────────────────────────────────────────────────────────────────

def signature(raw_body, secret):
    """The hex form (the demo signs this way)."""
    return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


def valid_signature(raw_body, header):
    """The Signature header against the HMAC-SHA256 of the raw body, as hex or base64, in constant time."""
    secret = settings.CHUFFED_WEBHOOK_SECRET
    value = (header or "").strip()
    if not secret or not value:
        return False
    if value.lower().startswith("sha256="):
        value = value[7:]
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    candidates = (digest.hex(), base64.b64encode(digest).decode(), base64.urlsafe_b64encode(digest).decode())
    hex_ok = hmac.compare_digest(candidates[0], value.lower())
    b64_ok = hmac.compare_digest(candidates[1], value) | hmac.compare_digest(candidates[2], value) | \
        hmac.compare_digest(candidates[1].rstrip("="), value) | hmac.compare_digest(candidates[2].rstrip("="), value)
    return bool(hex_ok | b64_ok)


# ── parsing helpers ─────────────────────────────────────────────────────────────

def whole_units_to_minor(value, currency=""):
    """A human-readable amount in whole units («12.95», «$1,025.50», «40») → minor units, exactly (Decimal, never
    float); None when it is not an amount."""
    if value is None or isinstance(value, bool):
        return None
    text = re.sub(r"[^\d.,\-]", "", str(value))
    if text.count(",") and text.count("."):
        text = text.replace(",", "")
    elif text.count(",") == 1 and len(text.split(",")[1]) in (1, 2):
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        number = Decimal(text)
    except InvalidOperation:
        return None
    minor = number * (1 if currency in services.ZERO_DECIMAL else 100)
    if number < 0 or minor != minor.to_integral_value():
        return None
    return int(minor)


def money_minor(value, field):
    """A webhook money object {"amount": <integer minor units>, "currency"} → (amount, currency). A non-integer
    amount raises: units are never guessed."""
    if not isinstance(value, dict):
        raise ParseError(f"{field}_missing")
    amount = value.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise ParseError(f"{field}_amount_not_integer")
    currency = str(value.get("currency") or "").strip().upper()
    if len(currency) != 3:
        raise ParseError(f"{field}_currency_missing")
    return amount, currency


def to_datetime(value):
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 10**11 else value
        return datetime.datetime.fromtimestamp(seconds, tz=datetime.timezone.utc)
    text = str(value).strip()
    try:
        parsed = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %I:%M %p",
                    "%d/%m/%Y", "%Y-%m-%d"):
            try:
                parsed = datetime.datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=datetime.timezone.utc)


CATEGORY_WORDS = {
    "LOADING": ("loading", "تحميل"), "CLEANING": ("cleaning", "تنظيف"), "CONSTRUCTION": ("construction", "بناء"),
    "AGRICULTURE": ("agriculture", "farming", "زراعة"), "DELIVERY": ("delivery", "توصيل"),
    "FOOD": ("food", "kitchen", "restaurant", "مطاعم", "مطابخ"), "RETAIL": ("retail", "shop", "محلات"),
}


def to_category(value):
    """A donor's answer («Construction», «بناء وترميم», "CONSTRUCTION") → a JobCategory value, or ""."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if text.upper() in CATEGORY_WORDS or text.upper() == "OTHER":
        return text.upper()
    lowered = text.lower()
    for code, words in CATEGORY_WORDS.items():
        if any(w in lowered for w in words):
            return code
    return ""


def parse(payload):
    """The donation in a webhook body ({"data": {...}}). Raises ParseError with a reason code."""
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict):
        raise ParseError("no_data")
    donation_id = data.get("id")
    if isinstance(donation_id, bool) or not isinstance(donation_id, (int, str)) or not str(donation_id).strip():
        raise ParseError("no_id")
    amount, currency = money_minor(data.get("donation"), "donation")
    converted = None
    if data.get("donation_converted") is not None:
        converted, _ = money_minor(data.get("donation_converted"), "donation_converted")
    identity = data.get("identity") if isinstance(data.get("identity"), dict) else {}
    email = str(identity.get("email") or "").strip().lower()
    if "@" not in email:
        raise ParseError("no_email")
    campaign = data.get("campaign") if isinstance(data.get("campaign"), dict) else {}
    perk = data.get("perk") if isinstance(data.get("perk"), dict) else {}
    category = to_category(perk.get("answer") or "") or to_category(perk.get("title") or "")
    return Parsed(
        donation_id=str(donation_id).strip(), campaign_id=str(campaign.get("id") or "").strip()[:64], amount=amount,
        currency=currency, converted_amount=converted,
        donated_at=to_datetime(data.get("created_at")) or timezone.now(),
        email=email, first_name=str(identity.get("first_name") or "").strip()[:100], category=category,
        campaign_title=str(campaign.get("title") or "").strip()[:200])


# ── intake ──────────────────────────────────────────────────────────────────────

def webhook_campaign(parsed, actor=None):
    """The Campaign a webhook donation belongs to, or None. Call inside a transaction (the binding is saved with the
    donation).

    - A campaign id that a Campaign has: that Campaign.
    - A campaign id that none has: the only LIVE Campaign with no chuffed_campaign_id is bound to it (audited); with
      none or several, None. Never the single LIVE campaign: another campaign in the partner's account that got our
      URL and secret would otherwise be recorded as ours.
    - No campaign id: the single LIVE campaign, as before.
    """
    campaign_id = parsed.campaign_id
    if not campaign_id:
        live = list(Campaign.objects.filter(status=CampaignStatus.LIVE)[:2])
        return live[0] if len(live) == 1 else None
    found = Campaign.objects.filter(chuffed_campaign_id=campaign_id).first()
    if found:
        return found
    unbound = list(Campaign.objects.select_for_update()
                   .filter(status=CampaignStatus.LIVE, chuffed_campaign_id="")[:2])
    found = Campaign.objects.filter(chuffed_campaign_id=campaign_id).first()  # bound meanwhile by the same campaign
    if found or len(unbound) != 1:
        return found
    campaign = unbound[0]
    campaign.chuffed_campaign_id = campaign_id
    campaign.save(update_fields=["chuffed_campaign_id"])
    services.audit(actor, "fund_campaign_bound", "Campaign", campaign.pk, chuffed_campaign_id=campaign_id,
                   chuffed_campaign_title=parsed.campaign_title)
    return campaign


def record(parsed, campaign, source, actor=None):
    """Creates the donation (a known Chuffed id is a no-op: returns (existing, False)), the donor, the category the
    donor chose (or, without one, the neediest category as its suggested_category), the reference code and its
    thank-you email."""
    existing = Donation.objects.filter(chuffed_donation_id=parsed.donation_id).first()
    if existing is not None:
        return existing, False
    converted = parsed.converted_amount
    if converted is None and parsed.currency == campaign.currency:
        converted = parsed.amount
    try:
        with transaction.atomic():
            donation = Donation.objects.create(
                campaign=campaign, chuffed_donation_id=parsed.donation_id, source=source, amount=parsed.amount,
                currency=parsed.currency, converted_amount=converted, donated_at=parsed.donated_at,
                donor=services.donor_for(parsed.email, parsed.first_name),
                category=parsed.category, category_source=CategorySource.DONOR if parsed.category else "",
                suggested_category="" if parsed.category else (services.neediest_category() or ""))
            services.audit(actor, "fund_donation_received", "Donation", donation.pk, source=source,
                           amount=donation.amount, currency=donation.currency, campaign_id=campaign.pk,
                           category=donation.category)
            services.issue_reference(donation, actor)
    except IntegrityError:  # the same id arrived twice at once
        return Donation.objects.get(chuffed_donation_id=parsed.donation_id), False
    return donation, True


def handle_webhook(raw_body, signature_header, source=DonationSource.WEBHOOK, actor=None):
    """(HTTP status, short reason). Never raises for a bad request."""
    if not settings.CHUFFED_WEBHOOK_SECRET:
        logger.error("Chuffed webhook refused: CHUFFED_WEBHOOK_SECRET is not set")
        return 503, "not_configured"
    if not valid_signature(raw_body, signature_header):
        return 401, "signature_mismatch"
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        parsed = parse(payload)
    except (UnicodeDecodeError, ValueError):
        logger.warning("Chuffed webhook refused: the body is not JSON")
        return 400, "invalid_json"
    except ParseError as exc:
        logger.warning("Chuffed webhook refused: %s", exc)  # a reason code only, never the payload
        services.audit(actor, "fund_webhook_unparsed", "Donation", "", reason=str(exc))
        return 400, str(exc)
    with transaction.atomic():
        campaign = webhook_campaign(parsed, actor)
        if campaign is not None:
            _, created = record(parsed, campaign, source, actor)
    if campaign is None:
        services.audit(actor, "fund_webhook_no_campaign", "Donation", "", chuffed_donation_id=parsed.donation_id,
                       chuffed_campaign_id=parsed.campaign_id, chuffed_campaign_title=parsed.campaign_title)
        return 400, "no_campaign"
    return 200, "created" if created else "duplicate"


# ── CSV («Donation Data» export) ────────────────────────────────────────────────

def import_csv(text, campaign, actor=None):
    """Idempotent on the ID column; columns are found by header name. A known ID only gets its converted amount
    filled if it had none. Address, phone and custom fields other than a category are never read."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    headers = {(h or "").strip().lower(): h for h in (reader.fieldnames or [])}

    def col(row, *names):
        for n in names:
            h = headers.get(n)
            if h is not None and (row.get(h) or "").strip():
                return row[h].strip()
        return ""

    if "id" not in headers or "email" not in headers or "donation" not in headers:
        raise services.FundError("csv_columns")
    category_headers = [h for key, h in headers.items() if "categor" in key or "فئة" in key or key == "perk answer"]
    summary = {"created": 0, "existing": 0, "updated": 0, "invalid_rows": []}
    for number, row in enumerate(reader, start=2):
        currency = (col(row, "currency") or campaign.currency).upper()[:3]
        amount = whole_units_to_minor(col(row, "donation"), currency)
        donation_id = col(row, "id")
        email = col(row, "email")
        if not donation_id or amount is None or "@" not in email:
            summary["invalid_rows"].append(number)
            continue
        converted = whole_units_to_minor(col(row, "converted amount"), campaign.currency)
        existing = Donation.objects.filter(chuffed_donation_id=donation_id).first()
        if existing is not None:
            if existing.converted_amount is None and converted is not None:
                existing.converted_amount = converted
                existing.save(update_fields=["converted_amount"])
                services.audit(actor, "fund_donation_converted_filled", "Donation", existing.pk, converted=converted)
                summary["updated"] += 1
            else:
                summary["existing"] += 1
            continue
        category = next((c for c in (to_category(row.get(h) or "") for h in category_headers) if c), "")
        parsed = Parsed(donation_id=donation_id, campaign_id="", amount=amount, currency=currency,
                        converted_amount=converted,
                        donated_at=to_datetime(col(row, "date (utc)")) or to_datetime(col(row, "date")) or timezone.now(),
                        email=email.lower(), first_name=col(row, "first name")[:100], category=category)
        _, created = record(parsed, campaign, DonationSource.CSV, actor)
        summary["created" if created else "existing"] += 1
    services.audit(actor, "fund_csv_imported", "Campaign", campaign.pk, created=summary["created"],
                   existing=summary["existing"], updated=summary["updated"], invalid=len(summary["invalid_rows"]))
    return summary
