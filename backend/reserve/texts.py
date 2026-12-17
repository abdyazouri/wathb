"""What the apps show about the reserved balance that may change: the rules (deadlines, fee bearers) and the Arabic
sentences built from them. The apps never write these numbers or rules themselves: a change of setting reaches every
installed app with no new build."""
from django.conf import settings

from programmes.summary import money


def rules():
    return {"request_days": settings.RESERVE_REQUEST_DAYS, "pay_hours": settings.RESERVE_PAY_HOURS,
            "replacement_hours": settings.RESERVE_REPLACEMENT_HOURS, "confirm_hours": settings.RESERVE_CONFIRM_HOURS,
            "manual_payout_hours": settings.RESERVE_MANUAL_PAYOUT_HOURS,
            "week_close_hours": settings.RESERVE_WEEK_CLOSE_HOURS, "reconcile_hours": settings.RESERVE_RECONCILE_HOURS,
            "refund_days": settings.RESERVE_REFUND_DAYS, "topup_fee_bearer": settings.RESERVE_TOPUP_FEE_BEARER,
            "payout_fee_bearer": settings.RESERVE_PAYOUT_FEE_BEARER,
            "refund_fee_bearer": settings.RESERVE_REFUND_FEE_BEARER}


def _ar(n):
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def _count(n, one, two, few, many):
    if n == 1:
        return one
    if n == 2:
        return two
    return f"{_ar(n)} {few if 3 <= n % 100 <= 10 else many}"


def _days(n):
    return _count(n, "يوم واحد", "يومين", "أيام", "يومًا")


def _hours(n):
    return _count(n, "ساعة واحدة", "ساعتين", "ساعات", "ساعة")


def refund_fee_line():
    return "تُخصم رسوم التحويل من المبلغ إن وُجدت." if settings.RESERVE_REFUND_FEE_BEARER == "business" \
        else "يتحمّل وَثْب رسوم التحويل."


def business():
    """The sentences of the business's «الرصيد المحجوز»."""
    return {
        "intro": ("في أسابيع البرنامج المدعومة تحوّلون حصتكم من أجور الأسبوع إلى محفظة وَثْب قبل الموعد، ويحوّل وَثْب "
                  "لكل عامل أجره كاملًا منها ومعه دعم البرنامج. ما يبقى يُخصم من طلب الأسبوع التالي، أو يُعاد إليكم."),
        "request_note": ("إن لم يكتمل المبلغ في الموعد يذهب مقعد هذا الأسبوع لمنشأة أخرى، ويبقى ما وصل في رصيدكم "
                         "للأسبوع التالي، إلا إن طلبتم إعادته."),
        "refund_note": f"يعيد وَثْب الرصيد إلى آخر محفظة حوّلتم منها، خلال {_days(settings.RESERVE_REFUND_DAYS)}. "
                       + refund_fee_line(),
        "topup_fee_note": ("تُخصم رسوم التحويل، إن وُجدت، مما يصل: يُضاف إلى رصيدكم ما وصل فعلًا."
                           if settings.RESERVE_TOPUP_FEE_BEARER == "business" else "يتحمّل وَثْب رسوم تحويلكم."),
        "notice_wallet_note": "يعيد وَثْب ما يبقى لكم إلى هذه المحفظة.",
        "notice_sent": "أعلمنا وَثْب بتحويلكم، ويُضاف إلى رصيدكم حين يطابقه المشرف.",
        "empty": "لا رصيد محجوزًا لكم بعد. يصلكم إشعار حين يُطلب تحويل حصتكم لأسبوع مدعوم.",
        "wathb_pays_wage": ("يدفع وَثْب هذا الأجر كاملًا من رصيدكم المحجوز، فلا تحوّله بنفسك. يصل العامل إشعار حين "
                            "يُحوَّل، ويؤكد الاستلام من جهته."),
        "wathb_pays_wage_short": "يدفعه وَثْب كاملًا من رصيدكم المحجوز",
    }


def refund_confirm(account):
    return (f"يعيد وَثْب {money(account.free)['display']} إلى آخر محفظة حوّلتم منها، خلال "
            f"{_days(settings.RESERVE_REFUND_DAYS)}. " + refund_fee_line())


def admin():
    """The sentences of the admin's screens."""
    payout_fee = ("رسوم التحويل على حساب وَثْب التشغيلي، ويصل العامل الأجر كاملًا."
                  if settings.RESERVE_PAYOUT_FEE_BEARER == "wathb" else "رسوم التحويل من رصيد المنشأة المتاح إن كفى.")
    return {
        "payout_fee_note": payout_fee,
        "topup_fee_note": ("تتحمّلها المنشأة: يُضاف إلى رصيدها ما وصل فعلًا."
                           if settings.RESERVE_TOPUP_FEE_BEARER == "business" else "يتحمّلها حساب وَثْب التشغيلي."),
        "refund_fee_note": ("تُخصم الرسوم من المبلغ المُعاد." if settings.RESERVE_REFUND_FEE_BEARER == "business"
                            else "يتحمّل الرسوم حساب وَثْب التشغيلي."),
        "payout_due_note": f"يُحوَّل كل أجر خلال {_hours(settings.RESERVE_MANUAL_PAYOUT_HOURS)} من تأكيد الإتمام.",
        "refund_due_note": f"تُعاد الأرصدة خلال {_days(settings.RESERVE_REFUND_DAYS)} من إغلاق الأسبوع.",
        "reconcile_note": f"المطابقة خلال {_hours(settings.RESERVE_RECONCILE_HOURS)} من إغلاق كل أسبوع.",
    }
