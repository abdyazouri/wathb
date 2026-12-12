"""«تم الحل» for a fund daily payment the business marked «لم يصلني»: a required note, once, audited; the payment
itself does not change."""
from rest_framework.test import APIClient

from audit.models import AuditEvent
from fund import daily
from fund.models import DailyPayment
from fund.tests.test_daily import D1, DailyBase


class DailyResolveTests(DailyBase):
    def setUp(self):
        super().setUp()
        self.work(self.worker())
        self.payment = daily.record_payment(self.p, self.b, D1, "JP-FUND-9", self.admin)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def resolve(self, **body):
        return self.api.post(f"/api/v1/admin/fund/daily/payments/{self.payment.pk}/resolve/", body, format="json")

    def test_only_a_not_received_payment_with_a_note_once(self):
        self.assertEqual(self.resolve(notes="x").status_code, 404)  # the business has not answered
        daily.respond_to_payment(self.payment, self.b.user, received=False)
        self.assertEqual(self.resolve(notes="  ").status_code, 400)
        r = self.resolve(notes="اتصلنا بالمنشأة: وصل التحويل متأخرًا")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNotNone(r.data["payment"]["admin_resolved_at"])
        self.assertEqual(r.data["payment"]["admin_resolution_notes"], "اتصلنا بالمنشأة: وصل التحويل متأخرًا")
        payment = DailyPayment.objects.get(pk=self.payment.pk)
        self.assertEqual((payment.business_status, payment.reference, payment.amount),
                         ("NOT_RECEIVED", "JP-FUND-9", self.payment.amount))
        event = AuditEvent.objects.get(action="daily_support_issue_resolved")
        self.assertEqual((event.actor, event.object_id), (self.admin, str(payment.pk)))
        self.assertEqual(self.resolve(notes="again").status_code, 409)

    def test_admins_only(self):
        daily.respond_to_payment(self.payment, self.b.user, received=False)
        api = APIClient()
        api.force_authenticate(self.b.user)
        self.assertEqual(api.post(f"/api/v1/admin/fund/daily/payments/{self.payment.pk}/resolve/", {"notes": "x"},
                                  format="json").status_code, 403)
