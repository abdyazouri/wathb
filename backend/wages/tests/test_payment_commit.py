"""Once the provider confirms a transfer, the payment and its reference are committed: a later
failure (the worker's notification, building the response) never rolls them back, and no second
transfer can start. Runs in autocommit (APITransactionTestCase), as production does."""
from unittest import mock

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITransactionTestCase

from audit.models import AuditEvent
from notifications.models import Notification
from wages.models import (
    PaymentAttempt, PaymentAttemptStatus, PaymentDeclaration, PaymentDeclarationStatus,
    WageObligation, WageObligationStatus,
)
from wages.payments.fake import VALID_CODE, FakeProvider
from wages.tests.test_payments import AUTOMATIC, _fixture
from yawmiyati.tests.forced_failures import FAILURES


@AUTOMATIC
class ConfirmedPaymentIsCommittedTests(APITransactionTestCase):

    def setUp(self):
        FakeProvider.reset()
        _fixture(self)
        self.client.raise_request_exception = False
        self.client.force_authenticate(user=self.biz_user)

    def initiate(self):
        return self.client.post(reverse("wage-payment-initiate", args=[self.obligation.pk]), {}, format="json")

    def confirm(self):
        return self.client.post(reverse("wage-payment-confirm", args=[self.obligation.pk]),
                                {"code": VALID_CODE}, format="json")

    def info(self):
        return self.client.get(reverse("wage-payment", args=[self.obligation.pk]))

    def assert_paid_with_reference(self):
        self.assertEqual(WageObligation.objects.get(pk=self.obligation.pk).status, WageObligationStatus.AWAITING_ACK)
        attempt = PaymentAttempt.objects.get(wage_obligation=self.obligation)
        self.assertEqual(attempt.status, PaymentAttemptStatus.SUCCEEDED)
        self.assertTrue(attempt.provider_reference)
        declaration = PaymentDeclaration.objects.get(wage_obligation=self.obligation)
        self.assertEqual((declaration.provider_confirmed, declaration.transaction_reference, declaration.status),
                         (True, attempt.provider_reference, PaymentDeclarationStatus.SUBMITTED))
        self.assertTrue(AuditEvent.objects.filter(action="payment_succeeded", object_id=str(attempt.pk)).exists())
        self.assertEqual(len(FakeProvider.completed), 1)

    def assert_no_second_transfer(self):
        r = self.initiate()
        self.assertEqual(r.status_code, status.HTTP_409_CONFLICT, r.content)
        r = self.confirm()  # a double tap answers with the paid wage; nothing moves
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.content)
        self.assertEqual(PaymentAttempt.objects.filter(wage_obligation=self.obligation).count(), 1)
        self.assertEqual(len(FakeProvider.completed), 1)

    def test_failed_notification_after_confirmation_keeps_the_payment(self):
        for name, failure in FAILURES.items():
            with self.subTest(failure=name):
                PaymentDeclaration.objects.all().delete()
                PaymentAttempt.objects.all().delete()
                WageObligation.objects.filter(pk=self.obligation.pk).update(status=WageObligationStatus.DUE)
                FakeProvider.reset()
                self.assertEqual(self.initiate().status_code, status.HTTP_200_OK)
                with mock.patch.object(Notification.objects, "create", side_effect=failure), \
                        self.assertLogs("wages.payment_views", level="ERROR"):
                    r = self.confirm()
                self.assertEqual(r.status_code, status.HTTP_200_OK, r.content)
                self.assertEqual(r.json()["status"], WageObligationStatus.AWAITING_ACK)
                self.assert_paid_with_reference()
                self.assertFalse(Notification.objects.filter(notification_type="PAYMENT_DECLARED").exists())
                self.assert_no_second_transfer()

    def test_notification_is_sent_after_commit(self):
        self.initiate()
        self.assertEqual(self.confirm().status_code, status.HTTP_200_OK)
        note = Notification.objects.get(recipient=self.worker, notification_type="PAYMENT_DECLARED")
        self.assertEqual(note.related_id, str(self.obligation.pk))

    def test_failure_building_the_response_keeps_the_payment(self):
        self.initiate()
        with mock.patch("wages.payment_views._payment_info", side_effect=RuntimeError("forced failure")):
            r = self.confirm()
        self.assertEqual(r.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assert_paid_with_reference()
        self.assert_no_second_transfer()

    def test_reconciled_payment_is_committed_before_anything_else(self):
        """A timeout after the money moved: the provider's later «done» is committed by the screen or
        by «إرسال», even if building their answer then fails."""
        for screen in ("info", "initiate"):
            with self.subTest(screen=screen):
                PaymentDeclaration.objects.all().delete()
                PaymentAttempt.objects.all().delete()
                WageObligation.objects.filter(pk=self.obligation.pk).update(status=WageObligationStatus.DUE)
                FakeProvider.reset()
                self.initiate()
                FakeProvider.script = ["TIMEOUT_AFTER_SUCCESS"]
                self.assertEqual(self.confirm().status_code, status.HTTP_504_GATEWAY_TIMEOUT)
                self.assertEqual(PaymentAttempt.objects.get().status, PaymentAttemptStatus.UNKNOWN)
                with mock.patch("wages.payment_views._payment_info", side_effect=RuntimeError("forced failure")):
                    r = getattr(self, screen)()
                self.assertEqual(r.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
                self.assert_paid_with_reference()
                self.assert_no_second_transfer()
