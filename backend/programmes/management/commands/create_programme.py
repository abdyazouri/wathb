"""create_programme — a programme with its settings (audited). Amounts are integers in agorot.

    python manage.py create_programme --institution 1 --name "دعم الأجور — الشتاء" --donor "…" --region "غزة" \\
      --start 2027-01-02 --end 2027-03-26 --reference-wage 5000 --support-per-day 2500 --support-cap 3000 \\
      --budget 2000000 [--weekly-cap 5] --method "تعويض أسبوعي للمنشأة من قناة المؤسسة" \\
      [--visibility pseudonymised] [--mou-signed] [--data-sharing-signed]
"""
import datetime

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from observers.models import ObserverLevel
from programmes.models import Institution
from programmes.services import create_programme


def date(value):
    return datetime.date.fromisoformat(value)


class Command(BaseCommand):
    help = "Create an institution programme (amounts in agorot)."

    def add_arguments(self, parser):
        parser.add_argument("--institution", type=int, required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--donor", default="")
        parser.add_argument("--region", default="")
        parser.add_argument("--start", type=date, required=True)
        parser.add_argument("--end", type=date, required=True)
        parser.add_argument("--reference-wage", type=int, required=True, help="agorot")
        parser.add_argument("--support-per-day", type=int, required=True, help="agorot")
        parser.add_argument("--support-cap", type=int, required=True, help="agorot")
        parser.add_argument("--budget", type=int, required=True, help="agorot")
        parser.add_argument("--weekly-cap", type=int, default=None, help="days per business per week")
        parser.add_argument("--method", required=True)
        parser.add_argument("--visibility", choices=ObserverLevel.values, default=ObserverLevel.PSEUDONYMISED)
        parser.add_argument("--mou-signed", action="store_true")
        parser.add_argument("--data-sharing-signed", action="store_true")

    def handle(self, *args, **o):
        institution = Institution.objects.filter(pk=o["institution"]).first()
        if institution is None:
            raise CommandError("No such institution.")
        for key in ("reference_wage", "support_per_day", "support_cap", "budget"):
            if o[key] < 0:
                raise CommandError("Amounts are positive integers in agorot.")
        try:
            programme = create_programme(
                institution=institution, name=o["name"], donor=o["donor"], region=o["region"],
                start_date=o["start"], end_date=o["end"], reference_daily_wage=o["reference_wage"],
                support_per_day=o["support_per_day"], support_cap_per_day=o["support_cap"], support_budget=o["budget"],
                weekly_days_cap_per_business=o["weekly_cap"], share_payment_method=o["method"],
                worker_visibility=o["visibility"], mou_signed=o["mou_signed"], data_sharing_signed=o["data_sharing_signed"])
        except ValidationError as exc:
            raise CommandError(str(exc))
        self.stdout.write(f"Created programme #{programme.pk}: {programme.name} ({programme.start_date} – {programme.end_date})")
