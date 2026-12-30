from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = ("Placements (docs/PLACEMENTS.md, section 8): generates the day records of every active seat one day ahead "
            "(today's missing days, and tomorrow's from eight in the evening Gaza time). Idempotent. Also a step of "
            "the scheduled cycle (run_cycle), so production needs no extra job.")

    def handle(self, *args, **options):
        from placements import days
        created = days.generate()
        self.stdout.write(f"placement days created: {created}")
