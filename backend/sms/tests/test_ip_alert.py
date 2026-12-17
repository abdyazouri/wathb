"""HotSMS «IP not allowed» (HTTP 403, code 1402): the admins are alerted at once with the server's outbound IP (HotSMS's
own if its message names one, otherwise the echo service's), once per IP and again at most every 6 hours; the send's
error names the cause; the alert never breaks the call."""
import datetime
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from accounts.models import Role, User
from notifications.models import Notification
from sms import hotsms, ip_alert


def response(status, payload):
    r = mock.Mock(status_code=status)
    r.json.return_value = payload
    return r


REFUSED = response(403, {"status": False, "code": 1402, "message": "IP not allowed", "data": {}})


@override_settings(HOTSMS_API_TOKEN="test-token")
class IpAlertTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599740001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)

    def alerts(self):
        return Notification.objects.filter(recipient=self.admin, notification_type="SMS_ALERT")

    def test_alerted_at_once_with_the_outbound_ip_and_only_once(self):
        with mock.patch("sms.hotsms.requests.request", return_value=REFUSED), \
                mock.patch("sms.ip_alert.requests.get", return_value=response(200, {"ip": "203.0.113.7"})) as echo:
            answer = hotsms.send("970599123456", "نص")
            hotsms.credits()
        self.assertFalse(answer.ok)
        self.assertIn("1402", hotsms.explain(answer))
        self.assertEqual(self.alerts().count(), 1)
        self.assertIn("203.0.113.7", self.alerts().get().body)
        self.assertEqual(echo.call_count, 2)

    def test_again_after_six_hours_or_for_a_new_ip(self):
        later = timezone.now() + datetime.timedelta(hours=7)
        with mock.patch("sms.ip_alert.requests.get", return_value=response(200, {"ip": "203.0.113.7"})):
            self.assertTrue(ip_alert.report(hotsms.Answer(403, REFUSED.json())))
            self.assertFalse(ip_alert.report(hotsms.Answer(403, REFUSED.json())))
            self.assertTrue(ip_alert.report(hotsms.Answer(403, REFUSED.json()), now=later))
        with mock.patch("sms.ip_alert.requests.get", return_value=response(200, {"ip": "198.51.100.9"})):
            self.assertTrue(ip_alert.report(hotsms.Answer(403, REFUSED.json()), now=later))
        self.assertEqual(self.alerts().count(), 3)

    def test_the_ip_in_hotsmss_message_wins_and_a_failed_lookup_still_alerts(self):
        named = hotsms.Answer(403, {"status": False, "code": 1402, "message": "IP 192.0.2.44 not allowed"})
        with mock.patch("sms.ip_alert.requests.get") as echo:
            ip_alert.report(named)
        echo.assert_not_called()
        self.assertIn("192.0.2.44", self.alerts().get().body)
        Notification.objects.all().delete()
        with mock.patch("sms.ip_alert.requests.get", side_effect=OSError("down")):
            self.assertTrue(ip_alert.report(hotsms.Answer(403, REFUSED.json())))
        self.assertIn("لم نعرف عنوان الخادم", self.alerts().get().body)

    def test_other_refusals_do_not_alert(self):
        with mock.patch("sms.hotsms.requests.request",
                        return_value=response(403, {"status": False, "code": 1004, "message": "bad token"})):
            hotsms.credits()
        self.assertFalse(self.alerts().exists())
