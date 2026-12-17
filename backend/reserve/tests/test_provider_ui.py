"""Paying through a provider is drawn by the apps from what the server sends: a payment card (collection) on the
business's «الرصيد المحجوز» and on «تحويل الأجر», and payout buttons (single and batch) on the admin's list. Nothing
is sent until the provider is on; the preview (samples, nothing created or sent) shows only on the demo service."""
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from audit.models import AuditEvent
from reserve.models import WagePayout
from reserve.tests.helpers import PastWeekFixture, WeekFixture
from reserve.tests.test_weeks import ON

PREVIEW = override_settings(DEMO_MODE=True, PAYMENT_UI_PREVIEW=True)


@ON
class ReserveCardTests(WeekFixture, TestCase):
    def setUp(self):
        self.wathb_setup(members=1)
        request, *_ = self.times()
        from reserve import weeks
        weeks.open_weeks(request + self.H)  # a seat waiting for the transfer
        self.api = APIClient()
        self.api.force_authenticate(self.members[0].user)

    def account(self):
        return self.api.get("/api/v1/programmes/reserve/").data["accounts"][0]

    def test_nothing_until_on_and_never_the_preview_outside_the_demo(self):
        self.assertIsNone(self.account()["collect"])
        with self.settings(PAYMENT_UI_PREVIEW=True):  # production: DEMO_MODE off
            self.assertIsNone(self.account()["collect"])

    @PREVIEW
    def test_the_preview_card_on_the_demo(self):
        card = self.account()["collect"]
        self.assertEqual([l["label"] for l in card["lines"]], ["رمز الدفع", "المبلغ", "المرجع"])
        self.assertTrue(card["qr"].startswith("PREVIEW-"))
        self.assertIn("معاينة", card["note"])


@ON
class PayoutActionTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        _create_wage_obligation(self.assignment())
        self.payout = WagePayout.objects.get()
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def test_no_buttons_and_refused_until_on(self):
        self.assertEqual(self.api.get("/api/v1/admin/reserve/payouts/").data[0]["actions"], [])
        self.assertEqual(self.api.get("/api/v1/admin/reserve/rules/").data["payout_batch_actions"], [])
        r = self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/actions/send_provider/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.api.post("/api/v1/admin/reserve/payouts/batch/send_all/").status_code, 400)
        self.assertEqual(WagePayout.objects.get().status, "QUEUED")

    @PREVIEW
    def test_the_preview_buttons_send_nothing_and_are_audited(self):
        actions = self.api.get("/api/v1/admin/reserve/payouts/").data[0]["actions"]
        self.assertEqual([a["key"] for a in actions], ["send_provider"])
        r = self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/actions/send_provider/")
        self.assertEqual((r.status_code, r.data["message"]), (200, "معاينة: لم يُرسل شيء."))
        self.assertEqual(WagePayout.objects.get().status, "QUEUED")
        r = self.api.post("/api/v1/admin/reserve/payouts/batch/send_all/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(AuditEvent.objects.filter(action__startswith="payout_provider_").count(), 2)


class WageCardTests(PastWeekFixture, TestCase):
    """A regular wage the business pays its worker: the card on «تحويل الأجر» when the provider is on."""

    def test_the_wage_card_only_in_the_preview(self):
        self.past_setup()
        regular = self.assignment(business=self.business("خارج البرامج"))
        _create_wage_obligation(regular)
        from wages.models import WageObligation
        wage = WageObligation.objects.get(assignment=regular)
        api = APIClient()
        api.force_authenticate(regular.job.business.user)
        self.assertIsNone(api.get(f"/api/v1/wages/{wage.pk}/payment/").data["collect"])
        with self.settings(DEMO_MODE=True, PAYMENT_UI_PREVIEW=True):
            card = api.get(f"/api/v1/wages/{wage.pk}/payment/").data["collect"]
        self.assertEqual(card["lines"][1]["copy"], str(wage.amount // 100))
