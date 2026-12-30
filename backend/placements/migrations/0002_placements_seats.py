"""Placements, phase 2 (docs/PLACEMENTS.md, section 8): placements, applications and seats. New tables only."""
import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("accounts", "0019_business_host_kind"),
        ("programmes", "0009_placement_settings"),
        ("placements", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Placement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("title", models.CharField(max_length=300)),
                ("description", models.TextField(blank=True, default="")),
                ("category", models.CharField(default="OTHER", help_text="A jobs.Category code.", max_length=20)),
                ("location_address", models.CharField(blank=True, default="", max_length=500)),
                ("location_city", models.CharField(blank=True, default="", max_length=100)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("working_weekdays", models.JSONField(default=list, help_text="Python weekdays (0 Monday .. 6 Sunday) worked each week.")),
                ("start_time", models.TimeField()),
                ("end_time", models.TimeField()),
                ("daily_wage", models.PositiveBigIntegerField(help_text="Agorot, per work day.")),
                ("seat_count", models.PositiveSmallIntegerField(
                    default=1, help_text="How many workers the placement takes (its seats).",
                    validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(200)])),
                ("status", models.CharField(
                    choices=[("DRAFT", "مسودة"), ("PUBLISHED", "منشورة"), ("RUNNING", "جارية"), ("ENDED", "منتهية"), ("CANCELLED", "ملغاة")],
                    default="DRAFT", max_length=10)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("cancelled_at", models.DateTimeField(blank=True, null=True)),
                ("cancellation_reason", models.CharField(blank=True, default="", max_length=300)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("business", models.ForeignKey(help_text="The host («الجهة المستضيفة»).", on_delete=django.db.models.deletion.PROTECT,
                                               related_name="placements", to="accounts.businessprofile")),
                ("created_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                                                 related_name="+", to=settings.AUTH_USER_MODEL)),
                ("programme", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="placements",
                                                to="programmes.programme")),
                ("speciality", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                 related_name="placements", to="placements.speciality")),
            ],
            options={"ordering": ["-created_at"]},
        ),
        migrations.AddConstraint(
            model_name="placement",
            constraint=models.CheckConstraint(condition=models.Q(("end_date__gte", models.F("start_date"))),
                                              name="placement_end_after_start"),
        ),
        migrations.CreateModel(
            name="PlacementApplication",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(
                    choices=[("PENDING", "قيد الانتظار"), ("OFFERED", "معروضة"), ("REJECTED", "مرفوضة"), ("WITHDRAWN", "مسحوبة")],
                    default="PENDING", max_length=10)),
                ("cover_note", models.TextField(blank=True, default="")),
                ("applied_at", models.DateTimeField(auto_now_add=True)),
                ("reviewed_at", models.DateTimeField(blank=True, null=True)),
                ("placement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="applications",
                                                to="placements.placement")),
                ("worker", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="placement_applications",
                                             to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["applied_at", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="placementapplication",
            constraint=models.UniqueConstraint(fields=("placement", "worker"), name="one_application_per_placement"),
        ),
        migrations.CreateModel(
            name="PlacementSeat",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(
                    choices=[("OFFERED", "مقعد معروض"), ("ACCEPTED", "مقبول"), ("ACTIVE", "نشط"), ("PAUSED_UNPAID", "متوقف: أجر متأخر"),
                             ("WITHDRAWN", "انسحب"), ("TERMINATED", "أُنهي"), ("COMPLETED", "مكتمل")],
                    default="OFFERED", max_length=15)),
                ("terms_snapshot", models.JSONField(blank=True, default=dict, help_text="Frozen at acceptance.")),
                ("payee_wallet", models.CharField(blank=True, default="", max_length=20)),
                ("payee_wallet_provider", models.CharField(blank=True, default="", max_length=30)),
                ("offered_at", models.DateTimeField(auto_now_add=True)),
                ("accepted_at", models.DateTimeField(blank=True, null=True)),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("application", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="seat",
                                                     to="placements.placementapplication")),
                ("placement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="seats",
                                                to="placements.placement")),
                ("worker", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="placement_seats",
                                             to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["offered_at", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="placementseat",
            constraint=models.UniqueConstraint(fields=("placement", "worker"), name="one_seat_per_worker_per_placement"),
        ),
    ]
