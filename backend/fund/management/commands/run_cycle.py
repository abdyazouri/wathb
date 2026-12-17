from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = ("The scheduled cycle (yawmiyati/cycle.py), every 15 minutes: everything run_fund_check does (category "
            "fallbacks, the Wednesday check, the settlement, the evening reminders, the fund emails, the SMS and the "
            "HotSMS account check) and more (support and balance reminders, the reserved wage balance, supported days' "
            "completions, the 24-hour auto-confirm). run_fund_check --week stays for a given week's check.")

    def handle(self, *args, **options):
        from yawmiyati import cycle
        cycle.run(scheduled=True)
        self.stdout.write("cycle done")
