"""create_institution_member — a web user of an institution, with a role (audited).

    python manage.py create_institution_member --institution 1 --name "سارة" --email s@example.org --role FINANCE [--lang en]

Prints a one-time set-password link (48 hours), as create_observer does. No password is set or printed;
send the link privately to that person only.
"""
from django.core.management.base import BaseCommand, CommandError

from observers.models import ObserverLanguage
from programmes.models import Institution, MemberRole
from programmes.services import create_member


class Command(BaseCommand):
    help = "Create an institution member (MANAGER, ME or FINANCE) and print their one-time set-password link."

    def add_arguments(self, parser):
        parser.add_argument("--institution", type=int, required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--email", required=True)
        parser.add_argument("--role", choices=MemberRole.values, required=True)
        parser.add_argument("--lang", choices=ObserverLanguage.values, default=ObserverLanguage.ARABIC)

    def handle(self, *args, **o):
        institution = Institution.objects.filter(pk=o["institution"]).first()
        if institution is None:
            raise CommandError("No such institution.")
        try:
            member, link = create_member(institution=institution, name=o["name"], email=o["email"], role=o["role"],
                                         language=o["lang"])
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"Created {member.get_role_display()} for {institution.name}: {member.user.email}")
        self.stdout.write(f"One-time set-password link (48 hours, share privately):\n{link}")
