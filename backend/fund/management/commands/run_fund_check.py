"""run_fund_check — the fund's scheduled work, for a real scheduler (Render Cron Job, every 15 minutes).

    python manage.py run_fund_check              # whatever is due now; nothing when nothing is
    python manage.py run_fund_check --week 2026-12-12   # the check of a given target week (a Saturday)

Each run, idempotently: the category of donations past the deadline (fallback_hours); the weekly check whose time (Wednesday 18:00 Asia/Gaza) has passed, if it has not run;
the settlement of weeks that ended seven days ago or more; the evening reminders of the daily support payments
(each sent once); the pending fund emails (retried, spaced out, five attempts at most); the queued SMS and the
HotSMS account check (every six hours). Running it often is safe: it decides itself whether anything is due.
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
        from fund import daily, mailer
        fallbacks = services.apply_fallbacks()
        if fallbacks:
            self.stdout.write(f"Donations given a category after the deadline: {fallbacks}.")
        reminders = daily.send_reminders()
        if reminders:
            self.stdout.write(f"Daily support reminders sent: {reminders}.")
        emails = mailer.send_due()
        if emails:
            self.stdout.write(f"Fund emails sent: {emails}.")
        from sms import monitor, outbox
        texts = outbox.run_due()  # here, not on a background thread: the command ends when it returns
        if texts:
            self.stdout.write(f"SMS sent: {texts}.")
        try:
            monitor.check_due()
        except Exception as exc:  # noqa: BLE001: the fund's work above is done; the check runs again next time
            self.stderr.write(f"HotSMS account check failed ({type(exc).__name__}).")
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
