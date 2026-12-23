"""Who pays the businesses decides some texts in the institution's web account (/org/): «ما لا تستطيعه المؤسسة» (its
last line), the note under the weekly statements, and what FINANCE sees and does. When the institution pays, they stay
as they were, word for word; when Wathb pays for it («وَثْب يدفع عنكم»), they say that Wathb pays the businesses from
the programme balance, and never that Wathb does not receive or hold money."""
from html import unescape

from django.test import TestCase
from django.urls import reverse

from programmes.models import Institution, MemberRole, Payer
from programmes.tests.helpers import make_member, make_programme

PASSWORD = "Strong-Pass-2026!"

INSTITUTION_PAYS = {
    "ar": {
        "cannot": "تحويل المال عبر وَثْب: وَثْب لا يستلم المال ولا يحوّله ولا يحتفظ به.",
        "note": "يُحسب الكشف حيًّا حتى تُسجَّل دفعة لسطر المنشأة، فيُجمَّد السطر (الأيام والمبلغ). أي يوم يُوثَّق بعد "
                "تجميد أسبوعه يدخل تسوية في كشف الأسبوع التالي المفتوح. وَثْب لا يستلم المال ولا يحوّله: المؤسسة "
                "تدفع من قناتها ونسجّل رقم العملية فقط.",
        "sees": "<td>الكشوف الأسبوعية، التقارير</td>",
        "does": "<td>تسجيل الدفعات، التنزيل</td>",
    },
    "en": {
        "cannot": "Move money through Wathb: Wathb never receives, transfers or holds money.",
        "note": "A statement is computed live until a payment is recorded for a business's line; the line is then "
                "frozen (days and amount). A day verified after its week was frozen goes as an adjustment into the "
                "next open week. Wathb never receives or transfers money: the institution pays from its own channel "
                "and we only record the transaction number.",
        "sees": "<td>Weekly statements, reports</td>",
        "does": "<td>Records payments, downloads</td>",
    },
}
WATHB_PAYS = {
    "ar": {
        "cannot": "تسجيل دفعات المنشآت: وَثْب يدفعها من رصيد البرنامج، وتظهر كل دفعة في صفحة «رصيد البرنامج».",
        "note": "يُحسب الكشف حيًّا من الأيام الموثّقة ولا يُجمَّد، فاليوم الذي يُوثَّق متأخرًا يُحسب في أسبوعه نفسه. "
                "يدفع وَثْب للمنشآت من رصيد البرنامج الذي حوّلته المؤسسة، وتظهر كل دفعة في صفحة «رصيد البرنامج».",
        "sees": "<td>الكشوف الأسبوعية، التقارير، رصيد البرنامج</td>",
        "does": "<td>التنزيل</td>",
    },
    "en": {
        "cannot": "Record payments to businesses: Wathb pays them from the programme balance, and every payment "
                  "appears on the Programme balance page.",
        "note": "A statement is computed live from the verified days and is never frozen: a day verified late counts "
                "in its own week. Wathb pays the businesses from the programme balance the institution transferred, "
                "and every payment appears on the Programme balance page.",
        "sees": "<td>Weekly statements, reports, Programme balance</td>",
        "does": "<td>Downloads</td>",
    },
}
NEVER_RECEIVES = ("لا يستلم", "لا يحتفظ", "قناتها", "never receives", "holds money", "own channel")
UNCHANGED_LINES = {  # the other lines of «ما لا تستطيعه المؤسسة», the same for both payers
    "ar": ["رؤية أرقام الهواتف أو المحافظ أو أرقام عمليات Jawwal Pay أو نصوص الاعتراضات أو أي موقع.",
           "رؤية الأسماء الحقيقية للعمال دون موافقتهم واتفاقية لمشاركة البيانات.",
           "تعديل الأجور أو الأيام أو حالات الدفع بين العامل والمنشأة."],
    "en": ["See phone numbers, wallets, Jawwal Pay transaction numbers, dispute texts or any location.",
           "See workers' real names without their consent and a data-sharing agreement.",
           "Change wages, days or payment states between a worker and a business."],
}


class PayerWordingTests(TestCase):
    def setUp(self):
        self.members = {}
        for payer, key in ((Payer.INSTITUTION, "institution"), (Payer.WATHB, "wathb")):
            programme = make_programme(institution=Institution.objects.create(name=f"Institution {key}"), payer=payer)
            self.members[key] = {
                role: make_member(programme, role, email=f"{role.lower()}-{key}@example.org", password=PASSWORD)
                for role in (MemberRole.MANAGER, MemberRole.FINANCE)}

    def page(self, payer, role, lang, name):
        member = self.members[payer][role]
        member.language = lang
        member.save(update_fields=["language"])
        self.client.logout()
        self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})
        response = self.client.get(reverse(f"programmes:{name}"))
        self.assertEqual(response.status_code, 200)
        return unescape(response.content.decode())

    def test_settings_when_the_institution_pays_are_unchanged(self):
        for lang, text in INSTITUTION_PAYS.items():
            page = self.page("institution", MemberRole.MANAGER, lang, "settings")
            for line in UNCHANGED_LINES[lang] + [text["cannot"]]:
                self.assertIn(f"<li>{line}</li>", page)
            self.assertIn(text["sees"], page)
            self.assertIn(text["does"], page)
            for wathb in WATHB_PAYS.values():
                self.assertNotIn(wathb["cannot"], page)
                self.assertNotIn(wathb["sees"], page)

    def test_settings_when_wathb_pays(self):
        for lang, text in WATHB_PAYS.items():
            page = self.page("wathb", MemberRole.MANAGER, lang, "settings")
            for line in UNCHANGED_LINES[lang] + [text["cannot"]]:
                self.assertIn(f"<li>{line}</li>", page)
            self.assertIn(text["sees"], page)
            self.assertIn(text["does"], page)
            self.assertNotIn(INSTITUTION_PAYS[lang]["does"], page)
            for words in NEVER_RECEIVES:
                self.assertNotIn(words, page)

    def test_statements_when_the_institution_pays_are_unchanged(self):
        for lang, text in INSTITUTION_PAYS.items():
            page = self.page("institution", MemberRole.FINANCE, lang, "statements")
            self.assertIn(f'<p class="note">{text["note"]}</p>', page)
            for wathb in WATHB_PAYS.values():
                self.assertNotIn(wathb["note"], page)

    def test_statements_when_wathb_pays(self):
        for lang, text in WATHB_PAYS.items():
            for role in (MemberRole.MANAGER, MemberRole.FINANCE):
                page = self.page("wathb", role, lang, "statements")
                self.assertIn(f'<p class="note">{text["note"]}</p>', page)
                for words in NEVER_RECEIVES:
                    self.assertNotIn(words, page)
