"""The fund admin's actions whose audit was written in the API views (fund/admin_api.py), as functions the API and
the admin web panel (adminweb/fund.py) both call, so each writes the same audit event with the same fields. The others
(record_direct, reverse_direct, set_category, issue_reference, record_transfer, weekly.run_check) are already in
fund.services and fund.weekly."""
from fund import mailer, services
from fund.models import CampaignStatus, OutboxStatus

# GET/PATCH settings/: (field, lowest, highest).
SETTINGS_FIELDS = (("fee_percent", 0, 50), ("fallback_hours", 1, 168), ("estimated_rate_agorot", 0, 100_000))


class SettingsError(ValueError):
    def __init__(self, field, low, high):
        super().__init__(f"{field} من {low} إلى {high}.")
        self.field, self.low, self.high = field, low, high


def set_campaign_status(campaign, new, actor):
    if new not in CampaignStatus.values:
        raise services.FundError("bad_status")
    old, campaign.status = campaign.status, new
    campaign.save(update_fields=["status"])
    services.audit(actor, "fund_campaign_status", "Campaign", campaign.pk, before=old, after=new)
    return campaign


def can_resend(email):
    """Only an email that failed, and not one a newer reference code replaced."""
    return email.status == OutboxStatus.FAILED and email.last_error != mailer.SUPERSEDED


def resend_email(email, actor):
    """«إرسال مرة أخرى»: raises FundError("not_resendable") or mailer.NotConfigured."""
    if not can_resend(email):
        raise services.FundError("not_resendable")
    email = mailer.resend(email)
    services.audit(actor, "fund_email_resent", "OutboxEmail", email.pk, status=email.status)
    return email


def send_test_email(to, actor):
    """«رسالة تجريبية» to a valid address (raises django's ValidationError): (ok, message, provider's answer). The
    address is neither stored nor logged."""
    from django.core.validators import validate_email
    validate_email(to)
    ok, message, answer = mailer.send_test(to)
    services.audit(actor, "fund_test_email", "OutboxEmail", "", ok=ok)
    return ok, message, answer


def settings_values(s):
    return {field: getattr(s, field) for field, _, _ in SETTINGS_FIELDS}


def change_settings(values, actor):
    """values: some of SETTINGS_FIELDS, each a whole number in its range (else SettingsError, nothing saved)."""
    s = services.fund_settings()
    before = settings_values(s)
    for field, low, high in SETTINGS_FIELDS:
        if field in values:
            value = values[field]
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise SettingsError(field, low, high)
    for field, _, _ in SETTINGS_FIELDS:
        if field in values:
            setattr(s, field, values[field])
    s.save()
    after = settings_values(s)
    services.audit(actor, "fund_settings_changed", "FundSettings", s.pk, before=before, after=after)
    return s


# ── daily support payments (fund.daily) ─────────────────────────────────────────

DAILY_FILE_HEADER = ["key", "date", "programme", "business_id", "business", "confirmed_workers", "counted_workers",
                     "rate_ils", "amount_ils", "wallet", "wallet_provider", "note", "payer"]


class ResolveError(Exception):
    """not_found (no «لم يصلني» payment), notes (none written), already (resolved before)."""


def daily_programmes(programme_id=None):
    """The programmes paid day by day, or the one asked for among them."""
    from programmes import payout
    from programmes.models import Programme
    rows = Programme.objects.filter(payout.daily_paid_q())
    return rows.filter(pk=programme_id) if programme_id else rows


def daily_ready_file(programmes, start, end, actor):
    """GET daily/ready.csv: the business-days «جاهز للدفع», one line each, for paying from Wathb's wallet: support
    wallet and provider, the confirmed and counted workers (counts only) and the rate. No worker names or phones. The
    download is audited, never with the wallets. Returns (filename, CSV text with its BOM)."""
    import io
    from fund import daily
    from programmes import payout
    from programmes.payout import shekels
    from yawmiyati import csv_safe
    days = [d for d in daily.business_days(programmes, start, end) if d.state == "READY"]
    out = io.StringIO()
    rows = []
    for d in sorted(days, key=lambda d: (d.date, d.programme.pk, d.business.pk)):
        wallet = d.business.support_wallet
        note = "over_reserve" if daily.over_reserve(d) else ("" if wallet else "no_wallet")
        rows.append([d.key, d.date.isoformat(), d.programme.name, d.business.pk, d.business.legal_name,
                     d.confirmed, d.counted, shekels(d.rate), shekels(d.amount), wallet or "",
                     d.business.support_wallet_provider if wallet else "", note,
                     "wathb_pays" if payout.wathb_pays(d.programme) else "fund"])
    csv_safe.write(out, DAILY_FILE_HEADER, rows)
    services.audit(actor, "fund_daily_file_downloaded", "DailyPayment", "", start=start.isoformat(),
                   end=end.isoformat(), rows=len(days))
    return f"wathb-fund-daily-{start}-{end}.csv", "﻿" + out.getvalue()


def resolve_daily_issue(pk, notes, actor, ip=None):
    """«تم الحل»: the admin closes a «لم يصلني» after talking to both sides. Audited; the payment itself does not
    change. Returns the payment, or raises ResolveError."""
    from django.db import transaction
    from django.utils import timezone
    from fund.models import DailyPayment
    from programmes.models import BusinessConfirmation
    notes = str(notes or "").strip()
    with transaction.atomic():
        payment = DailyPayment.objects.select_for_update().filter(
            pk=pk, business_status=BusinessConfirmation.NOT_RECEIVED).first()
        if payment is None:
            raise ResolveError("not_found")
        if not notes:
            raise ResolveError("notes")
        if payment.admin_resolved_at:
            raise ResolveError("already")
        payment.admin_resolved_at = timezone.now()
        payment.admin_resolution_notes = notes[:1000]
        payment.save(update_fields=["admin_resolved_at", "admin_resolution_notes"])
        services.audit(actor, "daily_support_issue_resolved", "DailyPayment", payment.pk, ip=ip, notes=notes[:200])
    return payment
