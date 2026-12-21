"""The SMS outbox: queue only writes, idempotent; the background run never waits in the request; one request per
recipient, without the plus; automatic retries only when HotSMS was certainly not reached; UNKNOWN (never resent)
when unsure; FILTERED; FAILED on HotSMS's refusal; the token in the header only; no phone or text in the logs."""
import datetime
from unittest import mock

import requests
from django.test import TestCase, override_settings
from django.utils import timezone
from urllib3.exceptions import MaxRetryError, NameResolutionError, NewConnectionError, ProtocolError

from accounts.models import User
from sms import breaker, hotsms, outbox
from sms.models import SmsMessage, SmsPurpose, SmsState
from sms.tests.helpers import ON, TOKEN, FakeHotSMS, FakeResponse, sent

PHONE = "+970599123456"
URL = "https://hotsms.ps/api/rest/v2/messages/send"


def refused():
    return requests.exceptions.ConnectionError(MaxRetryError(None, URL, reason=NewConnectionError(None, "refused")))


def no_dns():
    return requests.exceptions.ConnectionError(
        MaxRetryError(None, URL, reason=NameResolutionError("hotsms.ps", None, OSError("dns"))))


def dropped():
    return requests.exceptions.ConnectionError(ProtocolError("Connection aborted.", OSError("reset")))


def make(key="k1", phone=PHONE, body="وَثْب: نص"):
    return outbox.queue(phone, SmsPurpose.TEST, body, key)


@override_settings(**ON)
class OutboxTests(TestCase):
    def run_with(self, answers):
        fake = FakeHotSMS(answers)
        with mock.patch("sms.hotsms.requests.request", side_effect=fake):
            outbox.run_due()
        return fake

    def test_queue_only_writes_and_is_idempotent(self):
        with mock.patch("sms.hotsms.requests.request") as call:
            a = make()
            b = make(body="نص آخر")
        call.assert_not_called()
        self.assertEqual((a.pk, a.state, b.body), (b.pk, SmsState.QUEUED, "وَثْب: نص"))
        self.assertEqual(SmsMessage.objects.count(), 1)

    def test_sent_one_request_per_recipient_without_the_plus_token_in_header(self):
        first, second = make("a"), make("b", phone="+970569000111")
        fake = self.run_with({"POST /messages/send": [sent("aaaaaaaaaaaaaaa1"), sent("aaaaaaaaaaaaaaa2")]})
        self.assertEqual([c["json"]["mobile"] for c in fake.calls], ["970599123456", "970569000111"])
        self.assertEqual(fake.calls[0]["json"]["sender"], "Wathb")
        self.assertEqual(fake.calls[0]["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(fake.calls[0]["timeout"], (5, 15))
        self.assertIsNone(fake.calls[0]["params"])  # never the token in a query string
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual((first.state, first.request_id, first.sms_refs, first.total_cost, first.attempts),
                         (SmsState.SENT, "aaaaaaaaaaaaaaa1", ["r1"], "1", 1))
        self.assertEqual(second.request_id, "aaaaaaaaaaaaaaa2")
        self.assertIsNotNone(first.sent_at)
        self.assertEqual(self.run_with({}).calls, [])  # sent once

    def test_filtered(self):
        for key, extra in (("f1", {"filter_flag": True}), ("f2", {"filtered": 1}), ("f3", {"filter_flag": "1"})):
            m = make(key)
            self.run_with({"POST /messages/send": sent(**extra)})
            m.refresh_from_db()
            self.assertEqual(m.state, SmsState.FILTERED, key)
        self.assertEqual(m.filter_flag, "1")

    def test_retried_only_when_certainly_not_reached(self):
        m = make()
        for exc in (refused(), no_dns(), requests.exceptions.ConnectTimeout()):
            self.assertTrue(hotsms._not_reached(exc))
        self.run_with({"POST /messages/send": refused()})
        m.refresh_from_db()
        self.assertEqual((m.state, m.attempts), (SmsState.QUEUED, 1))
        self.assertGreater(m.next_attempt_at, timezone.now() + datetime.timedelta(minutes=4))
        self.assertEqual(self.run_with({}).calls, [])  # not before its time
        for n in range(2, 6):
            later = timezone.now() + datetime.timedelta(days=n)
            fake = FakeHotSMS({"POST /messages/send": no_dns()})
            # Retries come minutes or days apart: the breaker's 3 minutes are over each time (one test request).
            with mock.patch("sms.hotsms.requests.request", side_effect=fake), \
                    mock.patch("django.utils.timezone.now", return_value=later):
                outbox.run_due(now=later)
        m.refresh_from_db()
        self.assertEqual((m.state, m.attempts), (SmsState.FAILED, 5))

    def test_unsure_is_unknown_and_never_resent(self):
        cases = {
            "read-timeout": requests.exceptions.ReadTimeout(),
            "dropped": dropped(),
            "5xx": FakeResponse(502, None, text="bad gateway"),
            "5xx-json": FakeResponse(500, {"status": False, "code": 0, "message": "x", "data": {}}),
            "no-request-id": sent(request_id=""),
        }
        for key, answer in cases.items():
            breaker.reset()  # each answer on its own; three in a row would open the breaker (test_breaker)
            m = make(key)
            self.run_with({"POST /messages/send": answer})
            m.refresh_from_db()
            self.assertEqual(m.state, SmsState.UNKNOWN, key)
            self.assertTrue(m.last_error, key)
        self.assertEqual(self.run_with({}).calls, [])

    def test_refused_by_hotsms_is_failed(self):
        for key, response in (
                ("bad-token", FakeResponse(401, {"status": False, "code": 1004, "message": "invalid", "data": {}})),
                ("no-api", FakeResponse(403, {"status": False, "code": 1401, "message": "off", "data": {}})),
                ("422", FakeResponse(422, {"message": "The mobile field is invalid.", "errors": {"mobile": ["x"]}}))):
            m = make(key)
            self.run_with({"POST /messages/send": response})
            m.refresh_from_db()
            self.assertEqual(m.state, SmsState.FAILED, key)
        m = SmsMessage.objects.get(dedupe_key="bad-token")
        self.assertIn("HOTSMS_API_TOKEN", m.last_error)
        self.assertEqual(m.provider_code, 1004)

    def test_a_run_that_stopped_mid_request_is_unknown_not_resent(self):
        m = make()
        SmsMessage.objects.filter(pk=m.pk).update(claimed_at=timezone.now() - datetime.timedelta(minutes=10),
                                                  attempts=1)
        self.assertEqual(self.run_with({}).calls, [])
        m.refresh_from_db()
        self.assertEqual((m.state, m.last_error), (SmsState.UNKNOWN, outbox.INTERRUPTED))

    def test_a_message_in_flight_elsewhere_is_not_taken(self):
        m = make()
        SmsMessage.objects.filter(pk=m.pk).update(claimed_at=timezone.now(), attempts=1)
        self.assertEqual(self.run_with({}).calls, [])
        m.refresh_from_db()
        self.assertEqual(m.state, SmsState.QUEUED)

    def test_each_run_is_capped(self):
        for i in range(outbox.RUN_LIMIT + 3):
            make(f"cap{i}")
        fake = self.run_with({"POST /messages/send": [sent(f"{i:016x}") for i in range(outbox.RUN_LIMIT)]})
        self.assertEqual(len(fake.calls), outbox.RUN_LIMIT)
        self.assertEqual(SmsMessage.objects.filter(state=SmsState.QUEUED).count(), 3)

    def test_send_due_hands_the_work_to_a_background_thread(self):
        make()
        with mock.patch("sms.hotsms.requests.request") as call, mock.patch.object(outbox._executor, "submit") as go:
            self.assertTrue(outbox.send_due())
            self.assertFalse(outbox.send_due())  # one run at a time
        call.assert_not_called()  # nothing in the request itself
        go.assert_called_once_with(outbox._thread_main)
        outbox._running.release()

    def test_the_lazy_run_starts_it_after_the_emails(self):
        from fund import weekly
        with mock.patch("fund.mailer.send_due") as mail, mock.patch("sms.outbox.send_due") as texts:
            weekly.lazy()
        mail.assert_called_once()
        texts.assert_called_once()

    def test_logs_carry_no_phone_text_or_token(self):
        m = make(body="وَثْب: سرّ")
        with self.assertLogs("sms", level="INFO") as logs:
            self.run_with({"POST /messages/send": sent()})
        joined = "\n".join(logs.output)
        for secret in (PHONE, "970599123456", "سرّ", TOKEN):
            self.assertNotIn(secret, joined)
        self.assertIn(f"SMS {m.pk}: SENT", joined)

    def test_the_cron_sends_in_its_own_process(self):
        from io import StringIO
        from django.core.management import call_command
        m = make()
        out = StringIO()
        fake = FakeHotSMS({"POST /messages/send": sent(), "GET /credits": FakeResponse(200, {
            "status": True, "code": 1001, "message": "", "data": {"credits": 900}}), "GET /webhooks/dlr": FakeResponse(
            200, {"status": True, "code": 1001, "message": "", "data": {"state": "active"}})})
        with mock.patch("sms.hotsms.requests.request", side_effect=fake), \
                mock.patch.object(outbox._executor, "submit") as thread:
            call_command("run_fund_check", stdout=out)
        thread.assert_not_called()
        self.assertIn("SMS sent: 1.", out.getvalue())
        m.refresh_from_db()
        self.assertEqual(m.state, SmsState.SENT)

    @override_settings(SMS_SENDING_ENABLED=False)
    def test_nothing_leaves_when_off(self):
        make()
        with mock.patch("sms.hotsms.requests.request") as call:
            self.assertEqual(outbox.run_due(), 0)
            self.assertFalse(outbox.send_due())
        call.assert_not_called()
        self.assertIn("SMS_SENDING_ENABLED", outbox.problem())

    def test_phones_back_from_hotsms(self):
        self.assertEqual(outbox.wathb_phone("970599123456"), PHONE)
        self.assertEqual(outbox.wathb_phone("972599123456"), PHONE)
        self.assertEqual(outbox.wathb_phone("+970599123456"), PHONE)
        self.assertEqual(outbox.wathb_phone("0599123456"), PHONE)
        self.assertEqual(outbox.wathb_phone("441234567890"), "")
        self.assertEqual(outbox.wathb_phone(""), "")


@override_settings(**ON)
class TestAccountTests(TestCase):
    """Test accounts never get an SMS, nor does a number that belongs to one."""

    def setUp(self):
        from accounts.models import Role, WorkerProfile
        self.user = User.objects.create_user("0599000555", "x-pass-123", role=Role.WORKER)
        WorkerProfile.objects.create(user=self.user, full_name="اختبار", is_test=True)

    def test_skipped_by_user_or_by_number(self):
        with mock.patch("sms.hotsms.requests.request") as call:
            by_user = outbox.queue("+970599999000", SmsPurpose.TEST, "x", "a", user=self.user)
            by_number = outbox.queue(self.user.phone, SmsPurpose.TEST, "x", "b")
            outbox.run_due()
        call.assert_not_called()
        self.assertEqual((by_user.state, by_number.state), (SmsState.SKIPPED_TEST, SmsState.SKIPPED_TEST))

    def test_a_number_that_became_a_test_account_after_queueing(self):
        m = outbox.queue("+970599000777", SmsPurpose.TEST, "x", "late")
        from accounts.models import Role, WorkerProfile
        late = User.objects.create_user("+970599000777", "x-pass-123", role=Role.WORKER)
        WorkerProfile.objects.create(user=late, full_name="اختبار", is_test=True)
        with mock.patch("sms.hotsms.requests.request") as call:
            outbox.run_due()
        call.assert_not_called()
        m.refresh_from_db()
        self.assertEqual(m.state, SmsState.SKIPPED_TEST)


class UserLinkTests(TestCase):
    def test_the_user_is_kept(self):
        user = User.objects.create_user("0599000222", "x-pass-123")
        m = outbox.queue(user.phone, SmsPurpose.TEST, "x", "u1", user=user)
        self.assertEqual(m.user, user)
