"""On a reserved day the business is never asked to pay: «الدفع لم يتم» tells it Wathb transfers again (the
re-transfer stays with the admin), «الدفع تم» does not say it paid, and a wallet the admin changes goes on the payout
not yet sent. Days without the reserved balance keep their texts."""
from django.test import TestCase
from rest_framework.test import APIClient

from assignments.views import _create_wage_obligation
from notifications.models import Notification, NotificationType
from reserve.models import PayoutStatus, WagePayout
from reserve.tests.helpers import PastWeekFixture
from reserve.tests.test_sending import SendingBase
from reserve.tests.test_weeks import ON
from wages.models import PaymentDeclaration, WageObligation


@ON
class ReservedDayNeverAsksTheBusinessToPay(SendingBase, TestCase):
    def worker_says_not_received(self):
        self.send()
        wage = WageObligation.objects.get()
        worker = APIClient()
        worker.force_authenticate(self.task.worker)
        worker.post(f"/api/v1/wages/{wage.pk}/dispute-payment/", {"reason": "لم يصل"}, format="json")
        return wage, PaymentDeclaration.objects.get()

    def settle(self, action):
        wage, declaration = self.worker_says_not_received()
        r = self.api.post(f"/api/v1/wages/{wage.pk}/declarations/{declaration.pk}/verify/",
                          {"action": action, "review_notes": "راجعنا الكشف"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        business = Notification.objects.get(recipient=self.task.job.business.user,
                                            notification_type__in=["PAYMENT_REJECTED", "PAYMENT_VERIFIED"])
        worker = Notification.objects.get(recipient=self.task.worker,
                                          notification_type__in=["PAYMENT_REJECTED", "PAYMENT_VERIFIED"])
        return business, worker

    def test_payment_not_made_tells_the_business_wathb_transfers_again(self):
        business, worker = self.settle("reject")
        self.assertEqual(business.title, "يحوّل وَثْب الأجر من جديد")
        self.assertIn("سيحوّله وَثْب من جديد من رصيدكم المحجوز", business.body)
        self.assertIn("لا تدفعوا هذا الأجر بأنفسكم", business.body)
        self.assertNotIn("ادفع الأجر", business.body)
        self.assertIn("سيحوّل وَثْب أجرك من جديد", worker.body)
        self.assertNotIn("صاحب العمل", worker.body)
        self.assertEqual(WagePayout.objects.get().status, PayoutStatus.QUEUED)  # the re-transfer stays with the admin

    def test_payment_made_does_not_say_the_business_paid(self):
        business, _ = self.settle("verify")
        self.assertIn("تحويل وَثْب", business.body)
        self.assertNotIn("دفعك", business.body)

    def test_the_admin_changes_the_wallet_before_the_new_transfer(self):
        self.worker_says_not_received()
        wage = WageObligation.objects.get()
        r = self.api.post(f"/api/v1/wages/{wage.pk}/declarations/{PaymentDeclaration.objects.get().pk}/verify/",
                          {"action": "reject", "review_notes": "رقم خاطئ"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api.post(f"/api/v1/admin/assignments/{self.task.pk}/payee-wallet/",
                              {"provider": "JAWWAL_PAY", "wallet": "0599000777", "note": "رقم صحيح"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        payout = WagePayout.objects.get()
        self.assertEqual(payout.payee_wallet, "+970599000777")  # Wathb's next transfer goes to the new wallet
        note = Notification.objects.get(notification_type=NotificationType.PAYEE_WALLET_CHANGED)
        self.assertIn("سيحوّل وَثْب الأجر إليها", note.body)
        self.assertNotIn("حوّل الأجر إليها.", note.body)

    def test_a_sent_payout_keeps_its_wallet(self):
        self.send()
        r = self.api.post(f"/api/v1/admin/assignments/{self.task.pk}/payee-wallet/",
                          {"provider": "JAWWAL_PAY", "wallet": "0599000777", "note": "رقم"}, format="json")
        self.assertEqual(r.status_code, 409)


class RegularWageKeepsItsText(PastWeekFixture, TestCase):
    def test_an_unsupported_day_still_asks_the_business(self):
        from wages.views import _notify_settlement
        self.past_setup()
        regular = self.assignment(business=self.business("خارج البرامج"))
        _create_wage_obligation(regular)
        wage = WageObligation.objects.get(assignment=regular)
        _notify_settlement(wage, False, "لم يصل")
        self.assertTrue(Notification.objects.filter(title="مطلوب دفع الأجر من جديد").exists())
