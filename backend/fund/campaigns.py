"""Creating and changing a campaign: one set of rules for the admin API (fund.admin_api) and the admin web panel.

- create_campaign(data, actor): the API's rules. Both titles, a kind, a three-letter currency (upper-cased), a
  target in minor units (a whole number ≥ 0), dates as YYYY-MM-DD or empty, a Chuffed URL and campaign id, then
  the model's own checks. A new campaign is a DRAFT.
- update_campaign(campaign, data, actor): the same rules for the fields given. Two locks hold once the campaign has
  any donation: the currency (its donations are converted into it) and the Chuffed campaign id (it decides which
  webhook donations are recorded here).
- On both: a Chuffed campaign id another campaign has is refused (the webhook would record its donations on one of
  them only).
- leaves_two_unbound(...): the webhook binds an unknown Chuffed id only when exactly one LIVE campaign has none
  (fund.chuffed.webhook_campaign). Whether a change would leave two or more LIVE campaigns without an id, so their
  donations would be refused: the panel warns before saving. The webhook's rules are not changed here.
- No delete: a campaign is closed through its status (admin_actions.set_campaign_status).
Every create and edit is audited with the changed fields' old and new values.
"""
import datetime

from django.core.exceptions import ValidationError

from fund import services
from fund.models import Campaign, CampaignKind, CampaignStatus

FIELDS = ("title_ar", "title_en", "kind", "display_target", "chuffed_url", "chuffed_campaign_id", "start_date",
          "end_date", "currency")
MESSAGES = {
    "no_fund": "أنشئ مؤسسة من نوع «صندوق وَثْب» أولًا.",
    "required": "العنوانان بالعربية والإنجليزية، والنوع، والعملة (٣ أحرف) مطلوبة.",
    "dates": "التواريخ بصيغة YYYY-MM-DD.",
    "invalid": "تحقق من البيانات.",
}
FIELD_MESSAGES = {
    "currency_locked": "لا تتغيّر عملة حملة لها تبرعات.",
    "id_locked": "لا يتغيّر رقم حملة Chuffed لحملة لها تبرعات: هو ما يربط تبرعات الويب هوك بها.",
    "id_taken": "رقم حملة Chuffed هذا لحملة أخرى.",
}


class CampaignError(Exception):
    """code: MESSAGES or "invalid"; errors: {field: message} for "invalid" (field codes in codes)."""

    def __init__(self, code, errors=None, codes=None):
        super().__init__(code)
        self.code, self.errors, self.codes = code, errors or {}, codes or {}

    @property
    def detail(self):
        return MESSAGES[self.code]


def fund_institution():
    from programmes.models import Institution, InstitutionKind
    return Institution.objects.filter(kind=InstitutionKind.WATHB_FUND).order_by("pk").first()


def _date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime.date):
        return value
    try:
        return datetime.date.fromisoformat(value)
    except (TypeError, ValueError):
        raise CampaignError("dates")


def _parse(data, current=None):
    """{field: value} for the fields in data (all of them when creating), checked as the API checks them."""
    creating = current is None
    values = {}
    if creating or "title_ar" in data or "title_en" in data:
        for f in ("title_ar", "title_en"):
            if creating or f in data:
                values[f] = str(data.get(f) or "").strip()[:200]
                if not values[f]:
                    raise CampaignError("required")
    if creating or "kind" in data:
        values["kind"] = data.get("kind") or CampaignKind.PILOT
        if values["kind"] not in CampaignKind.values:
            raise CampaignError("required")
    if creating or "currency" in data:
        values["currency"] = str(data.get("currency") or "USD").upper()
        if len(values["currency"]) != 3:
            raise CampaignError("required")
    if creating or "display_target" in data:
        target = data.get("display_target") or 0
        if not isinstance(target, int) or isinstance(target, bool) or target < 0:
            raise CampaignError("required")
        values["display_target"] = target
    for f in ("start_date", "end_date"):
        if creating or f in data:
            values[f] = _date(data.get(f))
    if creating or "chuffed_url" in data:
        values["chuffed_url"] = str(data.get("chuffed_url") or "").strip()
    if creating or "chuffed_campaign_id" in data:
        values["chuffed_campaign_id"] = str(data.get("chuffed_campaign_id") or "").strip()[:64]
    return values


def _id_taken(campaign_id, exclude=None):
    if not campaign_id:
        return False
    others = Campaign.objects.filter(chuffed_campaign_id=campaign_id)
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    return others.exists()


def _check(campaign, codes):
    try:
        campaign.full_clean()
    except ValidationError as exc:
        errors = dict(getattr(exc, "message_dict", {}))
        for field, code in codes.items():
            errors[field] = [FIELD_MESSAGES[code]]
        raise CampaignError("invalid", errors, codes)
    if codes:
        raise CampaignError("invalid", {f: [FIELD_MESSAGES[c]] for f, c in codes.items()}, codes)


def _shown(value):
    return "" if value is None else str(value)


def create_campaign(data, actor):
    """The new campaign (a DRAFT), or CampaignError."""
    fund = fund_institution()
    if fund is None:
        raise CampaignError("no_fund")
    values = _parse(data)
    campaign = Campaign(fund=fund, **values)
    _check(campaign, {"chuffed_campaign_id": "id_taken"} if _id_taken(values["chuffed_campaign_id"]) else {})
    campaign.save()
    services.audit(actor, "fund_campaign_created", "Campaign", campaign.pk, currency=campaign.currency,
                   kind=campaign.kind, changes={f: ["", _shown(getattr(campaign, f))] for f in FIELDS})
    return campaign


def locked_fields(campaign):
    """What does not change now: the currency and the Chuffed id once the campaign has any donation."""
    return ["currency", "chuffed_campaign_id"] if campaign.pk and campaign.donations.exists() else []


def update_campaign(campaign, data, actor):
    """The changes ({field: [old, new]}) after saving, or CampaignError. Fields not in data stay as they are."""
    values = _parse({k: v for k, v in data.items() if k in FIELDS}, current=campaign)
    locked = locked_fields(campaign)
    codes = {}
    for field, code in (("currency", "currency_locked"), ("chuffed_campaign_id", "id_locked")):
        if field in locked and field in values and values[field] != getattr(campaign, field):
            codes[field] = code
    new_id = values.get("chuffed_campaign_id", campaign.chuffed_campaign_id)
    if "chuffed_campaign_id" not in codes and new_id != campaign.chuffed_campaign_id \
            and _id_taken(new_id, exclude=campaign):  # only a new id: an id shared before this rule still edits
        codes["chuffed_campaign_id"] = "id_taken"
    changes = {f: [_shown(getattr(campaign, f)), _shown(v)] for f, v in values.items() if getattr(campaign, f) != v}
    for f, v in values.items():
        setattr(campaign, f, v)
    try:
        _check(campaign, codes)
    except CampaignError:
        campaign.refresh_from_db()
        raise
    if changes:
        campaign.save(update_fields=list(changes))
        services.audit(actor, "fund_campaign_updated", "Campaign", campaign.pk, changes=changes)
    return changes


def leaves_two_unbound(campaign=None, status=None, chuffed_campaign_id=None):
    """Whether, after this change (a new campaign when campaign is None), this campaign would be one of two or more
    LIVE campaigns with no Chuffed id: the webhook then binds none of them, and donations to a new Chuffed campaign
    are refused."""
    unbound = set(Campaign.objects.filter(status=CampaignStatus.LIVE, chuffed_campaign_id="")
                  .values_list("pk", flat=True))
    key = campaign.pk if campaign is not None and campaign.pk else "new"
    unbound.discard(key)
    after_status = status if status is not None else (campaign.status if campaign else CampaignStatus.DRAFT)
    after_id = chuffed_campaign_id if chuffed_campaign_id is not None else (
        campaign.chuffed_campaign_id if campaign else "")
    if after_status != CampaignStatus.LIVE or after_id:
        return False
    return len(unbound) + 1 >= 2
