"""Every SMS template fits one Arabic SMS (70 characters or fewer) with the longest realistic values."""
import datetime

from django.test import SimpleTestCase

from sms import texts


class TextLengthTests(SimpleTestCase):
    def test_every_template_fits_one_arabic_sms(self):
        year = [datetime.date(2026, 1, 1) + datetime.timedelta(days=n) for n in range(365)]
        rendered = {"TEST": [texts.TEST], "SUPPORT_REMINDER": [texts.SUPPORT_REMINDER],
                    "wage_worker": [texts.wage_worker(d) for d in year],
                    "wage_business": [texts.wage_business(d) for d in year],
                    "phone_code": [t for p in texts.PHONE_CODE_TEXTS
                                   for t in (texts.phone_code("999999", p), texts.phone_code_masked(p))]}
        for name, bodies in rendered.items():
            longest = max(bodies, key=len)
            self.assertLessEqual(len(longest), texts.ONE_SEGMENT, f"{name}: {len(longest)} «{longest}»")

    def test_no_names_or_amounts_on_the_lock_screen(self):
        for body in (texts.wage_worker(datetime.date(2026, 12, 28)), texts.wage_business(datetime.date(2026, 12, 28)),
                     texts.SUPPORT_REMINDER):
            self.assertTrue(body.startswith("وَثْب: "))
            self.assertNotIn("₪", body)

    def test_the_code_suits_androids_sms_user_consent(self):
        import re
        # The same pattern as android SmsCodeConsent.extractPhoneCode.
        pattern = re.compile(r"(?<![0-9٠-٩۰-۹])[0-9٠-٩۰-۹]{6}(?![0-9٠-٩۰-۹])")
        for purpose in ("REGISTER", "RESET_PASSWORD", "VERIFY_PHONE", "WAGE_WALLET"):
            body = texts.phone_code("012345", purpose)
            self.assertEqual(pattern.findall(body), ["012345"], purpose)
            self.assertTrue(body.endswith("\nلا تعطه لأحد."))
            masked = texts.phone_code_masked(purpose)
            self.assertNotIn("012345", masked)
            self.assertEqual(masked, body.replace("012345", "••••••"))

    def test_each_purpose_has_its_words(self):
        self.assertTrue(texts.phone_code("1", "REGISTER").startswith("رمز التسجيل في تطبيق وثب: "))
        self.assertTrue(texts.phone_code("1", "RESET_PASSWORD").startswith("رمز استعادة كلمة السر في تطبيق وثب: "))
        self.assertTrue(texts.phone_code("1", "VERIFY_PHONE").startswith("رمز تأكيد رقمك في تطبيق وثب: "))
        self.assertTrue(texts.phone_code("1", "WAGE_WALLET").startswith("رمز تغيير محفظة أجرك في تطبيق وثب: "))
