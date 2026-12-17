from django.apps import AppConfig


class ReserveConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "reserve"
    verbose_name = "Reserved wage balance"

    def ready(self):
        from django.conf import settings
        if getattr(settings, "DEMO_MODE", False):  # the demo service only: one clock, the demo clock
            from reserve import demo_time
            demo_time.install()
