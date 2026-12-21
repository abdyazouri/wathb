"""Signing in to the admin web panel: admin role only, password then an SMS code (purpose ADMIN_WEB), no sign-in on
production without SMS, the limits and the lock, the session (the server's, apart from the API and the other portals,
ending on time, on a password change or a role change) and an audit event for every page."""
from django.test import override_settings

from accounts.models import Role
from adminweb import auth
from adminweb.tests.helpers import E164, NO_SMS, OTP, PASSWORD, PHONE, PanelBase, PhoneCode, make_admin
from audit.models import AuditEvent

PAGES = ["/ops/", "/ops/fund/donations/import/", "/ops/reports/pilot-summary/",
         "/ops/reports/pilot-summary/export/", "/ops/audit-log/"]


@override_settings(**OTP)
class PasswordThenCodeTests(PanelBase):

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
        self.assertEqual(AuditEvent.objects.count(), 0)  # the scanners' noise stays out of the audit log
        self.assertEqual(self.client.get("/ops/login/").status_code, 200)

    def test_every_page_needs_the_sign_in(self):
        for path in PAGES:
            r = self.client.get(path)
            self.assertEqual((r.status_code, r["Location"]), (302, "/ops/login/"), path)
            self.assertEqual(r["X-Robots-Tag"], "noindex, nofollow")

    def test_password_then_the_code_by_sms(self):
        r = self.login()
        self.assertEqual(r["Location"], "/ops/login/code/")
        [text] = self.sms_texts()
        self.assertTrue(text.startswith("رمز الدخول إلى لوحة إدارة وثب: "))
        code = PhoneCode.objects.get()
        self.assertEqual((code.purpose, code.phone, code.sms.phone, code.user), ("ADMIN_WEB", E164, E164, self.admin))
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")  # the password alone opens nothing
        page = self.client.get("/ops/login/code/")
        self.assertContains(page, "٠٠١")  # the number's end, never the whole number
        self.assertNotContains(page, "0599900001")
        r = self.enter(self.last_code())
        self.assertEqual(r["Location"], "/ops/")
        self.assertEqual(self.client.get("/ops/").status_code, 200)
        login = AuditEvent.objects.get(action="admin_web_login")
        self.assertEqual((login.actor, login.details["sms"]), (self.admin, True))
        self.assertNotIn(self.last_code(), str(list(AuditEvent.objects.values_list("details", flat=True))))

    def test_the_session_key_changes_after_the_password_and_after_the_code(self):
        self.client.get("/ops/login/")
        self.client.session.save()
        first = self.client.session.session_key
        self.login()
        second = self.client.session.session_key
        self.enter(self.last_code())
        self.assertEqual(len({first, second, self.client.session.session_key}), 3)

    def test_a_wrong_password_or_another_role_sends_nothing(self):
        make_admin("+970599900002", role=Role.WORKER)
        make_admin("+970599900003", is_active=False)
        for phone, password in ((PHONE, "wrong"), ("0599900002", PASSWORD), ("0599900003", PASSWORD),
                                ("0599999999", PASSWORD), ("not a number", PASSWORD)):
            r = self.login(phone, password, ip=f"10.0.1.{len(phone)}")
            self.assertEqual(r.status_code, 401, phone)
            self.assertContains(r, "الرقم أو كلمة المرور غير صحيحة", status_code=401)
        self.assertEqual(self.sms_texts(), [])
        self.assertEqual(AuditEvent.objects.filter(action=auth.FAILED).count(), 5)

    def test_a_wrong_code_counts_and_five_lock_the_code(self):
        self.login()
        for n in range(4):
            r = self.enter("000000" if self.last_code() != "000000" else "111111")
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")
        r = self.enter("000000" if self.last_code() != "000000" else "111111")
        self.assertContains(r, "أخطأت في الرمز خمس مرات", status_code=400)
        # Five failures in fifteen minutes: the right code no longer helps, and the half-open session is closed.
        r = self.enter(self.last_code())
        self.assertEqual(r.status_code, 429)
        self.assertEqual(self.client.get("/ops/login/code/")["Location"], "/ops/login/")

    def test_a_code_that_could_not_be_sent_opens_nothing(self):
        self.fake.answers["POST /messages/send"] = [ConnectionError("down")]
        r = self.login()
        self.assertContains(r, "تعذّر إرسال الرسالة", status_code=502)
        self.assertEqual(self.client.get("/ops/login/code/")["Location"], "/ops/login/")
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_code_not_sent").exists())

    def test_a_new_code_waits_a_minute(self):
        self.login()
        r = self.client.post("/ops/login/code/", {"resend": "1"})
        self.assertContains(r, "انتظر دقيقة")
        with self.at(seconds=61):
            r = self.client.post("/ops/login/code/", {"resend": "1"})
        self.assertContains(r, "أرسلنا رمزًا جديدًا")
        self.assertEqual(len(self.sms_texts()), 2)


@override_settings(**OTP)
class LimitTests(PanelBase):

    def test_five_failures_for_a_number_refuse_it_for_fifteen_minutes(self):
        for n in range(5):
            self.login(password="wrong", ip=f"10.0.2.{n}")
        r = self.login(ip="10.0.2.99")
        self.assertContains(r, "محاولات كثيرة", status_code=429)
        self.assertEqual(self.sms_texts(), [])
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_login_blocked").exists())
        with self.at(minutes=16):
            self.assertEqual(self.login(ip="10.0.2.99")["Location"], "/ops/login/code/")

    def test_five_failures_from_one_address_refuse_it(self):
        for n in range(5):
            self.login(phone=f"05999000{10 + n}", ip="10.0.3.1")
        self.assertEqual(self.login(ip="10.0.3.1").status_code, 429)
        self.assertEqual(self.login(ip="10.0.3.2")["Location"], "/ops/login/code/")

    def test_ten_failures_in_a_day_lock_the_number_for_a_day(self):
        for minutes in (0, 20):
            with self.at(minutes=minutes):
                for n in range(5):
                    self.login(password="wrong", ip=f"10.0.4.{minutes + n}")
        with self.at(minutes=60):
            r = self.login(ip="10.0.4.99")
        self.assertContains(r, "أُقفل الدخول إلى لوحة الويب لهذا الرقم ٢٤ ساعة", status_code=429)
        with self.at(hours=25):
            self.assertEqual(self.login(ip="10.0.4.99")["Location"], "/ops/login/code/")


class WithoutSmsTests(PanelBase):

    @override_settings(**NO_SMS, IS_PRODUCTION=True)
    def test_production_refuses_the_sign_in_without_sms(self):
        r = self.login()
        self.assertContains(r, "لا دخول إلى لوحة الويب بكلمة المرور وحدها", status_code=503)
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")
        self.assertEqual(self.client.get("/ops/login/code/")["Location"], "/ops/login/")
        event = AuditEvent.objects.get(action="admin_web_login_refused")
        self.assertEqual(event.details, {"reason": "sms_unavailable"})

    @override_settings(**{**OTP, "IS_PRODUCTION": True, "SMS_SENDING_ENABLED": False})
    def test_production_refuses_when_sending_is_not_configured(self):
        self.assertEqual(self.login().status_code, 503)

    @override_settings(**NO_SMS, IS_PRODUCTION=False)
    def test_off_production_the_password_alone_and_the_audit_says_so(self):
        self.assertEqual(self.login()["Location"], "/ops/")
        self.assertEqual(self.client.get("/ops/").status_code, 200)
        self.assertEqual(AuditEvent.objects.get(action="admin_web_login").details, {"sms": False})


class SessionTests(PanelBase):

    def test_the_panels_session_is_not_a_sign_in_anywhere_else(self):
        self.sign_in()
        self.assertEqual(self.client.get("/api/v1/admin/audit-log/").status_code, 401)
        self.assertEqual(self.client.get("/org/")["Location"], "/org/login/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_it_ends_after_four_hours(self):
        self.sign_in()
        with self.at(seconds=auth.SESSION_SECONDS - 60):
            self.assertEqual(self.client.get("/ops/").status_code, 200)
        import time
        from unittest import mock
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
        with self.at(minutes=2):  # a minute between two codes (sms.codes)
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
        self.assertTrue(all(v.ip_address for v in views))
