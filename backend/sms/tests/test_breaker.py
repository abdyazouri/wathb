"""The minimum gap between codes holds after a failed send; the HotSMS circuit breaker (sms.breaker) opens after three
consecutive provider failures, answers «busy» without a code row while open, lets one request through after three
minutes, and closes on its success; HotSMS's HTTP status and error code land on the SMS record; a normal code request
is unaffected."""
import datetime
from unittest import mock

from django.utils import timezone

from sms import breaker, outbox
from sms.models import PhoneCode, SmsMessage, SmsPurpose, SmsState
from sms.tests.helpers import FakeResponse, sent
from sms.tests.test_codes import CodeBase

REFUSED_1402 = FakeResponse(403, {"status": False, "code": 1402, "message": "IP not allowed", "data": {}})


def phone(n):
    return f"05991200{n:02d}"


class GapTests(CodeBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch("sms.ip_alert.report")  # no outbound-IP lookup in tests
        patcher.start()
        self.addCleanup(patcher.stop)

    def provider_calls(self):
        return [c for c in self.fake.calls if c["path"] == "/messages/send"]

    def test_the_gap_holds_after_a_failed_send(self):
        self.fake.answers["POST /messages/send"] = [REFUSED_1402, sent("1")]
        r = self.send()
        self.assertEqual((r.status_code, r.data["error"], r.data["retry_after"]), (502, "send_failed", 60))
        r = self.send(seconds=5)  # at once again: refused before HotSMS
        self.assertEqual((r.status_code, r.data["error"]), (429, "cooldown"))
        self.assertEqual(len(self.provider_calls()), 1)
        self.assertEqual(PhoneCode.objects.count(), 1)
        self.assertEqual(self.send(seconds=61).status_code, 200)  # after the full gap
        self.assertEqual(len(self.provider_calls()), 2)

    def test_a_normal_code_request_is_unaffected(self):
        r = self.send()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.provider_calls()), 1)
        self.assertEqual(SmsMessage.objects.get().state, SmsState.SENT)
        self.assertEqual(SmsMessage.objects.get().provider_http_status, 200)
        self.assertEqual(breaker.snapshot(), {"failures": 0, "opened_at": None, "probing": False})
        r = self.verify(self.last_code())
        self.assertEqual(r.status_code, 200)

    def test_the_providers_status_and_code_land_on_the_record(self):
        self.fake.answers["POST /messages/send"] = [REFUSED_1402]
        self.send()
        m = SmsMessage.objects.get()
        self.assertEqual((m.state, m.provider_http_status, m.provider_code), (SmsState.FAILED, 403, 1402))
        self.assertIn("HTTP 403", m.last_error)
        self.assertIn("1402", m.last_error)
        self.assertNotIn("0599", m.last_error)

    def test_the_breaker_opens_after_three_failures_and_blocks_the_fourth_without_a_code(self):
        self.fake.answers["POST /messages/send"] = [REFUSED_1402] * 3 + [sent("1"), sent("2")]
        for n in range(3):  # three numbers: the gap is per number, the breaker is for everyone
            self.assertEqual(self.send(phone=phone(n), seconds=n).status_code, 502)
        self.assertIsNotNone(breaker.snapshot()["opened_at"])
        before = PhoneCode.objects.count()
        r = self.send(phone=phone(9), seconds=10)
        self.assertEqual((r.status_code, r.data["error"]), (503, "busy"))  # the ordinary «try again later»
        self.assertEqual(PhoneCode.objects.count(), before)  # no code row
        self.assertEqual(len(self.provider_calls()), 3)  # HotSMS not called

    def test_after_three_minutes_one_request_goes_through_and_a_success_closes_it(self):
        self.fake.answers["POST /messages/send"] = [REFUSED_1402] * 3 + [sent("1"), sent("2")]
        for n in range(3):
            self.send(phone=phone(n), seconds=n)
        self.assertEqual(self.send(phone=phone(8), seconds=150).status_code, 503)  # still open
        r = self.send(phone=phone(9), seconds=185)  # 3 minutes after the third failure: the test request
        self.assertEqual(r.status_code, 200)
        self.assertEqual(breaker.snapshot(), {"failures": 0, "opened_at": None, "probing": False})
        self.assertEqual(self.send(phone=phone(10), seconds=186).status_code, 200)  # closed: normal again
        self.assertEqual(len(self.provider_calls()), 5)

    def test_a_failed_test_request_opens_it_again(self):
        self.fake.answers["POST /messages/send"] = [REFUSED_1402] * 4
        for n in range(3):
            self.send(phone=phone(n), seconds=n)
        self.assertEqual(self.send(phone=phone(9), seconds=185).status_code, 502)  # let through, failed
        self.assertEqual(self.send(phone=phone(10), seconds=190).status_code, 503)  # open again
        self.assertEqual(len(self.provider_calls()), 4)


class BreakerStateTests(CodeBase):
    def test_one_test_request_at_a_time(self):
        now = timezone.now()
        for _ in range(3):
            breaker.failure(now)
        later = now + breaker.OPEN_FOR + datetime.timedelta(seconds=1)
        self.assertFalse(breaker.acquire(now))
        self.assertTrue(breaker.acquire(later))  # the test request
        self.assertFalse(breaker.acquire(later))  # others wait while it is in flight
        self.assertTrue(breaker.blocked(later))
        breaker.success()
        self.assertTrue(breaker.acquire(later))
        self.assertFalse(breaker.blocked(later))

    def test_a_refusal_of_one_message_is_not_a_provider_failure(self):
        from sms.hotsms import Answer
        bad_number = Answer(422, {"message": "The mobile field is invalid.", "errors": {}})
        self.assertFalse(breaker.provider_failed(bad_number))
        for status in (401, 403, 429, 500, 503):
            self.assertTrue(breaker.provider_failed(Answer(status, {"status": False, "code": 1})), status)

    def test_a_queued_message_waits_while_open_and_keeps_its_attempts(self):
        now = timezone.now()
        for _ in range(3):
            breaker.failure(now)
        m = outbox.queue("+970599120001", SmsPurpose.WAGE_REMINDER_WORKER, "تذكير", "k-1")
        outbox.run_due()
        m.refresh_from_db()
        self.assertEqual((m.state, m.attempts), (SmsState.QUEUED, 0))
        self.assertEqual(m.next_attempt_at, now + breaker.OPEN_FOR)
        self.assertEqual(m.last_error, outbox.PAUSED)
        self.assertEqual([c for c in self.fake.calls if c["path"] == "/messages/send"], [])
