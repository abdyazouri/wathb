"""The fund's emails leave the server (fund.mailer): sent on commit, the code masked once sent, retried spaced out
and failed after five attempts, nothing when switched off, nothing private in the logs, both languages, and the
admin's «إرسال مرة أخرى» and «رسالة تجريبية»."""
import datetime
import re
import smtplib
from unittest import mock

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from fund import mailer, services
from fund.models import OutboxEmail, OutboxStatus
from fund.tests.test_fund import KEYS, FundTestBase

ON = dict(KEYS, EMAIL_SENDING_ENABLED=True, EMAIL_HOST="smtp.example.org", EMAIL_USE_TLS=True, EMAIL_USE_SSL=False,
          DEFAULT_FROM_EMAIL="Wathb Fund <fund@example.org>", FUND_REPLY_TO="team@example.org",
          PUBLIC_BASE_URL="https://wathb.example.org", DONOR_PORTAL_URL="https://wathb.example.org/donor/")
CODE = re.compile(r"WTHB-[0-9A-Z]{4}-[0-9A-Z]{4}")
SEND = "django.core.mail.EmailMultiAlternatives.send"


@override_settings(**ON)
class SendingTests(FundTestBase):
    def donate(self, email="ada@example.com", n=1):
        """A donation and its thank-you email, sent on commit. Returns (donation, outbox row, code)."""
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            donation = self.donation(email=email, n=n)
        row = OutboxEmail.objects.get(donation=donation, kind="donation_thanks")
        code = CODE.search(row.body).group(0)
        for callback in callbacks:
            callback()
        row.refresh_from_db()
        return donation, row, code

    def test_sent_on_commit_with_the_code_masked_after(self):
        _, row, code = self.donate()
        self.assertEqual((row.status, row.attempts, row.last_error), (OutboxStatus.SENT, 1, ""))
        self.assertIsNotNone(row.sent_at)
        self.assertNotIn(code, row.body)
        self.assertIn(f"WTHB-••••-{code[-4:]}", row.body)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["ada@example.com"])
        self.assertEqual(message.from_email, "Wathb Fund <fund@example.org>")
        self.assertEqual(message.reply_to, ["team@example.org"])
        self.assertIn(code, message.body)  # the donor gets the full code
        html = message.alternatives[0][0]
        self.assertIn(code, html)
        self.assertIn('href="https://wathb.example.org/donor/"', html)
        self.assertIn('dir="rtl"', html)
        self.assertNotIn(code, str(list(OutboxEmail.objects.values())))  # nowhere stored in plain text

    def test_both_languages_english_first_with_the_link_and_how_to(self):
        _, _, code = self.donate()
        text = mail.outbox[0].body
        english, arabic = text.index("Thank you"), text.index("شكرًا")
        self.assertLess(english, arabic)
        self.assertEqual(text.count(code), 2)
        self.assertEqual(text.count("https://wathb.example.org/donor/"), 2)
        self.assertIn("To sign in, open the link and enter this email and your reference code.", text)
        self.assertIn("للدخول افتح الرابط واكتب عنوان بريدك هذا ورقمك المرجعي.", text)

    def test_failure_retried_spaced_out_then_failed_after_five(self):
        refused = smtplib.SMTPAuthenticationError(535, b"Invalid username or password")
        with mock.patch(SEND, side_effect=refused) as send:
            _, row, code = self.donate()
            self.assertEqual((row.status, row.attempts), (OutboxStatus.PENDING, 1))
            self.assertIn("EMAIL_HOST_PASSWORD", row.last_error)
            self.assertEqual(mailer.send_due(), 0)  # not yet: spaced out
            self.assertEqual(send.call_count, 1)
            moment = timezone.now()
            for attempt in range(2, 6):
                moment += datetime.timedelta(hours=7)
                with mock.patch("django.utils.timezone.now", return_value=moment):
                    mailer.send_due(moment)
                row.refresh_from_db()
                self.assertEqual(row.attempts, attempt)
            self.assertEqual(row.status, OutboxStatus.FAILED)
            self.assertEqual(send.call_count, 5)
            mailer.send_due(moment + datetime.timedelta(days=2))
            self.assertEqual(send.call_count, 5)  # no sixth attempt
        self.assertIn(code, row.body)  # never sent: the admin can still read it

    def test_resend_a_failed_email(self):
        with mock.patch(SEND, side_effect=smtplib.SMTPServerDisconnected("gone")):
            _, row, code = self.donate()
        row.status, row.attempts = OutboxStatus.FAILED, 5
        row.save()
        r = self.client.post(f"/api/v1/admin/fund/outbox/{row.pk}/resend/", **self.auth())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["attempts"]), ("SENT", 1))
        self.assertNotIn(code, r.data["body"])
        again = self.client.post(f"/api/v1/admin/fund/outbox/{row.pk}/resend/", **self.auth())
        self.assertEqual(again.status_code, 400)  # only failed ones

    def test_a_newer_code_supersedes_a_pending_email(self):
        with mock.patch(SEND, side_effect=smtplib.SMTPServerDisconnected("gone")):
            donation, old, old_code = self.donate()
            with self.captureOnCommitCallbacks(execute=False):
                services.issue_reference(donation, kind="reference_renewed")
        mailer.send_due(timezone.now() + datetime.timedelta(hours=1))
        old.refresh_from_db()
        self.assertEqual((old.status, old.last_error), (OutboxStatus.FAILED, mailer.SUPERSEDED))
        self.assertNotIn(old_code, old.body)
        new = OutboxEmail.objects.get(donation=donation, kind="reference_renewed")
        self.assertEqual(new.status, OutboxStatus.SENT)
        self.assertEqual(len(mail.outbox), 1)
        rows = self.client.get("/api/v1/admin/fund/outbox/", **self.auth()).data
        self.assertFalse(next(r for r in rows if r["id"] == old.pk)["can_resend"])

    def test_nothing_private_in_the_logs(self):
        address = "private.donor@example.com"
        with self.assertLogs(level="DEBUG") as logs:
            refused = smtplib.SMTPRecipientsRefused({address: (550, f"No such user {address}".encode())})
            with mock.patch(SEND, side_effect=refused):
                _, row, code = self.donate(email=address)
            mailer.send_due(timezone.now() + datetime.timedelta(hours=1))
            _, sent, sent_code = self.donate(email="second.donor@example.com", n=2)
            mailer.logger.info("end")
        text = "\n".join(logs.output)
        for secret in (address, "second.donor@example.com", code, sent_code, code[-9:], "Thank you", "شكرًا"):
            self.assertNotIn(secret, text)
        self.assertIn(f"Fund email {row.pk}: PENDING", text)
        self.assertIn(f"Fund email {sent.pk}: SENT", text)
        self.assertNotIn(address, row.last_error)


@override_settings(**dict(ON, EMAIL_SENDING_ENABLED=False))
class SwitchedOffTests(FundTestBase):
    def test_nothing_leaves(self):
        with self.captureOnCommitCallbacks(execute=True):
            donation = self.donation()
        self.assertEqual(mailer.send_due(timezone.now() + datetime.timedelta(days=1)), 0)
        row = OutboxEmail.objects.get(donation=donation)
        self.assertEqual((row.status, row.attempts), (OutboxStatus.PENDING, 0))
        self.assertRegex(row.body, CODE)  # waits, readable by the admin
        self.assertEqual(mail.outbox, [])
        r = self.client.get("/api/v1/admin/fund/outbox/sending/", **self.auth())
        self.assertEqual(r.data, {"sending": False, "problem": "الإرسال متوقف: EMAIL_SENDING_ENABLED ليس true."})
        test = self.client.post("/api/v1/admin/fund/outbox/test/", {"to": "me@example.org"}, format="json",
                                **self.auth())
        self.assertFalse(test.data["ok"])
        self.assertEqual(mail.outbox, [])
        failed = OutboxEmail.objects.filter(pk=row.pk).update(status=OutboxStatus.FAILED)
        self.assertEqual(failed, 1)
        resend = self.client.post(f"/api/v1/admin/fund/outbox/{row.pk}/resend/", **self.auth())
        self.assertEqual(resend.status_code, 400)
        self.assertEqual(mail.outbox, [])


@override_settings(**ON)
class TestEmailTests(FundTestBase):
    def post(self, to):
        return self.client.post("/api/v1/admin/fund/outbox/test/", {"to": to}, format="json", **self.auth())

    def test_sent(self):
        r = self.post("me@example.org")
        self.assertTrue(r.data["ok"])
        self.assertIn("قبِل مزوّد البريد", r.data["message"])
        self.assertEqual(mail.outbox[0].to, ["me@example.org"])
        self.assertIn("This is a test email", mail.outbox[0].body)
        self.assertIn("رسالة تجريبية", mail.outbox[0].body)
        self.assertEqual(OutboxEmail.objects.count(), 0)  # not stored

    def test_the_providers_answer_in_plain_arabic(self):
        cases = [
            (smtplib.SMTPAuthenticationError(535, b"API key is invalid"), "EMAIL_HOST_PASSWORD", "535 API key"),
            (smtplib.SMTPSenderRefused(550, b"The example.org domain is not verified", "fund@example.org"),
             "موثّق", "550 The example.org domain"),
            (ConnectionRefusedError(61, "Connection refused"), "EMAIL_PORT", ""),
        ]
        for exc, sentence, answer in cases:
            with mock.patch(SEND, side_effect=exc):
                r = self.post("me@example.org")
            self.assertFalse(r.data["ok"])
            self.assertIn(sentence, r.data["message"])
            self.assertTrue(r.data["provider_answer"].startswith(answer))

    def test_bad_address_and_config_problems(self):
        self.assertEqual(self.post("not-an-address").status_code, 400)
        with override_settings(EMAIL_USE_SSL=True, EMAIL_USE_TLS=True):
            self.assertIn("EMAIL_USE_SSL", self.post("me@example.org").data["message"])
        with override_settings(DEFAULT_FROM_EMAIL=""):
            self.assertIn("DEFAULT_FROM_EMAIL", self.post("me@example.org").data["message"])
        self.assertEqual(mail.outbox, [])
        self.assertEqual(self.client.get("/api/v1/admin/fund/outbox/sending/", **self.auth()).data,
                         {"sending": True, "problem": ""})


@override_settings(**ON)
class CronTests(FundTestBase):
    def test_the_scheduled_command_retries_the_outbox(self):
        from io import StringIO

        from django.core.management import call_command
        with mock.patch(SEND, side_effect=smtplib.SMTPServerDisconnected("gone")):
            _, row, _ = self.donate_pending()
        out = StringIO()
        later = timezone.now() + datetime.timedelta(hours=1)
        with mock.patch("django.utils.timezone.now", return_value=later):
            call_command("run_fund_check", stdout=out)
        row.refresh_from_db()
        self.assertEqual(row.status, OutboxStatus.SENT)
        self.assertIn("Fund emails sent: 1.", out.getvalue())

    def donate_pending(self):
        with self.captureOnCommitCallbacks(execute=True):
            donation = self.donation()
        row = OutboxEmail.objects.get(donation=donation)
        return donation, row, None
