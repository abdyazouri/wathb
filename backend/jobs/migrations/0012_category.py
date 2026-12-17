"""Sectors move from code into a table the admin manages. The eight current ones keep their codes, so every business,
opportunity, programme, donation and fund pool account keeps its category."""
from django.db import migrations, models

CURRENT = [
    ("LOADING", "تحميل وتنزيل", "Loading and unloading", "loading, تحميل"),
    ("CLEANING", "تنظيف", "Cleaning", "cleaning, تنظيف"),
    ("CONSTRUCTION", "بناء وترميم", "Construction", "construction, بناء"),
    ("AGRICULTURE", "زراعة", "Agriculture", "agriculture, farming, زراعة"),
    ("DELIVERY", "نقل وتوصيل", "Delivery", "delivery, توصيل"),
    ("FOOD", "مطاعم ومطابخ", "Food and kitchens", "food, kitchen, restaurant, مطاعم, مطابخ"),
    ("RETAIL", "محلات وبيع", "Shops", "retail, shop, محلات"),
    ("OTHER", "أخرى", "Other", ""),
]


def seed(apps, schema_editor):
    Category = apps.get_model("jobs", "Category")
    for order, (code, ar, en, keywords) in enumerate(CURRENT, start=1):
        Category.objects.update_or_create(code=code, defaults={"name_ar": ar, "name_en": en, "keywords": keywords,
                                                                "sort_order": order * 10, "active": True})


class Migration(migrations.Migration):
    dependencies = [("jobs", "0011_joblisting_programme")]

    operations = [
        migrations.CreateModel(
            name="Category",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(editable=False, max_length=20, unique=True)),
                ("name_ar", models.CharField(max_length=60)),
                ("name_en", models.CharField(help_text="Shown on the donor portal.", max_length=60)),
                ("keywords", models.CharField(blank=True, default="", max_length=300,
                                              help_text="More words a donor's answer may use (Chuffed), separated by commas.")),
                ("sort_order", models.PositiveIntegerField(default=0)),
                ("active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
            ],
            options={"ordering": ["sort_order", "pk"]},
        ),
        migrations.RunPython(seed, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="joblisting",
            name="category",
            field=models.CharField(default="OTHER", help_text="A Category code (jobs.Category).", max_length=20),
        ),
    ]
