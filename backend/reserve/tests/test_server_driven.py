"""The apps show «الرصيد المحجوز» only when the server says so for this business (the setting on and its programme, or
money left in its balance), so it appears by itself when the setting is turned on, with no new app build; every
deadline, fee and rule sentence the apps show comes from the API and follows the settings."""
from django.test import TestCase
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from reserve import ledger
from reserve.models import EntryKind
from reserve.tests.helpers import PastWeekFixture, WeekFixture
from reserve.tests.test_weeks import ON


class VisibilityTests(WeekFixture, TestCase):
    def setUp(self):
        self.wathb_setup(members=1)
        self.outsider = self.business("خارج البرامج")

    def show(self, business):
        api = APIClient()
        api.force_authenticate(business.user)
        return api.get("/api/v1/programmes/reserve/").data["show"]

    def test_off_hidden_on_shown_for_the_programmes_businesses_only(self):
        self.assertFalse(self.show(self.members[0]))
        with self.settings(RESERVED_WAGES_ENABLED=True):  # turned on: shown at the next load, no app change
            self.assertTrue(self.show(self.members[0]))
            self.assertFalse(self.show(self.outsider))

    def test_money_left_keeps_it_shown_after_the_setting_is_off(self):
        from django.db import transaction
        with transaction.atomic():
            ledger.move(ledger.account_for(self.p, self.members[0]), EntryKind.TOPUP, 500)
        self.assertTrue(self.show(self.members[0]))


@ON
class TextsTests(PastWeekFixture, TestCase):
    def setUp(self):
        self.past_setup()
        self.api = APIClient()
        self.api.force_authenticate(self.members[0].user)

    def test_deadlines_and_fees_come_from_the_settings(self):
        data = self.api.get("/api/v1/programmes/reserve/").data
        self.assertEqual(data["rules"]["refund_days"], 3)
        self.assertIn("٣ أيام", data["texts"]["refund_note"])
        self.assertIn("تُخصم رسوم التحويل", data["accounts"][0]["refund_confirm"])
        with self.settings(RESERVE_REFUND_DAYS=5, RESERVE_REFUND_FEE_BEARER="wathb", RESERVE_MANUAL_PAYOUT_HOURS=12):
            data = self.api.get("/api/v1/programmes/reserve/").data
            self.assertEqual(data["rules"]["refund_days"], 5)
            self.assertIn("٥ أيام", data["texts"]["refund_note"])
            self.assertIn("يتحمّل وَثْب", data["texts"]["refund_note"])
            admin = APIClient()
            admin.force_authenticate(self.admin)
            texts = admin.get("/api/v1/admin/reserve/rules/").data["texts"]
            self.assertIn("١٢ ساعة", texts["payout_due_note"])

    def test_the_wage_lines_come_from_the_server(self):
        task = self.assignment()
        _create_wage_obligation(task)
        from wages.models import WageObligation
        wage = WageObligation.objects.get()
        info = self.api.get(f"/api/v1/wages/{wage.pk}/payment/").data
        self.assertIn("يدفع وَثْب هذا الأجر", info["wathb_note"])
        rows = self.api.get("/api/v1/wages/").data
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        self.assertEqual(rows[0]["payer_note"], "يدفعه وَثْب كاملًا من رصيدكم المحجوز")


