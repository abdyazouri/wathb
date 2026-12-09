"""Every SMS Wathb sends. Each fits one Arabic SMS (70 characters or fewer, UCS-2) with the longest realistic values
(sms/tests/test_texts.py). Lock screens show them: no names, amounts or job titles."""
from programmes.views import Fmt

ONE_SEGMENT = 70

TEST = "وَثْب: رسالة تجريبية. الرسائل النصية تعمل."


def wage_worker(date):
    return f"وَثْب: أكّد في التطبيق استلام أجرك عن يوم {Fmt('ar').short(date)}."


def wage_business(date):
    return f"وَثْب: سجّل في التطبيق دفع أجور يوم {Fmt('ar').short(date)} ليصلكم الدعم."


def phone_code(code):
    """A Wathb phone code. Android's SMS User Consent API reads it (a 4–10 character code with digits)."""
    return f"رمز وثب: {code}\nلا تعطه لأحد."


def phone_code_masked():
    """What SmsMessage.body keeps: never the code."""
    return phone_code("••••••")
