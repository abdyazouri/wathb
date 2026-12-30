"""Placements, phase 2 (docs/PLACEMENTS.md, section 8): the link from a generated day to its seat. Additive: nullable,
empty for every existing opportunity."""
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("jobs", "0012_category"),
        ("placements", "0002_placements_seats"),
    ]

    operations = [
        migrations.AddField(
            model_name="joblisting", name="placement_seat",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                    related_name="day_listings", to="placements.placementseat"),
        ),
        migrations.AddConstraint(
            model_name="joblisting",
            constraint=models.UniqueConstraint(condition=models.Q(("placement_seat__isnull", False)),
                                               fields=("placement_seat", "work_date"),
                                               name="one_generated_day_per_seat_and_date"),
        ),
    ]
