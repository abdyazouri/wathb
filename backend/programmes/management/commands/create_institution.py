"""create_institution — a new institution for «حساب المؤسسة» (audited).

    python manage.py create_institution --name "جمعية الأمل" --kind ASSOCIATION --notes "…"
"""
from django.core.management.base import BaseCommand

from programmes.models import InstitutionKind
from programmes.services import create_institution


class Command(BaseCommand):
    help = "Create an institution (programmes app)."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--kind", choices=InstitutionKind.values, default=InstitutionKind.ASSOCIATION)
        parser.add_argument("--notes", default="")

    def handle(self, *args, **o):
        institution = create_institution(name=o["name"], kind=o["kind"], notes=o["notes"])
        self.stdout.write(f"Created institution #{institution.pk}: {institution.name}")
