"""«دفعات الدعم» for the business: its own daily support days (paid with the reference masked, ready, waiting, held),
newest first; confirming receipt or «لم يصلني» once, audited, «لم يصلني» telling the admins; the answer shown in the
admin «الدفع اليومي»; a business sees and answers only its own days."""
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from fund import daily
from fund.tests.test_daily import D1, DAY, DailyBase
from notifications.models import Notification, NotificationType

URL = "/api/v1/programmes/daily-support/"


class BusinessSupportTests(DailyBase):
    def setUp(self):
        super().setUp()
        self.owner = self.b.user
        self.work(self.worker(), day=D1)  # confirmed: ready, then paid
        self.payment = daily.record_payment(self.p, self.b, D1, "JP-TRF-778899", self.admin)
        self.work(self.worker(), status="AWAITING_ACK", proof="", day=D1 + DAY)  # waiting for a worker

    def days(self, user=None):
        r = self.client.get(URL, **self.auth(user or self.owner))
        self.assertEqual(r.status_code, 200, r.content)
        return r.data

    def test_the_business_sees_its_days_newest_first(self):
        rows = self.days()
        self.assertEqual([r["date"] for r in rows], [(D1 + DAY).isoformat(), D1.isoformat()])
        waiting, paid = rows
        self.assertEqual((waiting["state"], waiting["payment_id"], waiting["can_respond"]), ("WAITING", None, False))
        self.assertIn("بانتظار تأكيد", waiting["state_display"])
        self.assertEqual((paid["state"], paid["state_display"], paid["workers"], paid["amount"]),
                         ("PAID", "وصلتكم", 1, 2_000))
        self.assertEqual(paid["reference"], "••••8899")
        self.assertNotIn("JP-TRF", str(rows))
        self.assertEqual((paid["status"], paid["status_display"], paid["can_respond"]),
                         ("PENDING", "بانتظار تأكيدك", True))
        self.assertEqual(paid["programme"], {"id": self.p.pk, "name": self.p.name})
        self.assertIsNotNone(paid["paid_at"])

    def test_held_by_a_complaint(self):
        task = self.work(self.worker(), status="DISPUTED", proof="", day=D1 + 2 * DAY)
        Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=task, raised_by=task.worker,
                               description="x", status=DisputeStatus.OPEN)
        held = next(r for r in self.days() if r["date"] == (D1 + 2 * DAY).isoformat())
        self.assertEqual((held["state"], held["state_display"]), ("HELD", "موقوفة لشكوى"))

    def test_confirm_once(self):
        r = self.client.post(f"{URL}{self.payment.pk}/confirm/", **self.auth(self.owner))
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.data["status"], r.data["can_respond"]), ("CONFIRMED", False))
        self.assertTrue(AuditEvent.objects.filter(action="daily_support_confirmed", object_id=str(self.payment.pk))
                        .exists())
        again = self.client.post(f"{URL}{self.payment.pk}/not-received/", **self.auth(self.owner))
        self.assertEqual(again.status_code, 409)
        self.assertFalse(Notification.objects.filter(
            notification_type=NotificationType.DAILY_SUPPORT_NOT_RECEIVED).exists())

    def test_not_received_tells_the_admins(self):
        r = self.client.post(f"{URL}{self.payment.pk}/not-received/", **self.auth(self.owner))
        self.assertEqual((r.status_code, r.data["status"], r.data["status_display"]),
                         (200, "NOT_RECEIVED", "قلت إنها لم تصلك"))
        self.assertTrue(AuditEvent.objects.filter(action="daily_support_not_received").exists())
        note = Notification.objects.get(recipient=self.admin,
                                        notification_type=NotificationType.DAILY_SUPPORT_NOT_RECEIVED)
        self.assertIn("لم تصلها", note.body)
        admin_rows = self.client.get(f"/api/v1/admin/fund/daily/?from={D1}&to={D1}", **self.auth()).data
        payment = admin_rows[0]["days"][0]["payment"]
        self.assertEqual((payment["business_status"], payment["business_status_display"]),
                         ("NOT_RECEIVED", "المنشأة لم تستلم"))
        self.assertIsNotNone(payment["business_responded_at"])

    def test_only_its_own_days(self):
        other_programme = self.programme([3], name="آخر")
        other = other_programme.memberships.first().business
        self.assertEqual(self.days(other.user), [])  # not activated, and never another business's days
        self.assertEqual(self.client.post(f"{URL}{self.payment.pk}/confirm/", **self.auth(other.user)).status_code,
                         404)
        self.assertEqual(self.client.get(URL, **self.auth(self.worker())).status_code, 403)
        self.assertEqual(self.client.get(URL, **self.auth()).status_code, 403)  # admins use «الدفع اليومي»
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.business_status, "PENDING")
