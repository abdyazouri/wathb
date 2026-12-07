"""Chuffed intake: the signed webhook and the «Donation Data» CSV export.

Webhook (docs.chuffed.org «Adding a Webhook to your Campaign»): a POST with the donation as JSON and a `Signature`
header, the HMAC-SHA256 of the raw body with the campaign's signing secret, in hex. The only event today is
donation.payment.confirmed. Answer 2xx within 10 seconds or Chuffed retries (5 attempts); the same donation id
twice is a no-op.

The developer portal's payload schema could not be read when this was written, so the parser is defensive: it
finds the donation, the donor and the amounts under the usual names and nestings (see fund/tests fixtures), and
plain numbers are taken as whole units of the currency unless the key says cents. Only the donation id, campaign
id, amounts, currencies, date, donor email and first name, and a category answer are read; address, phone and
everything else are ignored and never stored. The raw payload is never stored either.
"""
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
EVENT = "donation.payment.confirmed"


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


# ── signature ───────────────────────────────────────────────────────────────────

def signature(raw_body, secret):
    return hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()


def valid_signature(raw_body, header):
    secret = settings.CHUFFED_WEBHOOK_SECRET
    if not secret or not header:
        return False
    return hmac.compare_digest(signature(raw_body, secret), header.strip().lower())


# ── parsing helpers ─────────────────────────────────────────────────────────────

def _get(d, *keys):
    """The first present, non-empty value among keys (case-insensitive, also camelCase) of dict d."""
    if not isinstance(d, dict):
        return None
    lowered = {str(k).lower().replace("_", ""): v for k, v in d.items()}
    for key in keys:
        v = lowered.get(key.lower().replace("_", ""))
        if v not in (None, "", [], {}):
            return v
    return None


def to_minor(value, currency="", cents=False):
    """25 / "25.00" / "$1,025.50" / {"amount": …} → minor units; None when it is not an amount."""
    if isinstance(value, dict):
        cents = cents or any("cent" in str(k).lower() or "minor" in str(k).lower() for k in value)
        value = _get(value, "amount_cents", "cents", "minor", "amount", "value", "total")
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if cents else value * 100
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
    if number < 0:
        return None
    if cents:
        return int(number)
    return int((number * (1 if currency in services.ZERO_DECIMAL else 100)).to_integral_value())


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


def _category_from(container):
    """Custom fields / questions / perk answers: a field whose label mentions the category."""
    for key in ("custom_fields", "customfields", "custom", "fields", "answers", "questions", "metadata", "meta"):
        value = _get(container, key)
        if isinstance(value, dict):
            for label, answer in value.items():
                if "categor" in str(label).lower() or "فئة" in str(label):
                    found = to_category(answer if isinstance(answer, str) else _get(answer, "value", "answer") or "")
                    if found:
                        return found
        elif isinstance(value, list):
            for item in value:
                if not isinstance(item, dict):
                    continue
                label = str(_get(item, "label", "name", "question", "key", "title") or "")
                if "categor" in label.lower() or "فئة" in label:
                    found = to_category(_get(item, "value", "answer", "response") or "")
                    if found:
                        return found
    direct = _get(container, "category", "perk_answer", "perk")
    return to_category(direct if isinstance(direct, str) else "")


def parse(payload, campaign_currency=""):
    """The donation inside a webhook payload, or None when it lacks an id, an email or an amount."""
    if not isinstance(payload, dict):
        return None
    candidates = [payload]
    for key in ("data", "donation", "payload", "object", "resource"):
        inner = _get(payload, key)
        if isinstance(inner, dict):
            candidates.append(inner)
            for key2 in ("donation", "object", "attributes"):
                deeper = _get(inner, key2)
                if isinstance(deeper, dict):
                    candidates.append(deeper)
    donation = next((c for c in reversed(candidates)
                     if _get(c, "id", "donation_id", "uuid") and _get(c, "amount", "amount_cents", "donation_amount",
                                                                       "total", "value")), None)
    if donation is None:
        return None
    donor = next((v for v in (_get(donation, "donor", "supporter", "user", "customer", "contact"),
                              _get(payload, "donor", "supporter"))
                  if isinstance(v, dict)), donation)
    email = _get(donor, "email", "email_address", "donor_email") or _get(donation, "email", "donor_email")
    amount_raw = _get(donation, "amount_cents", "amountcents")
    cents = amount_raw is not None
    if amount_raw is None:
        amount_raw = _get(donation, "amount", "donation_amount", "total", "value")
    amount_obj = amount_raw if isinstance(amount_raw, dict) else {}
    currency = str(_get(donation, "currency", "currency_code") or _get(amount_obj, "currency", "currency_code")
                   or campaign_currency or "").upper()[:3]
    amount = to_minor(amount_raw, currency, cents=cents)
    if not email or amount is None or not currency:
        return None
    converted_raw = _get(donation, "converted_amount_cents")
    converted = to_minor(converted_raw, campaign_currency, cents=True) if converted_raw is not None else \
        to_minor(_get(donation, "converted_amount", "amount_converted", "campaign_amount", "converted"),
                 campaign_currency)
    first = _get(donor, "first_name", "firstname", "given_name") or ""
    if not first:
        full = _get(donor, "name", "full_name") or ""
        first = str(full).split()[0] if str(full).split() else ""
    campaign = _get(donation, "campaign_id", "campaign") or _get(payload, "campaign_id", "campaign")
    if isinstance(campaign, dict):
        campaign = _get(campaign, "id", "slug")
    return Parsed(
        donation_id=str(_get(donation, "id", "donation_id", "uuid")), campaign_id=str(campaign or ""),
        amount=amount, currency=currency, converted_amount=converted,
        donated_at=to_datetime(_get(donation, "confirmed_at", "paid_at", "created_at", "donated_at", "date",
                                    "timestamp")) or timezone.now(),
        email=str(email).strip().lower(), first_name=str(first).strip()[:100],
        category=_category_from(donation) or _category_from(payload))


# ── intake ──────────────────────────────────────────────────────────────────────

def campaign_for(campaign_id):
    if campaign_id:
        found = Campaign.objects.filter(chuffed_campaign_id=campaign_id).first()
        if found:
            return found
    live = list(Campaign.objects.filter(status=CampaignStatus.LIVE)[:2])
    return live[0] if len(live) == 1 else None


def record(parsed, campaign, source, actor=None):
    """Creates the donation (a known Chuffed id is a no-op: returns (existing, False)), the donor, the category the
    donor chose, the reference code and its thank-you email."""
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
                category=parsed.category, category_source=CategorySource.DONOR if parsed.category else "")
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
    except (UnicodeDecodeError, ValueError):
        return 400, "invalid_json"
    event = _get(payload, "event", "type", "event_type", "name") if isinstance(payload, dict) else None
    if isinstance(event, str) and event != EVENT:
        return 200, "ignored_event"
    live = Campaign.objects.filter(status=CampaignStatus.LIVE).first()
    parsed = parse(payload, live.currency if live else "")
    if parsed is None:
        logger.warning("Chuffed webhook: no donation found in the payload")
        services.audit(actor, "fund_webhook_unparsed", "Donation", "")
        return 400, "unparsed"
    campaign = campaign_for(parsed.campaign_id)
    if campaign is None:
        services.audit(actor, "fund_webhook_no_campaign", "Donation", "", chuffed_donation_id=parsed.donation_id)
        return 400, "no_campaign"
    donation, created = record(parsed, campaign, source, actor)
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
        amount = to_minor(col(row, "donation"), currency)
        donation_id = col(row, "id")
        email = col(row, "email")
        if not donation_id or amount is None or "@" not in email:
            summary["invalid_rows"].append(number)
            continue
        converted = to_minor(col(row, "converted amount"), campaign.currency)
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
