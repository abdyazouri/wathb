"""Placements, phase 1 (docs/PLACEMENTS.md, section 5): a programme's kind and the settings a placement programme
reads. Additive: every column has a default, so every existing programme is DAILY with the defaults."""
from django.db import migrations, models
import django.core.validators


class Migration(migrations.Migration):
    dependencies = [("programmes", "0008_cap_changes")]

    operations = [
        migrations.AddField(
            model_name="programme", name="kind",
            field=models.CharField(choices=[("DAILY", "فرص عمل يومية"), ("PLACEMENT", "برنامج تشغيل ممتد")],
                                   db_default="DAILY", default="DAILY", max_length=10),
        ),
        migrations.AddField(
            model_name="programme", name="pay_period",
            field=models.CharField(choices=[("WEEK", "أسبوع"), ("MONTH", "شهر")], db_default="MONTH",
                                   default="MONTH", max_length=5),
        ),
        migrations.AddField(
            model_name="programme", name="pay_grace_days",
            field=models.PositiveSmallIntegerField(
                db_default=3, default=3, help_text="Days after the pay period's last day before a wage is late.",
                validators=[django.core.validators.MaxValueValidator(60)]),
        ),
        migrations.AddField(
            model_name="programme", name="absence_threshold_days",
            field=models.PositiveSmallIntegerField(
                db_default=3, default=3,
                help_text="Consecutive unexcused absent days that allow a termination request.",
                validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(30)]),
        ),
        migrations.AddField(
            model_name="programme", name="daily_hours_cap",
            field=models.PositiveSmallIntegerField(
                blank=True, db_default=8, default=8, help_text="Most hours in one placement day. Empty: no cap.",
                null=True,
                validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(24)]),
        ),
        migrations.AddField(
            model_name="programme", name="weekly_hours_cap",
            field=models.PositiveSmallIntegerField(
                blank=True, db_default=45, default=45,
                help_text="Most hours in one placement week (hours times working days). Empty: no cap.", null=True,
                validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(168)]),
        ),
        migrations.AddField(
            model_name="programme", name="retention_months",
            field=models.PositiveSmallIntegerField(
                db_default=3, default=3,
                help_text="Months after the end during which the institution still sees who stayed at the same host.",
                validators=[django.core.validators.MaxValueValidator(24)]),
        ),
    ]
