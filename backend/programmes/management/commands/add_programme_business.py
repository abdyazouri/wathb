"""add_programme_business — a verified business joins a programme (audited). Refused if it is in another
programme in the same period.

    python manage.py add_programme_business --programme 1 --business 7 [--joined 2027-01-02]
"""
import datetime

from django.core.management.base import BaseCommand, CommandError

from accounts.models import BusinessProfile
from programmes.models import Programme
from programmes.services import add_business


class Command(BaseCommand):
    help = "Add a verified business to a programme."

    def add_arguments(self, parser):
        parser.add_argument("--programme", type=int, required=True)
        parser.add_argument("--business", type=int, required=True, help="BusinessProfile id")
        parser.add_argument("--joined", type=datetime.date.fromisoformat, default=None)

    def handle(self, *args, **o):
        programme = Programme.objects.filter(pk=o["programme"]).first()
        business = BusinessProfile.objects.filter(pk=o["business"]).first()
        if programme is None or business is None:
            raise CommandError("No such programme or business.")
        try:
            m = add_business(programme, business, o["joined"])
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"{business.legal_name} joined {programme.name} on {m.joined_on}.")
