"""Fills proof_level for wages that were VERIFIED_PAID before the field existed.

Read from the audit log first (the action that made the wage paid), then from the wage's payment
declarations. A wage nothing explains gets UNKNOWN. Wages that are not VERIFIED_PAID stay empty.
"""
from django.db import migrations

AUDIT_ON_WAGE = {
    "payment_acknowledged": "WORKER_ACK",
    "admin_phone_confirmed": "ADMIN_PHONE",
    "payment_auto_acknowledged": "PROVIDER_CONFIRMED",
}
PHONE_NOTE_PREFIX = "[تأكيد هاتفي"


def proof_from_declarations(declarations):
    for declaration in declarations:  # newest first
        if declaration.status == "ACKNOWLEDGED":
            return "WORKER_ACK"
        if declaration.status == "VERIFIED":
            return "ADMIN_PHONE" if (declaration.review_notes or "").startswith(PHONE_NOTE_PREFIX) else "DISPUTE_RESOLVED"
    return None


def fill(apps, schema_editor):
    WageObligation = apps.get_model("wages", "WageObligation")
    PaymentDeclaration = apps.get_model("wages", "PaymentDeclaration")
    AuditEvent = apps.get_model("audit", "AuditEvent")

    for wage in WageObligation.objects.filter(status="VERIFIED_PAID", proof_level=""):
        declarations = list(PaymentDeclaration.objects.filter(wage_obligation=wage).order_by("-declared_at"))
        events = list(AuditEvent.objects.filter(
            model_name="WageObligation", object_id=str(wage.pk), action__in=list(AUDIT_ON_WAGE),
        ).order_by("-timestamp").values_list("action", "timestamp"))
        events += list(AuditEvent.objects.filter(
            model_name="PaymentDeclaration", object_id__in=[str(d.pk) for d in declarations], action="payment_verified",
        ).order_by("-timestamp").values_list("action", "timestamp"))
        level = None
        if events:
            action = max(events, key=lambda e: e[1])[0]
            level = "DISPUTE_RESOLVED" if action == "payment_verified" else AUDIT_ON_WAGE[action]
        level = level or proof_from_declarations(declarations) or "UNKNOWN"
        # .update(): no auto_now, and the wage's other fields stay as they were.
        WageObligation.objects.filter(pk=wage.pk).update(proof_level=level)


class Migration(migrations.Migration):

    dependencies = [
        ("wages", "0006_wage_proof_level"),
        ("audit", "0001_initial"),
    ]

    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
