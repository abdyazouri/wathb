"""import_eligible_workers — the institution's worker list from a CSV with the columns phone and ref (audited).

    python manage.py import_eligible_workers --programme 1 --csv list.csv

Numbers are matched to registered workers; the others are kept only as an HMAC-SHA256 fingerprint
(ELIGIBILITY_HASH_KEY) and linked when the worker registers. No phone number is stored or printed.
"""
from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError

from programmes.models import Programme
from programmes.services import import_workers


class Command(BaseCommand):
    help = "Import a programme's eligible workers from a CSV (phone, ref)."

    def add_arguments(self, parser):
        parser.add_argument("--programme", type=int, required=True)
        parser.add_argument("--csv", required=True)

    def handle(self, *args, **o):
        programme = Programme.objects.filter(pk=o["programme"]).first()
        if programme is None:
            raise CommandError("No such programme.")
        try:
            with open(o["csv"], encoding="utf-8-sig") as f:
                result = import_workers(programme, f.read())
        except (OSError, ValueError, ImproperlyConfigured) as exc:
            raise CommandError(str(exc))
        s = result.summary
        self.stdout.write(f"Matched {s['matched']}, not registered yet {s['not_registered_yet']}, "
                          f"already listed {s['already_listed']}, invalid rows {s['invalid_rows'] or 'none'}, "
                          f"numbers cleaned up (spaces, dashes, Arabic digits) {s['cleaned']}.")
