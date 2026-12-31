"""seed_placement_demo: the sample placement programme on the demo service (docs/PLACEMENTS.md, section 15, phase 9).

    python manage.py seed_placement_demo

Runs only with the demo settings (settings.DEMO_MODE), on SQLite, with PLACEMENTS_ENABLED on, and after seed_org_demo
(the sample institution must exist). Idempotent: a second run finds the programme and changes nothing. It never touches
the /org/ demo programme, the sample programme, the «وَثْب يدفع عنكم» programme or any Wathb Fund row: it only adds.

Optional environment, for the hand run (never printed): DEMO_PLACEMENT_MANAGER_LOGIN and DEMO_PLACEMENT_MANAGER_PASSWORD
(a MANAGER of the sample institution who can sign in at /org/login/ and decide requests), DEMO_HOST_PHONE and
DEMO_HOST_PASSWORD (the association that hosts three of the placements, for the host's phone),
DEMO_PLACEMENT_WORKER_PHONE and DEMO_PLACEMENT_WORKER_PASSWORD (the test worker, for the worker's phone: a seat that
works every day of the week and a period awaiting its confirmation). The Wathb admin is the existing DEMO_ADMIN_PHONE
account. Without a pair, that account keeps an unusable password.
"""
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

PASSWORD_MIN_LENGTH = 12


class Command(BaseCommand):
    help = "Seed the sample placement programme on the demo (DEMO_MODE, SQLite and PLACEMENTS_ENABLED only; after seed_org_demo)."

    def handle(self, *args, **options):
        if not getattr(settings, "DEMO_MODE", False):
            raise CommandError("Refused: seed_placement_demo runs only with the demo settings (DEMO_MODE).")
        if not getattr(settings, "PLACEMENTS_ENABLED", False):
            raise CommandError("Refused: PLACEMENTS_ENABLED is off; the sample placement programme would be invisible. "
                               "Set PLACEMENTS_ENABLED=true on the demo service first.")
        if connection.vendor != "sqlite":
            raise CommandError("Refused: the demo runs on SQLite only.")
        logins = self.logins()
        from accounts.models import Role, User
        from placements import demo_seed
        from programmes.models import Institution, Programme
        from programmes.sample_seed import INSTITUTION
        institution = Institution.objects.filter(name=INSTITUTION).first()
        if institution is None:
            raise CommandError("Refused: the sample institution does not exist yet; run seed_org_demo first.")
        if Programme.objects.filter(institution=institution, name=demo_seed.PROGRAMME).exists():
            self.stdout.write(self.style.WARNING("Already seeded: the sample placement programme exists; nothing changed."))
            return
        admin = User.objects.filter(role=Role.ADMIN, is_active=True).order_by("date_joined").first()
        if admin is None:
            raise CommandError("Refused: no admin account; run seed_org_demo with DEMO_ADMIN_PHONE first.")
        try:
            with transaction.atomic():
                programme = demo_seed.seed(admin, logins=logins)
        except ValueError as exc:
            raise CommandError(str(exc))
        from placements.models import PeriodPay, Placement, PlacementSeat
        n_placements = Placement.objects.filter(programme=programme).count()
        n_seats = PlacementSeat.objects.filter(placement__programme=programme).count()
        n_pays = PeriodPay.objects.filter(seat__placement__programme=programme).count()
        accounts = ", ".join(sorted(logins)) or "none (set the DEMO_PLACEMENT_* and DEMO_HOST_* variables for the hand run)"
        self.stdout.write(self.style.SUCCESS(
            f"Sample placement programme seeded under «{institution.name}»: {n_placements} placements, {n_seats} seats, "
            f"{n_pays} period pays. Hand-run accounts with a password: {accounts}."))

    def logins(self):
        """The optional accounts from the environment; a pair must be complete and the password long enough."""
        from accounts.utils import normalize_phone
        out = {}
        pairs = (("manager", "DEMO_PLACEMENT_MANAGER_LOGIN", "DEMO_PLACEMENT_MANAGER_PASSWORD"),
                 ("host", "DEMO_HOST_PHONE", "DEMO_HOST_PASSWORD"),
                 ("worker", "DEMO_PLACEMENT_WORKER_PHONE", "DEMO_PLACEMENT_WORKER_PASSWORD"))
        for role, id_var, password_var in pairs:
            identity, secret = os.environ.get(id_var, "").strip(), os.environ.get(password_var, "")
            if not identity and not secret:
                continue
            if not identity or not secret:
                raise CommandError(f"Set both {id_var} and {password_var}, or neither.")
            if len(secret) < PASSWORD_MIN_LENGTH:
                raise CommandError(f"{password_var} must have at least {PASSWORD_MIN_LENGTH} characters.")
            if role == "manager":
                identity = identity.lower()
                if "@" not in identity:
                    raise CommandError(f"{id_var} must be an email address.")
            else:
                try:
                    identity = normalize_phone(identity)
                except ValueError:
                    raise CommandError(f"{id_var} must be a Palestinian mobile number, e.g. 0599xxxxxx.")
            out[role] = (identity, secret)
        if "host" in out and "worker" in out and out["host"][0] == out["worker"][0]:
            raise CommandError("DEMO_HOST_PHONE and DEMO_PLACEMENT_WORKER_PHONE must be different.")
        return out
