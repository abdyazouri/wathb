from django.apps import AppConfig
from django.db.models.signals import post_migrate


def seed_categories(sender, **kwargs):
    """An empty sector table (a new database, or a flushed test database) gets the current sectors back; a table with
    any row is the admin's and is never touched. OTHER, the fallback, can never be deleted, so a live table is never
    empty."""
    from django.db import connection
    if "jobs_category" not in connection.introspection.table_names():
        return
    from importlib import import_module
    from jobs.models import Category
    if Category.objects.exists():
        return
    current = import_module("jobs.migrations.0012_category").CURRENT
    for order, (code, ar, en, keywords) in enumerate(current, start=1):
        Category.objects.get_or_create(code=code, defaults={"name_ar": ar, "name_en": en, "keywords": keywords,
                                                             "sort_order": order * 10, "active": True})


class JobsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "jobs"
    verbose_name = "Jobs"

    def ready(self):
        post_migrate.connect(seed_categories, sender=self)
