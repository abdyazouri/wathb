"""The admin's actions on observer accounts, as functions the API (observers/api.py) and the admin web panel
(adminweb/institutions.py) both call, so each writes the same audit event with the same fields. A set-password link
is returned to the caller once and never stored or logged."""
from django.db import transaction

from audit.models import AuditEvent
from observers.services import create_observer
from observers.tokens import set_password_link


def audit(actor, action, profile, ip=None, **details):
    AuditEvent.objects.create(actor=actor, action=action, model_name="ObserverProfile", object_id=str(profile.pk),
                              details=details, ip_address=ip)


def create(d, actor, ip=None):
    """d: ObserverCreateSerializer's validated data. Returns (profile, link); ValueError when the email is taken."""
    profile, link = create_observer(
        name=d["name"], organisation=d["organisation"], email=d["email"], level=d["level"],
        language=d["language"], expires_at=d["expires_at"], business_ids=d["business_ids"] or None,
        start_date=d.get("start_date"), end_date=d.get("end_date"), created_by=actor,
    )
    audit(actor, "observer_created", profile, ip, level=profile.level, language=profile.language,
          expires_at=str(profile.expires_at), all_businesses=profile.scope.all_businesses)
    return profile, link


def update(profile, d, actor, ip=None):
    """d: ObserverUpdateSerializer's validated data (expires_at, level, is_active), not empty."""
    changes = {}
    with transaction.atomic():
        if "expires_at" in d:
            changes["expires_at"] = [str(profile.expires_at), str(d["expires_at"])]
            profile.expires_at = d["expires_at"]
        if "level" in d:
            changes["level"] = [profile.level, d["level"]]
            profile.level = d["level"]
        profile.save()
        if "is_active" in d:
            changes["is_active"] = [profile.user.is_active, d["is_active"]]
            profile.user.is_active = d["is_active"]  # inactive: signed out on the next request
            profile.user.save(update_fields=["is_active"])
    audit(actor, "observer_updated", profile, ip, changes=changes)
    return profile


def new_link(profile, actor, ip=None):
    audit(actor, "observer_link_issued", profile, ip)
    return set_password_link(profile.user)
