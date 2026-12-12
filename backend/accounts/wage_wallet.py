"""«محفظة استلام الأجر»: where a worker receives wages.

- A provider (WalletProvider: Jawwal Pay, PalPay, Bank of Palestine) and a Palestinian mobile number, validated like
  the registered phone. By default Jawwal Pay on the registered phone, which is what older apps assume.
- Frozen on the assignment when the worker accepts it (with the job's terms): changing it later applies to the work
  accepted after, never to an assignment already accepted.
- Changed only while WAGE_WALLET_CHOICE_ENABLED (off until every app shows the provider), with an SMS code sent to
  the registered number; with the current password only when SMS codes are off or for a test account (which never
  gets an SMS). Audited with the last 4 digits only; the worker gets a notification.
"""
from django.conf import settings

from accounts.models import WalletProvider

# As the apps write them («افتح تطبيق Jawwal Pay», like the screens before the choice).
APP_NAMES = {WalletProvider.JAWWAL_PAY: "Jawwal Pay", WalletProvider.PALPAY: "PalPay",
             WalletProvider.BANK_OF_PALESTINE: "بنك فلسطين"}


def enabled():
    return bool(getattr(settings, "WAGE_WALLET_CHOICE_ENABLED", False))


def current(user):
    """(E.164 wallet, provider) the worker receives wages on now."""
    profile = getattr(user, "worker_profile", None)
    wallet = (profile.wage_wallet if profile else "") or user.phone
    provider = (profile.wage_wallet_provider if profile else "") or WalletProvider.JAWWAL_PAY
    return wallet, provider


def frozen(assignment):
    """(E.164 wallet, provider) the business pays for this assignment: frozen at acceptance; on older rows the
    worker's registered phone at Jawwal Pay."""
    return (assignment.payee_wallet or assignment.worker.phone,
            assignment.payee_wallet_provider or WalletProvider.JAWWAL_PAY)


def freeze(assignment):
    assignment.payee_wallet, assignment.payee_wallet_provider = current(assignment.worker)


def provider_name(provider):
    return APP_NAMES.get(provider, provider)


def last4(wallet):
    return (wallet or "")[-4:]
