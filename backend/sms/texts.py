"""Every SMS Wathb sends. Each fits one Arabic SMS (70 characters or fewer, UCS-2) with the longest realistic values
(sms/tests/test_texts.py). Lock screens show them: no names, amounts or job titles."""
from programmes.views import Fmt

ONE_SEGMENT = 70

TEST = "وَثْب: رسالة تجريبية. الرسائل النصية تعمل."


def wage_worker(date):
    return f"وَثْب: أكّد في التطبيق استلام أجرك عن يوم {Fmt('ar').short(date)}."


def wage_business(date):
    return f"وَثْب: سجّل في التطبيق دفع أجور يوم {Fmt('ar').short(date)} ليصلكم الدعم."


# One text for both kinds of support payment (the app's button is «لم يصلني» for the fund's, «لم أستلمها» for an
# institution's), so it names neither.
SUPPORT_REMINDER = "وَثْب: أكّدوا في التطبيق وصول دفعة الدعم، أو أخبرونا إن لم تصل."


PHONE_CODE_TEXTS = {
    "REGISTER": "رمز التسجيل في تطبيق وثب: {code}\nلا تعطه لأحد.",
    "RESET_PASSWORD": "رمز استعادة كلمة السر في تطبيق وثب: {code}\nلا تعطه لأحد.",
    "VERIFY_PHONE": "رمز تأكيد رقمك في تطبيق وثب: {code}\nلا تعطه لأحد.",
    "WAGE_WALLET": "رمز تغيير محفظة أجرك في تطبيق وثب: {code}\nلا تعطه لأحد.",
    "ADMIN_WEB": "رمز الدخول إلى لوحة إدارة وثب: {code}\nلا تعطه لأحد.",
}


def phone_code(code, purpose):
    """A Wathb phone code, worded by purpose (sms.models.CodePurpose). Android's SMS User Consent API reads it (a
    4–10 character code with digits)."""
    return PHONE_CODE_TEXTS[purpose].format(code=code)


def phone_code_masked(purpose):
    """What SmsMessage.body keeps: the same text, never the code."""
    return phone_code("••••••", purpose)
