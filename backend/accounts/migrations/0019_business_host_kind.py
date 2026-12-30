"""Placements, phase 1 (docs/PLACEMENTS.md, section 6): the kind of host a business is. Additive; every existing
business is backfilled to PRIVATE_BUSINESS."""
from django.db import migrations, models

CHOICES = [("PRIVATE_BUSINESS", "منشأة خاصة"), ("COMPANY", "شركة"), ("PROFESSIONAL_OFFICE", "مكتب مهني"),
           ("ASSOCIATION", "جمعية"), ("MUNICIPALITY", "بلدية"), ("PUBLIC_BODY", "جهة حكومية"), ("OTHER", "أخرى")]


def backfill(apps, schema_editor):
    BusinessProfile = apps.get_model("accounts", "BusinessProfile")
    BusinessProfile.objects.exclude(host_kind="PRIVATE_BUSINESS").update(host_kind="PRIVATE_BUSINESS")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0018_session_version")]

    operations = [
        migrations.AddField(
            model_name="businessprofile", name="host_kind",
            field=models.CharField(choices=CHOICES, db_default="PRIVATE_BUSINESS", default="PRIVATE_BUSINESS",
                                   max_length=20),
        ),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
