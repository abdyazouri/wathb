"""
check_support_wallets — read-only: which businesses' stored support wallet the shared rule
(accounts.admin_people.clean_support_wallet) would refuse, so they can be fixed before it is deployed.

    python manage.py check_support_wallets

Changes nothing. Prints the count, then one line per business: its id, legal name, the wallet by its last four
digits only, the stored provider, and why:
  - wallet: not a Palestinian mobile number. Every save of that section is refused, in the apps and the panel,
    until the wallet is corrected.
  - provider_required / provider: the number is fine, but the provider is empty or not one of JAWWAL_PAY, PALPAY,
    BANK_OF_PALESTINE, OTHER. The panel asks for a provider on the next save; the apps send their own default
    (JAWWAL_PAY) when none is stored, so they are not blocked.
"""
from django.core.management.base import BaseCommand

from accounts.admin_people import SupportWalletError, clean_support_wallet, last4
from accounts.models import BusinessProfile


def refused():
    """[(business, reason)] for every stored support wallet the shared rule refuses."""
    out = []
    for bp in BusinessProfile.objects.exclude(support_wallet="").order_by("pk"):
        try:
            clean_support_wallet(bp.support_wallet, bp.support_wallet_provider)
        except SupportWalletError as exc:
            out.append((bp, exc.code))
    return out


class Command(BaseCommand):
    help = "Read-only: businesses whose stored support wallet the new rule would refuse (masked)."

    def handle(self, *args, **options):
        rows = refused()
        blocking = sum(1 for _, reason in rows if reason == "wallet")
        self.stdout.write(f"Refused by the new rule: {len(rows)} "
                          f"(saves blocked in the apps and the panel: {blocking}; provider to choose: "
                          f"{len(rows) - blocking}).")
        for bp, reason in rows:
            self.stdout.write(f"  #{bp.pk}  {bp.legal_name}  wallet {last4(bp.support_wallet) or '—'}  "
                              f"provider {bp.support_wallet_provider or '—'}  reason {reason}")
