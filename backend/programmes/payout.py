"""Who pays a programme's businesses, and the payment files for bulk transfers (what a payer types into its own
banking or wallet app, one line per business). Nothing is paid here, and recording stays one reference per line.

- payer_is_institution(programme): an institution programme whose institution pays the businesses itself (weekly
  statements, «تسجيل الدفع», the FINANCE file).
- wathb_pays(programme): «وَثْب يدفع عنكم»: an institution programme Wathb pays day by day from the money the
  institution transferred (programmes.wathb).
- daily_paid(programme): paid day by day by Wathb (fund.daily): a fund programme, or one where Wathb pays.
- statement_rows(programme, week): the FINANCE file of a weekly statement. Only lines with money due and not paid
  yet. The business's support wallet appears only where it consented for this programme
  (ProgrammeBusiness.payout_wallet_consent_at); never a worker's name, phone, wallet or count.
"""
from programmes import ledger as L
from programmes.models import FundingPath, Payer, ProgrammeBusiness

STATEMENT_HEADER = ["statement_reference", "programme", "week_start", "week_end", "business_id", "business",
                    "amount_ils", "wallet", "wallet_provider", "status"]


INSTITUTION_PATHS = (FundingPath.INSTITUTION_INDIRECT, FundingPath.INSTITUTION_DIRECT)


def payer_is_institution(programme):
    return programme.funding_path in INSTITUTION_PATHS and programme.payer != Payer.WATHB


def wathb_pays(programme):
    return programme.funding_path in INSTITUTION_PATHS and programme.payer == Payer.WATHB


def daily_paid(programme):
    return programme.funding_path == FundingPath.FUND or wathb_pays(programme)


def daily_paid_q(prefix=""):
    """The same as a query: Programme.objects.filter(daily_paid_q()), DailyPayment …filter(daily_paid_q("programme__"))."""
    from django.db.models import Q
    return Q(**{f"{prefix}funding_path": FundingPath.FUND}) | Q(**{f"{prefix}funding_path__in": INSTITUTION_PATHS,
                                                                 f"{prefix}payer": Payer.WATHB})


def shekels(agorot):
    """Agorot → "120.00": the plain amount a bulk upload takes (integer math, never a float). A negative keeps its
    sign on the whole amount: -4999 → "-49.99" (splitting the signed value would give -50.01)."""
    agorot = int(agorot)
    major, minor = divmod(abs(agorot), 100)
    return f"{'-' if agorot < 0 else ''}{major}.{minor:02d}"


def statement_reference(programme, week, business_id):
    return f"WTHB-P{programme.pk}-{week.isoformat()}-B{business_id}"


def statement_rows(programme, week):
    import datetime
    ledger = L.Ledger(programme)
    lines = [line for line in ledger.week_lines(week) if line.amount_due > 0 and line.payment is None]
    consented = {m.business_id: m.business for m in ProgrammeBusiness.objects.select_related("business").filter(
        programme=programme, business_id__in=[line.business_id for line in lines],
        payout_wallet_consent_at__isnull=False)}
    rows = []
    for line in lines:
        business = consented.get(line.business_id)
        wallet = business.support_wallet if business else ""
        status = "ready" if wallet else ("no_wallet" if business else "no_consent")
        rows.append([statement_reference(programme, week, line.business_id), programme.name, week.isoformat(),
                     (week + datetime.timedelta(days=6)).isoformat(), line.business_id, line.business_name,
                     shekels(line.amount_due), wallet, business.support_wallet_provider if wallet else "", status])
    return rows
