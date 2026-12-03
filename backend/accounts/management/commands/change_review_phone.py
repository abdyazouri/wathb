"""
change_review_phone — give a Google Play review account (test data) another phone number.

    python manage.py change_review_phone --from 0590000001 --to 0590000011

For the case where a real person turns out to own a review number. Only test accounts (is_test, see
accounts/test_data.py) can be changed, and the new number must be free. The business's contact phone
follows when it was the same number. The account keeps its password; update the number in Play Console
(App content → App access) afterwards. Written to the audit log.
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from accounts.test_data import is_test_worker
from accounts.utils import normalize_phone


class Command(BaseCommand):
    help = "Change the phone number of a Google Play review (test) account."

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="old", required=True)
        parser.add_argument("--to", dest="new", required=True)

    def handle(self, *args, **options):
        from audit.models import AuditEvent

        try:
            old, new = normalize_phone(options["old"]), normalize_phone(options["new"])
        except ValueError as exc:
            raise CommandError(f"Invalid phone number: {exc}")
        user = User.objects.filter(phone=old).first()
        if user is None:
            raise CommandError(f"No account has {old}.")
        business = getattr(user, "business_profile", None)
        if not (is_test_worker(user) or (business is not None and business.is_test)):
            raise CommandError("Not a review (test) account; nothing was changed.")
        if User.objects.filter(phone=new).exists():
            raise CommandError(f"{new} already has an account; nothing was changed.")
        with transaction.atomic():
            user.phone = new
            user.save(update_fields=["phone"])
            if business is not None and business.contact_phone in (old, options["old"]):
                business.contact_phone = new
                business.save(update_fields=["contact_phone"])
            AuditEvent.objects.create(actor=None, action="review_account_phone_changed", model_name="User",
                                      object_id=str(user.pk), details={"role": user.role})
        self.stdout.write(f"Changed {old} → {new}. The password is unchanged; update Play Console → App access.")
