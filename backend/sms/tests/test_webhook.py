"""GET /hooks/hotsms/dlr/: the key (constant time, 403), stored once, matched by request_id and mobile, unmatched
test reports, a final status never overwritten by UNKNOWN, no outbound call, no key in the logs."""
from unittest import mock

from django.test import TestCase, override_settings

from sms import outbox
from sms.models import DeliveryStatus, SmsDeliveryReport, SmsMessage, SmsPurpose, SmsState
from sms.tests.helpers import DLR_KEY, ON

PHONE = "+970599123456"
RID = "0123456789abcdef"


def report(key=DLR_KEY, rid=RID, to="970599123456", st="2", s="DELIVRD", t="2026-12-09 18:01:02", mid="m1"):
    params = {"key": key, "rid": rid, "mid": mid, "to": to, "st": st, "s": s, "t": t}
    return {k: v for k, v in params.items() if v is not None}


@override_settings(**ON)
@mock.patch("sms.hotsms.requests.request", side_effect=AssertionError("no outbound call in the webhook"))
class WebhookTests(TestCase):
    url = "/hooks/hotsms/dlr/"

    def setUp(self):
        self.m = outbox.queue(PHONE, SmsPurpose.TEST, "x", "w1")
        SmsMessage.objects.filter(pk=self.m.pk).update(state=SmsState.SENT, request_id=RID)

    def test_the_key(self, _):
        for params in (report(key=None), report(key="wrong"), report(key=DLR_KEY[:-1])):
            self.assertEqual(self.client.get(self.url, params).status_code, 403)
        with override_settings(HOTSMS_DLR_KEY=""):
            self.assertEqual(self.client.get(self.url, report(key="")).status_code, 403)
        self.assertEqual(SmsDeliveryReport.objects.count(), 0)
        self.assertEqual(self.client.post(self.url, report()).status_code, 405)

    def test_delivered_matched_and_stored_once(self, _):
        for _ in range(2):
            self.assertEqual(self.client.get(self.url, report()).status_code, 200)
        r = SmsDeliveryReport.objects.get()
        self.assertEqual((r.message, r.mobile, r.status, r.status_code, r.mid), (self.m, "970599123456", "DELIVRD",
                                                                                "2", "m1"))
        self.m.refresh_from_db()
        self.assertEqual((self.m.delivery_status, self.m.dlr_time), (DeliveryStatus.DELIVERED, "2026-12-09 18:01:02"))
        self.assertIsNotNone(self.m.delivery_reported_at)

    def test_each_status(self, _):
        for st, s, expected in (("5", "UNDELIV", DeliveryStatus.UNDELIVERED), ("3", "EXPIRED", DeliveryStatus.EXPIRED),
                                ("8", "REJECTD", DeliveryStatus.REJECTED), ("", "DELIVRD", DeliveryStatus.DELIVERED)):
            self.client.get(self.url, report(st=st, s=s, t=f"t{st}{s}"))
            self.m.refresh_from_db()
            self.assertEqual(self.m.delivery_status, expected, s)

    def test_a_final_status_is_not_overwritten_by_unknown(self, _):
        self.client.get(self.url, report(st="5", s="UNDELIV"))
        self.client.get(self.url, report(st="", s="UNKNOWN", t="later"))
        self.m.refresh_from_db()
        self.assertEqual(self.m.delivery_status, DeliveryStatus.UNDELIVERED)
        self.assertEqual(SmsDeliveryReport.objects.count(), 2)

    def test_unknown_request_id_the_portal_test_is_stored_unmatched(self, _):
        self.assertEqual(self.client.get(self.url, report(rid="ffffffffffffffff")).status_code, 200)
        self.assertIsNone(SmsDeliveryReport.objects.get().message)
        self.m.refresh_from_db()
        self.assertEqual(self.m.delivery_status, "")

    def test_mobile_in_972_form_matches(self, _):
        self.client.get(self.url, report(to="972599123456"))
        self.assertEqual(SmsDeliveryReport.objects.get().message, self.m)
        self.m.refresh_from_db()
        self.assertEqual(self.m.delivery_status, DeliveryStatus.DELIVERED)

    def test_mobile_must_agree(self, _):
        self.client.get(self.url, report(to="970569999999"))
        self.assertIsNone(SmsDeliveryReport.objects.get().message)

    def test_no_key_or_query_in_the_logs(self, _):
        with self.assertLogs("sms", level="INFO") as logs:
            self.client.get(self.url, report())
            self.client.get(self.url, report(rid="ffffffffffffffff"))
        joined = "\n".join(logs.output)
        for secret in (DLR_KEY, "970599123456", "key="):
            self.assertNotIn(secret, joined)
