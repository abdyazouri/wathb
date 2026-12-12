"""«وَثْب يدفع عنكم», the switch: payer on institution programmes only, behind WATHB_PAYS_ENABLED (refused on create
and edit while off), chosen before the start and before any transfer, and the payout helpers that decide the path."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from programmes import payout
from programmes.models import FundingPath, Institution, InstitutionKind, MoneyKind, Payer, Programme, ProgrammeMoney
from programmes.tests.helpers import make_programme

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)
URL = "/api/v1/admin/programmes/"
ON = override_settings(WATHB_PAYS_ENABLED=True)


class SwitchTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599440001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.institution = Institution.objects.create(name="جمعية الوفاء")

    def body(self, **overrides):
        return {"name": "برنامج الخبز", "institution": self.institution.pk, "category": "FOOD",
                "start_date": (TODAY + 10 * DAY).isoformat(), "end_date": (TODAY + 37 * DAY).isoformat(),
                "reference_daily_wage": 4000, "support_per_day": 2000, "support_budget": 1_000_000, **overrides}

    def test_refused_while_the_flag_is_off(self):
        r = self.api.post(URL, self.body(payer="WATHB"), format="json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "payer"))
        created = self.api.post(URL, self.body(), format="json")
        self.assertEqual((created.status_code, created.data["payer"]), (201, "INSTITUTION"))
        r = self.api.patch(f"{URL}{created.data['id']}/", {"payer": "WATHB"}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "payer"))
        self.assertFalse(self.client.get("/api/v1/app/config/").data["wathb_pays_enabled"])

    @ON
    def test_created_with_wathb_paying(self):
        r = self.api.post(URL, self.body(payer="WATHB"), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["payer"], r.data["payer_display"]), ("WATHB", "وَثْب يدفع عنكم"))
        self.assertIn("يدفع وَثْب حصة المؤسسة لكل منشأة يوميًا", r.data["share_payment_method"])
        self.assertTrue(self.client.get("/api/v1/app/config/").data["wathb_pays_enabled"])

    @ON
    def test_changed_only_before_the_start_and_before_any_transfer(self):
        pid = self.api.post(URL, self.body(), format="json").data["id"]
        r = self.api.patch(f"{URL}{pid}/", {"payer": "WATHB"}, format="json")
        self.assertEqual((r.status_code, r.data["payer"]), (200, "WATHB"))
        self.assertIn("يدفع وَثْب", r.data["share_payment_method"])  # the path's default text follows
        ProgrammeMoney.objects.create(programme_id=pid, kind=MoneyKind.INCOMING, amount=1000, on_date=TODAY,
                                      reference="T-1", recorded_by=self.admin)
        r = self.api.patch(f"{URL}{pid}/", {"payer": "INSTITUTION"}, format="json")
        self.assertEqual((r.status_code, r.data["locked_fields"]), (400, ["payer"]))
        started = make_programme(institution=self.institution, start=TODAY - 3 * DAY)
        r = self.api.patch(f"{URL}{started.pk}/", {"payer": "WATHB"}, format="json")
        self.assertEqual(r.status_code, 400)

    @ON
    def test_not_for_a_fund_programme(self):
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        r = self.api.post(URL, self.body(institution=fund.pk, payer="WATHB"), format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("payer", r.data["errors"])


class PayoutHelpersTests(TestCase):
    def test_the_three_answers(self):
        institution = make_programme()
        wathb = make_programme(payer=Payer.WATHB, institution=institution.institution)
        fund = make_programme(funding_path=FundingPath.FUND,
                              institution=Institution.objects.create(name="ص", kind=InstitutionKind.WATHB_FUND))
        rows = [(payout.payer_is_institution(p), payout.wathb_pays(p), payout.daily_paid(p))
                for p in (institution, wathb, fund)]
        self.assertEqual(rows, [(True, False, False), (False, True, True), (False, False, True)])
        self.assertEqual(set(Programme.objects.filter(payout.daily_paid_q())), {wathb, fund})
