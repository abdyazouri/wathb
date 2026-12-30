"""Placements, phase 1 (docs/PLACEMENTS.md, section 7): specialities (with a short seed list the admin extends),
worker qualifications, the two consents and the per-programme document check. All new tables."""
import django.core.validators
import django.db.models.deletion
import placements.models
from django.conf import settings
from django.db import migrations, models

SEED = [
    ("ENGINEERING", "الهندسة", "Engineering", "CONSTRUCTION"),
    ("HEALTH", "الصحة", "Health", ""),
    ("EDUCATION", "التعليم", "Education", ""),
    ("IT", "تكنولوجيا المعلومات", "Information technology", ""),
    ("ACCOUNTING", "المحاسبة", "Accounting", ""),
    ("ADMINISTRATION", "الإدارة", "Administration", ""),
    ("SKILLED_TRADES", "الحرف والمهن الفنية", "Skilled trades", "CONSTRUCTION"),
]


def seed(apps, schema_editor):
    Speciality = apps.get_model("placements", "Speciality")
    for order, (code, ar, en, category) in enumerate(SEED, start=1):
        Speciality.objects.update_or_create(code=code, defaults={"name_ar": ar, "name_en": en, "category": category,
                                                                  "sort_order": order * 10, "active": True})


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("programmes", "0009_placement_settings"),
    ]

    operations = [
        migrations.CreateModel(
            name="Speciality",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(editable=False, max_length=20, unique=True)),
                ("name_ar", models.CharField(max_length=60)),
                ("name_en", models.CharField(max_length=60)),
                ("category", models.CharField(blank=True, db_default="", default="",
                                              help_text="A jobs.Category code: its verified days prove this speciality by work.",
                                              max_length=20)),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["sort_order", "pk"], "verbose_name_plural": "specialities"},
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
        migrations.CreateModel(
            name="WorkerQualification",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("education_level", models.CharField(
                    choices=[("NONE", "بلا شهادة"), ("VOCATIONAL", "تدريب مهني"), ("DIPLOMA", "دبلوم"),
                             ("BACHELOR", "بكالوريوس"), ("POSTGRADUATE", "دراسات عليا")],
                    db_default="NONE", default="NONE", max_length=15)),
                ("graduation_year", models.PositiveSmallIntegerField(
                    blank=True, null=True,
                    validators=[django.core.validators.MinValueValidator(1950), django.core.validators.MaxValueValidator(2100)])),
                ("years_experience", models.PositiveSmallIntegerField(
                    blank=True, null=True, validators=[django.core.validators.MaxValueValidator(60)])),
                ("syndicate_name", models.CharField(blank=True, db_default="", default="", max_length=200)),
                ("syndicate_number", models.CharField(blank=True, db_default="", default="", max_length=60)),
                ("reference_name", models.CharField(blank=True, db_default="", default="", max_length=200)),
                ("reference_phone", models.CharField(
                    blank=True, db_default="", default="",
                    help_text="E.164 when it is a Palestinian mobile; shown to nobody but the worker.", max_length=20)),
                ("document", models.FileField(blank=True, default="", upload_to=placements.models._document_upload_path)),
                ("document_name", models.CharField(blank=True, db_default="", default="", max_length=255)),
                ("document_content_type", models.CharField(blank=True, db_default="", default="", max_length=100)),
                ("document_size", models.PositiveBigIntegerField(blank=True, null=True)),
                ("document_uploaded_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("speciality", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                                                 related_name="qualifications", to="placements.speciality")),
                ("worker", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE,
                                                related_name="qualification", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="QualificationConsent",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("kind", models.CharField(
                    choices=[("DOCUMENT_UPLOAD", "رفع المستند"), ("CANDIDATE_VISIBILITY", "الظهور للمؤسسات كمرشَّح")],
                    max_length=25)),
                ("text_version", models.PositiveSmallIntegerField(help_text="placements.consent: the text the worker saw.")),
                ("given", models.BooleanField()),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                ("ip_address", models.GenericIPAddressField(blank=True, null=True)),
                ("worker", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                             related_name="qualification_consents", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["recorded_at", "pk"]},
        ),
        migrations.CreateModel(
            name="QualificationCheck",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("checked_at", models.DateTimeField(auto_now_add=True)),
                ("note", models.CharField(blank=True, db_default="", default="", max_length=300)),
                ("checked_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="+",
                                                 to=settings.AUTH_USER_MODEL)),
                ("programme", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT,
                                                related_name="qualification_checks", to="programmes.programme")),
                ("qualification", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="checks",
                                                    to="placements.workerqualification")),
            ],
            options={"ordering": ["checked_at", "pk"]},
        ),
        migrations.AddConstraint(
            model_name="qualificationcheck",
            constraint=models.UniqueConstraint(fields=("qualification", "programme"), name="one_check_per_programme"),
        ),
    ]
