from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "The scheduled cycle (yawmiyati/cycle.py): run every 15 minutes by the scheduler (a Render Cron Job)."

    def handle(self, *args, **options):
        from yawmiyati import cycle
        cycle.run()
        self.stdout.write("cycle done")
