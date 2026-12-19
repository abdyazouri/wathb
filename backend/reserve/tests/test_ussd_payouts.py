"""«الأجور المستحقة»: Jawwal Pay's transfer code (*268*1*<number>*<shekels>#) as a server-drawn action on each queued
payout, the apps opening its url in the dialer one worker after another; the admin then marks the row, the reference
from Jawwal Pay's message optional. On the demo service nothing can dial: no url and nothing to copy, whatever the app."""
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from audit.models import AuditEvent
from notifications.models import Notification
from reserve.models import WagePayout
from reserve.tests.helpers import WAGE, PastWeekFixture
from reserve.tests.test_weeks import ON
from wages.payments.collect import DEMO_NO_DIAL, USSD_KEY

SHORTCUT = override_settings(JAWWAL_PAY_USSD_SHORTCUT_ENABLED=True)
DEMO = override_settings(DEMO_MODE=True)


@ON
class PayoutDialActionTests(PastWeekFixture, TestCase):

    def setUp(self):
        self.past_setup()
        _create_wage_obligation(self.assignment())
        self.payout = WagePayout.objects.get()
        self.local = "0" + self.payout.payee_wallet[4:]
        self.code = f"*268*1*{self.local}*{WAGE // 100}#"
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def row(self):
        return self.api.get("/api/v1/admin/reserve/payouts/").data[0]

    def ussd(self):
        return [a for a in self.row()["actions"] if a["key"] == USSD_KEY]

    def sent(self, **body):
        return self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/sent/", body, format="json")

    def test_off_by_default(self):
        self.assertEqual(self.row()["actions"], [])
        r = self.sent(via=USSD_KEY)  # no reference without the shortcut: refused as before
        self.assertEqual((r.status_code, r.data["error"]), (400, "reference"))

    @SHORTCUT
    def test_the_dial_action(self):
        self.assertEqual(self.payout.payee_provider, "JAWWAL_PAY")
        [action] = self.ussd()
        self.assertEqual(action["code"], self.code)
        self.assertEqual(action["url"], "tel:" + self.code.replace("#", "%23"))
        self.assertIsNone(action["note"])
        self.assertIn(self.code, action["confirm"])  # what an app that cannot dial shows before posting it
        self.assertNotIn("*110*", str(self.row()))

    @SHORTCUT
    def test_only_for_jawwal_pay_and_whole_shekels(self):
        from django.db.models import F
        rows = WagePayout.objects.filter(pk=self.payout.pk)
        rows.update(wage=WAGE + 50, business_share=F("business_share") + 50)  # the shares add up to the wage
        self.assertEqual(self.ussd(), [])
        rows.update(wage=WAGE, business_share=F("business_share") - 50, payee_provider="PALPAY")
        self.assertEqual(self.ussd(), [])

    @SHORTCUT
    def test_an_app_that_posts_it_gets_the_code_and_nothing_moves(self):
        r = self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/actions/{USSD_KEY}/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.code, r.data["message"])
        self.assertEqual(WagePayout.objects.get().status, "QUEUED")
        self.assertTrue(AuditEvent.objects.filter(action="payout_provider_action").exists())

    @SHORTCUT
    def test_marked_without_a_reference_once_and_again(self):
        r = self.sent(via=USSD_KEY)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["transfers"][0]["reference"]), ("SENT", f"USSD-{self.payout.pk}-1"))
        r = self.sent(via=USSD_KEY)  # a double tap: the same transfer, nothing new
        self.assertEqual((r.status_code, len(r.data["transfers"])), (200, 1))
        self.assertEqual(self.sent().status_code, 400)  # without via, a reference is still required

    def worker_declaration(self):
        """What the worker's app reads: the wage's latest payment record."""
        worker = APIClient()
        worker.force_authenticate(self.payout.obligation.assignment.worker)
        wage = worker.get(reverse("wage-detail", args=[self.payout.obligation_id])).data
        return wage["declarations"][0]

    @SHORTCUT
    def test_the_worker_never_sees_our_own_record_id(self):
        """Recorded without Jawwal Pay's number: USSD-<payout>-<n> stays the admin's record id; the worker sees that
        it was sent through Jawwal Pay and when, and no number."""
        with self.captureOnCommitCallbacks(execute=True):  # the worker's notification is sent after commit
            r = self.sent(via=USSD_KEY)
        transfer = r.data["transfers"][0]
        self.assertEqual((transfer["reference"], transfer["reference_entered"]), (f"USSD-{self.payout.pk}-1", False))
        d = self.worker_declaration()
        self.assertEqual((d["transaction_reference"], d["payment_method"]), ("", "JAWWAL_PAY"))
        self.assertTrue(d["payment_date"] and d["declared_at"])
        self.assertNotIn("USSD-", str(d))
        notices = list(Notification.objects.filter(recipient=self.payout.obligation.assignment.worker,
                                                   notification_type="PAYMENT_DECLARED").values_list("title", "body"))
        self.assertEqual(len(notices), 1)
        self.assertNotIn("USSD-", str(notices))

    @SHORTCUT
    def test_the_reference_from_jawwal_pays_message_when_given(self):
        r = self.sent(via=USSD_KEY, reference=" JP-778 ")
        self.assertEqual((r.status_code, r.data["transfers"][0]["reference"]), (200, "JP-778"))
        self.assertTrue(r.data["transfers"][0]["reference_entered"])
        self.assertEqual(self.worker_declaration()["transaction_reference"], "JP-778")  # the worker sees a real one

    @SHORTCUT
    def test_a_new_number_after_a_transfer_that_did_not_arrive(self):
        self.sent(via=USSD_KEY)
        r = self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/failed/", {"reason": "لم يصل"})
        self.assertEqual((r.status_code, r.data["status"]), (200, "QUEUED"))
        # The first record, which had no number, is the one marked as not received.
        self.assertEqual(list(self.payout.obligation.declarations.values_list("status", flat=True)), ["REJECTED"])
        self.assertEqual(WagePayout.objects.get().obligation.status, "DUE")
        r = self.sent(via=USSD_KEY)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([t["reference"] for t in r.data["transfers"]],
                         [f"USSD-{self.payout.pk}-1", f"USSD-{self.payout.pk}-2"])
        self.assertEqual(sorted(self.payout.obligation.declarations.values_list("status", flat=True)),
                         ["REJECTED", "SUBMITTED"])

    @SHORTCUT
    @DEMO
    def test_the_demo_never_dials(self):
        [action] = self.ussd()
        self.assertEqual((action["code"], action["url"], action["note"]), (self.code, None, DEMO_NO_DIAL))
        self.assertNotIn("tel:", str(self.row()))
        r = self.api.post(f"/api/v1/admin/reserve/payouts/{self.payout.pk}/actions/{USSD_KEY}/")
        self.assertIn(DEMO_NO_DIAL, r.data["message"])
