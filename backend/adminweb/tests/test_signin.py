"""Signing in to the admin web panel: admin role only, phone and password, no SMS; the limits and the lock, counting
password and TOTP failures together; the session (the server's, apart from the API and the other portals, rotating
after each step, ending on time, on a password change or a role change); an audit event for every page; and nothing
under adminweb/ sends an SMS."""
import datetime
import time
from pathlib import Path
from unittest import mock

from accounts.models import Role
from adminweb import auth
from adminweb.tests.helpers import PASSWORD, PHONE, PanelBase, code_at, make_admin, turn_on_totp
from audit.models import AuditEvent

PAGES = ["/ops/", "/ops/fund/donations/import/", "/ops/reports/pilot-summary/",
         "/ops/reports/pilot-summary/export/", "/ops/audit-log/"]
ADMINWEB = Path(__file__).resolve().parent.parent


class PasswordTests(PanelBase):

    def test_the_sign_in_page_is_never_indexed_or_cached(self):
        r = self.client.get("/ops/login/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '<meta name="robots" content="noindex, nofollow">')
        self.assertContains(r, 'dir="rtl"')
        self.assertEqual((r["X-Robots-Tag"], r["Cache-Control"]), ("noindex, nofollow", "no-store"))
        self.assertContains(self.client.get("/ops/login/?lang=en"), 'dir="ltr"')

    def test_the_panel_is_at_ops_and_admin_is_nothing(self):
        for path in ("/admin/", "/admin/login/", "/admin/audit-log/"):
            self.assertEqual(self.client.get(path).status_code, 404, path)
        self.assertEqual(AuditEvent.objects.count(), 0)
        self.assertEqual(self.client.get("/ops/login/").status_code, 200)

    def test_every_page_needs_the_sign_in(self):
        for path in PAGES:
            r = self.client.get(path)
            self.assertEqual((r.status_code, r["Location"]), (302, "/ops/login/"), path)
        self.assertEqual(self.client.get("/ops/login/code/").status_code, 404)  # the SMS step is gone

    def test_password_only_signs_in_without_an_authenticator(self):
        with mock.patch("sms.outbox.send_immediately") as send:
            r = self.login()
        self.assertEqual(r["Location"], "/ops/")
        self.assertEqual(self.client.get("/ops/").status_code, 200)
        send.assert_not_called()
        login = AuditEvent.objects.get(action="admin_web_login")
        self.assertEqual((login.actor, login.details), (self.admin, {"second_step": "none"}))
        self.assertEqual(self.client.get("/ops/login/totp/")["Location"], "/ops/login/")  # no pending step

    def test_the_session_key_changes_at_the_password(self):
        self.client.get("/ops/login/")
        self.client.session.save()
        first = self.client.session.session_key
        self.login()
        self.assertNotEqual(first, self.client.session.session_key)

    def test_the_session_key_changes_after_the_password_and_after_the_totp_step(self):
        secret = turn_on_totp(self.admin, self.now - datetime.timedelta(minutes=2))
        self.client.get("/ops/login/")
        self.client.session.save()
        first = self.client.session.session_key
        self.login()
        second = self.client.session.session_key
        self.assertEqual(self.enter(code_at(secret, self.now))["Location"], "/ops/")
        self.assertEqual(len({first, second, self.client.session.session_key}), 3)

    def test_a_wrong_password_or_another_role_signs_in_nobody(self):
        make_admin("+970599900002", role=Role.WORKER)
        make_admin("+970599900003", is_active=False)
        for phone, password in ((PHONE, "wrong"), ("0599900002", PASSWORD), ("0599900003", PASSWORD),
                                ("0599999999", PASSWORD), ("not a number", PASSWORD)):
            r = self.login(phone, password, ip=f"10.0.1.{len(phone)}")
            self.assertEqual(r.status_code, 401, phone)
            self.assertContains(r, "الرقم أو كلمة المرور غير صحيحة", status_code=401)
        self.assertEqual(AuditEvent.objects.filter(action=auth.FAILED).count(), 5)
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")


class LimitTests(PanelBase):

    def test_five_failures_for_a_number_refuse_it_for_fifteen_minutes(self):
        for n in range(5):
            self.login(password="wrong", ip=f"10.0.2.{n}")
        r = self.login(ip="10.0.2.99")
        self.assertContains(r, "محاولات كثيرة", status_code=429)
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_login_blocked").exists())
        with self.at(minutes=16):
            self.assertEqual(self.login(ip="10.0.2.99")["Location"], "/ops/")

    def test_five_failures_from_one_address_refuse_it(self):
        for n in range(5):
            self.login(phone=f"05999000{10 + n}", ip="10.0.3.1")
        self.assertEqual(self.login(ip="10.0.3.1").status_code, 429)
        self.assertEqual(self.login(ip="10.0.3.2")["Location"], "/ops/")

    def test_ten_failures_in_a_day_lock_the_number_for_a_day(self):
        for minutes in (0, 20):
            with self.at(minutes=minutes):
                for n in range(5):
                    self.login(password="wrong", ip=f"10.0.4.{minutes + n}")
        with self.at(minutes=60):
            r = self.login(ip="10.0.4.99")
        self.assertContains(r, "أُقفل الدخول إلى لوحة الويب لهذا الرقم ٢٤ ساعة", status_code=429)
        with self.at(hours=25):
            self.assertEqual(self.login(ip="10.0.4.99")["Location"], "/ops/")

    def test_password_and_totp_failures_count_together(self):
        secret = turn_on_totp(self.admin, self.now - datetime.timedelta(minutes=5))
        for n in range(3):
            self.login(password="wrong", ip=f"10.0.5.{n}")
        self.assertEqual(self.login(ip="10.0.5.9")["Location"], "/ops/login/totp/")
        self.assertEqual(self.enter("000000", ip="10.0.5.9").status_code, 400)
        self.assertEqual(self.enter("111111", ip="10.0.5.9").status_code, 400)  # five failures now
        r = self.enter(code_at(secret, self.now), ip="10.0.5.9")  # the right code no longer helps
        self.assertEqual(r.status_code, 429)
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")
        self.assertEqual(AuditEvent.objects.filter(action=auth.TOTP_FAILED).count(), 2)


class SessionTests(PanelBase):

    def test_the_panels_session_is_not_a_sign_in_anywhere_else(self):
        self.sign_in()
        self.assertEqual(self.client.get("/api/v1/admin/audit-log/").status_code, 401)
        self.assertEqual(self.client.get("/org/")["Location"], "/org/login/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_it_ends_after_four_hours(self):
        self.sign_in()
        self.assertEqual(self.client.get("/ops/").status_code, 200)
        with mock.patch("adminweb.auth.time.time", return_value=time.time() + auth.SESSION_SECONDS + 1):
            self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")

    def test_it_ends_when_the_password_changes_or_the_role_does(self):
        self.sign_in()
        self.admin.set_password("Another-Pass-2026")
        self.admin.save()
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")
        self.admin.set_password(PASSWORD)
        self.admin.save()
        self.client.post("/ops/logout/")
        self.sign_in()
        self.admin.role = Role.BUSINESS
        self.admin.save()
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")

    def test_sign_out(self):
        self.sign_in()
        self.assertEqual(self.client.post("/ops/logout/")["Location"], "/ops/login/")
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_logout", actor=self.admin).exists())
        self.assertEqual(self.client.get("/ops/logout/").status_code, 405)

    def test_every_page_view_is_audited_with_its_filters(self):
        self.sign_in()
        for path in PAGES:
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.client.get("/ops/audit-log/?action=fund_&page=1")
        views = AuditEvent.objects.filter(action="admin_web_view", actor=self.admin).order_by("timestamp")
        self.assertEqual([v.object_id for v in views], ["overview", "import", "pilot", "pilot_export", "audit", "audit"])
        self.assertEqual(views.last().details["filters"], {"action": "fund_", "page": "1"})


class NoSmsTests(PanelBase):

    def test_nothing_under_adminweb_calls_the_sms_sender(self):
        senders = ("sms.codes", "from sms import codes", "sms.outbox", "from sms import outbox", "sms.hotsms",
                   "send_immediately", "codes.issue", "codes.verify", "CodePurpose")
        for path in ADMINWEB.rglob("*.py"):
            if "tests" in path.parts or "migrations" in path.parts:
                continue
            source = path.read_text()
            for needle in senders:
                self.assertNotIn(needle, source, f"{path.name} uses {needle}")

    def test_signing_in_with_an_authenticator_sends_no_sms(self):
        secret = turn_on_totp(self.admin, self.now - datetime.timedelta(minutes=5))
        with mock.patch("sms.outbox.send_immediately") as send, mock.patch("sms.outbox.queue") as queue:
            self.login()
            self.enter(code_at(secret, self.now))
        send.assert_not_called()
        queue.assert_not_called()
