from audit.models import AuditEvent
from yawmiyati.request_ip import client_ip  # noqa: F401 (the one client_ip; imported from here across the apps)


def log(request, action, user=None, **details):
    """Every observer sign-in, failed attempt, page view and export goes to the immutable audit log."""
    AuditEvent.objects.create(
        actor=user if user is not None else (request.user if request.user.is_authenticated else None),
        action=action,
        model_name="Observer",
        object_id=str(user.pk if user is not None else getattr(request.user, "pk", "") or ""),
        details=details,
        ip_address=client_ip(request),
    )
