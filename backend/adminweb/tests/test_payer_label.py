"""«من يدفع» on the panel's programme list and programme page: absent for a FUND programme (the fund pays it; its
payer is never read), present for an institution programme, in Arabic and English, as both phone apps show it."""
from adminweb.tests.helpers import PanelBase
from programmes.models import Institution
from programmes.tests.helpers import make_programme

LABELS = {"ar": ("من يدفع", "المؤسسة تدفع بنفسها"), "en": ("Who pays", "The institution pays")}


class PayerLabelTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        fund = Institution.objects.create(name="صندوق وَثْب", kind="WATHB_FUND")
        self.fund_programme = make_programme(name="برنامج الصندوق", institution=fund, funding_path="FUND")
        self.institution_programme = make_programme(name="برنامج المؤسسة")  # the institution pays

    def test_the_programme_page(self):
        for lang, (field, value) in LABELS.items():
            page = self.client.get(f"/ops/programmes/{self.fund_programme.pk}/?lang={lang}")
            labels = [label for label, _ in page.context["fields"]]
            self.assertNotIn(field, labels, lang)
            self.assertNotContains(page, value)
            page = self.client.get(f"/ops/programmes/{self.institution_programme.pk}/?lang={lang}")
            self.assertIn((field, value), page.context["fields"], lang)

    def test_the_programme_list(self):
        for lang, (_, value) in LABELS.items():
            page = self.client.get(f"/ops/programmes/?lang={lang}")
            payer = {row["name"]: row["payer"] for row in page.context["rows"]}
            self.assertEqual(payer, {"برنامج الصندوق": "", "برنامج المؤسسة": value}, lang)
            self.assertContains(page, f"<small>{value}</small>", count=1)
