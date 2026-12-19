"""What the apps show for paying through a provider (Jawwal Pay through Phoenix, when its API arrives), and what the
admin can do with payouts through it. The apps only draw what the server sends, so a provider is added with server
changes only:
- payment_card(...): a card the business follows to pay (collection: a payment code with a reference, an amount, a
  QR code, a link that opens the wallet app, a note, an expiry); the provider's webhook then confirms it on the server;
- payout_actions(payout) and batch_actions(): buttons on the admin's «الأجور المستحقة» (single and batch payouts).
Off in production until PAYMENT_COLLECTION_ENABLED / PAYOUT_PROVIDER_ENABLED are set with a provider. PAYMENT_UI_PREVIEW
shows sample cards and buttons (nothing is created or sent) on the demo service only (DEMO_MODE), to check the screens.

Before that, JAWWAL_PAY_USSD_SHORTCUT_ENABLED offers a wage paid by hand at Jawwal Pay as Jawwal Pay's own transfer code
(the payload of its «المدفوعات بدون إنترنت» QR): a button that opens the dialer on it and the code as a copyable line.
The payer types the wallet PIN on Jawwal Pay's own screen, and the worker's acknowledgement stays the proof. Only the
*268* form: the form that carries the PIN inside the code is never built, and no PIN is ever asked for or kept.
"""
from django.conf import settings


def preview():
    return bool(getattr(settings, "DEMO_MODE", False)) and bool(getattr(settings, "PAYMENT_UI_PREVIEW", False))


def collection_on():
    return bool(getattr(settings, "PAYMENT_COLLECTION_ENABLED", False))


def payouts_on():
    return bool(getattr(settings, "PAYOUT_PROVIDER_ENABLED", False))


def _line(label, value, copy=None):
    return {"label": label, "value": value, "copy": copy}


def _sample(amount, reference, title):
    from yawmiyati.money import format_money
    code = "PREVIEW-" + reference[-6:].upper()
    plain = f"{amount // 100}" if amount % 100 == 0 else f"{amount / 100:.2f}"
    return {
        "title": f"{title} (معاينة)", "status": "waiting", "status_display": "بانتظار الدفع",
        "lines": [_line("رمز الدفع", code, code), _line("المبلغ", format_money(amount), plain),
                  _line("المرجع", reference, reference)],
        "qr": code, "note": "معاينة على خادم العرض: لا رمز حقيقيًا ولا دفع. يظهر هنا ما يرسله مزوّد الدفع.",
        "button": {"label": "افتح Jawwal Pay", "url": "https://www.jawwalpay.ps/"},
        "expires_at": None, "refresh_label": "تحقّق من الدفع",
    }


def ussd_shortcut_on():
    return bool(getattr(settings, "JAWWAL_PAY_USSD_SHORTCUT_ENABLED", False))


def local_number(e164):
    """+970599123456 → 0599123456 (as the dialer code takes it); None for anything but a Palestinian mobile."""
    from accounts.utils import normalize_phone
    try:
        return "0" + normalize_phone(e164 or "")[4:]
    except ValueError:
        return None


def ussd_transfer_code(recipient, amount):
    """Jawwal Pay's transfer code for the payer to dial: *268*1*<local number>*<shekels>#. None unless the amount
    (agorot) is a whole number of shekels: the code's amount is in shekels and nothing shows it takes a fraction."""
    local = local_number(recipient)
    if local is None or amount is None or amount <= 0 or amount % 100:
        return None
    return f"*268*1*{local}*{amount // 100}#"


def tel_uri(code):
    """# as %23: unescaped, iOS reads it as the start of a fragment and drops it."""
    return "tel:" + code.replace("#", "%23")


def _ussd_card(recipient, amount):
    from yawmiyati.money import format_money
    code = ussd_transfer_code(recipient, amount)
    if code is None:
        return None
    local = local_number(recipient)
    return {
        "title": "حوّل الأجر عبر Jawwal Pay", "status": None, "status_display": None,
        "lines": [_line("رمز التحويل", code, code), _line("رقم محفظة العامل", local, local),
                  _line("المبلغ", format_money(amount), str(amount // 100))],
        "qr": None,
        "note": "يفتح الزر شاشة الاتصال وفيها رمز التحويل: اضغط اتصال، ثم اكتب رقمك السري على شاشة Jawwal Pay نفسها. "
                "لا يطلب وَثْب رقمك السري ولا يحفظه. إن لم يفتح الزر شاشة الاتصال فانسخ رمز التحويل والصقه فيها. "
                "بعد التحويل اضغط «حوّلت الأجر».",
        "button": {"label": "حوّل عبر Jawwal Pay", "url": tel_uri(code)},
        "expires_at": None, "refresh_label": None,
    }


def payment_card(kind, amount, reference, recipient=None):
    """kind: "reserve_topup" (the business's share to Wathb) or "wage" (the business's wage to its worker). None when
    collection is off (the apps then show the transfer instructions as today). recipient: for a wage paid by hand at
    Jawwal Pay, the worker's wallet (E.164), for Jawwal Pay's transfer code when that shortcut is on."""
    if amount is None or amount <= 0:
        return None
    if preview():
        return _sample(amount, reference, "ادفع حصتكم عبر Jawwal Pay" if kind == "reserve_topup" else "ادفع الأجر عبر Jawwal Pay")
    if collection_on():
        return None  # the provider's card comes here once its API is known (code, reference, link, expiry)
    if kind == "wage" and recipient and ussd_shortcut_on():
        return _ussd_card(recipient, amount)  # None for a fraction of a shekel: the card as before
    return None


def payout_actions(payout):
    """[{"key", "label", "confirm", "style"}] for one payout on the admin's list."""
    if payout.status != "QUEUED":
        return []
    if preview():
        return [{"key": "send_provider", "label": "حوّل عبر Jawwal Pay (معاينة)",
                 "confirm": "معاينة: لن يُرسل شيء. على الخادم الحقيقي يحوّل المزوّد الأجر كاملًا إلى محفظة العامل.",
                 "style": "primary"}]
    return []


def batch_actions():
    """[{"key", "label", "confirm", "style"}] on top of the admin's list (all queued payouts at once)."""
    if preview():
        return [{"key": "send_all", "label": "حوّل كل المستحق عبر Jawwal Pay (معاينة)",
                 "confirm": "معاينة: لن يُرسل شيء. على الخادم الحقيقي تُرسل كل الأجور المستحقة دفعة واحدة.",
                 "style": "primary"}]
    return []


class ActionError(Exception):
    pass


def run_payout_action(payout, key, actor):
    """The message to show. Only the actions the server offered run."""
    if key not in [a["key"] for a in payout_actions(payout)]:
        raise ActionError("هذا الإجراء غير متاح.")
    _audit(actor, "payout_provider_action", "WagePayout", payout.pk, key)
    return "معاينة: لم يُرسل شيء." if preview() else "أُرسل إلى المزوّد."


def run_batch_action(key, actor):
    if key not in [a["key"] for a in batch_actions()]:
        raise ActionError("هذا الإجراء غير متاح.")
    _audit(actor, "payout_provider_batch", "WagePayout", 0, key)
    return "معاينة: لم يُرسل شيء." if preview() else "أُرسلت الدفعة إلى المزوّد."


def _audit(actor, action, model, pk, key):
    from programmes.services import audit
    audit(actor, action, model, pk, key=key, preview=preview())
