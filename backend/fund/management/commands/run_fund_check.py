"""run_fund_check — the fund's weekly check, for a real scheduler (cron) once the service has one.

    python manage.py run_fund_check              # the check whose time has passed, if it has not run
    python manage.py run_fund_check --week 2026-12-12   # a given target week (a Saturday)

Idempotent: a target week is checked once. Also settles the weeks that ended seven days ago or more.
"""
import datetime

from django.core.management.base import BaseCommand, CommandError

from fund import services, weekly
from fund.models import CheckTrigger


class Command(BaseCommand):
    help = "Run the Wathb Fund's weekly check (idempotent per target week)."

    def add_arguments(self, parser):
        parser.add_argument("--week", help="Target week (YYYY-MM-DD, a Saturday). Default: the check that is due.")

    def handle(self, *args, **options):
        if options.get("week"):
            try:
                target = datetime.date.fromisoformat(options["week"])
            except ValueError:
                raise CommandError("--week must be YYYY-MM-DD.")
        else:
            target = weekly.due_check()
            if target is None:
                weekly.settle_due()
                self.stdout.write("No check is due (it already ran, or its time has not come). Settled what was due.")
                return
        try:
            check, created = weekly.run_check(target, CheckTrigger.SCHEDULE)
        except services.FundError as exc:
            raise CommandError(str(exc))
        activated = sum(len(c["chosen"]) for c in check.log.get("categories", []))
        state = "ran" if created else "had already run"
        self.stdout.write(f"Check for the week of {target} {state}: {activated} programme(s) activated.")
