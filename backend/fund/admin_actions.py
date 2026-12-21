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
