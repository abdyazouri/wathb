"""The optional authenticator (TOTP) of the admin web panel: enrolment refuses a wrong code and confirms only on a
right one; sign-in with TOTP; a replayed code is refused; the previous and the next step are accepted, two steps away
is not; recovery codes are shown once, stored hashed, work once; new recovery codes need the password; turning it off
needs the password and a code or a recovery code; and no secret, code or recovery code reaches the audit log."""
import datetime
import json
import re

import pyotp

from adminweb import totp
from adminweb.models import AdminRecoveryCode, AdminTotp
from adminweb.tests.helpers import PASSWORD, PanelBase, code_at, turn_on_totp
from audit.models import AuditEvent

STEP = datetime.timedelta(seconds=30)


def logged():
    return json.dumps(list(AuditEvent.objects.values_list("details", flat=True)), ensure_ascii=False)


class EnrolmentTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def secret(self):
        return AdminTotp.objects.get(user=self.admin).secret

    def test_the_page_shows_a_qr_code_and_the_secret_and_nothing_is_on_yet(self):
        r = self.client.get("/ops/security/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "data:image/svg+xml;base64,")
        self.assertEqual(r.context["enrolling"]["secret"].replace(" ", ""), self.secret())
        self.assertFalse(AdminTotp.objects.get(user=self.admin).confirmed)
        self.assertContains(self.client.get("/ops/security/?lang=en"), "Turn on an authenticator")

    def test_a_wrong_code_is_refused_and_nothing_is_confirmed(self):
        self.client.get("/ops/security/")
        right = code_at(self.secret(), self.now)
        wrong = "000000" if right != "000000" else "111111"
        r = self.client.post("/ops/security/", {"action": "confirm", "code": wrong})
        self.assertContains(r, "الرمز غير صحيح", status_code=400)
        self.assertFalse(AdminTotp.objects.get(user=self.admin).confirmed)
        self.assertFalse(AdminRecoveryCode.objects.exists())
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_totp_failed").exists())
        self.assertFalse(AuditEvent.objects.filter(action="admin_web_totp_enrolled").exists())

    def test_a_right_code_confirms_and_shows_eight_recovery_codes_once(self):
        self.client.get("/ops/security/")
        secret = self.secret()
        r = self.client.post("/ops/security/", {"action": "confirm", "code": code_at(secret, self.now)})
        self.assertEqual(r.status_code, 200)
        codes = r.context["recovery_codes"]
        self.assertEqual(len(codes), 8)
        self.assertTrue(all(re.fullmatch(r"[a-z2-9]{5}-[a-z2-9]{5}", c) for c in codes))
        row = AdminTotp.objects.get(user=self.admin)
        self.assertTrue(row.confirmed and row.confirmed_at)
        stored = list(AdminRecoveryCode.objects.values_list("code_hash", flat=True))
        self.assertEqual(len(stored), 8)
        for c in codes:
            self.assertNotIn(c.replace("-", ""), stored)
        again = self.client.get("/ops/security/")
        for c in codes:
            self.assertNotContains(again, c)  # never shown again
        self.assertNotContains(again, secret)
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_totp_enrolled", actor=self.admin).exists())
        for c in codes:
            self.assertNotIn(c, logged())
        self.assertNotIn(secret, logged())
        for c in codes:
            self.assertNotIn(c, str(dict(self.client.session)))

    def test_a_new_key_replaces_the_one_being_enrolled(self):
        self.client.get("/ops/security/")
        first = self.secret()
        self.client.post("/ops/security/", {"action": "restart"})
        self.assertNotEqual(self.secret(), first)


class SignInWithTotpTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.secret = turn_on_totp(self.admin, self.now - 4 * STEP)

    def test_the_password_then_the_code(self):
        r = self.login()
        self.assertEqual(r["Location"], "/ops/login/totp/")
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")  # the password alone opens nothing
        r = self.enter(code_at(self.secret, self.now))
        self.assertEqual(r["Location"], "/ops/")
        self.assertEqual(self.client.get("/ops/").status_code, 200)
        self.assertEqual(AuditEvent.objects.get(action="admin_web_login").details, {"second_step": "totp"})
        self.assertNotIn(code_at(self.secret, self.now), logged())

    def test_a_replayed_code_is_refused(self):
        code = code_at(self.secret, self.now)
        self.login()
        self.assertEqual(self.enter(code)["Location"], "/ops/")
        self.client.post("/ops/logout/")
        self.login()
        r = self.enter(code)  # the same code, still within its 30 seconds
        self.assertContains(r, "الرمز غير صحيح، أو استُعمل من قبل", status_code=400)
        self.assertEqual(self.client.get("/ops/")["Location"], "/ops/login/")

    def test_the_previous_and_the_next_step_are_accepted_and_two_away_is_not(self):
        row = AdminTotp.objects.get(user=self.admin)
        self.assertFalse(totp.verify(row, code_at(self.secret, self.now - 2 * STEP), now=self.now))
        self.assertFalse(totp.verify(row, code_at(self.secret, self.now + 2 * STEP), now=self.now))
        self.assertTrue(totp.verify(row, code_at(self.secret, self.now - STEP), now=self.now))
        self.assertTrue(totp.verify(row, code_at(self.secret, self.now + STEP), now=self.now))
        # Once the next step was used, nothing at or before it works again.
        self.assertFalse(totp.verify(row, code_at(self.secret, self.now), now=self.now))

    def test_the_previous_step_at_sign_in(self):
        self.login()
        self.assertEqual(self.enter(code_at(self.secret, self.now - STEP))["Location"], "/ops/")

    def test_a_code_typed_with_arabic_digits_and_spaces(self):
        code = code_at(self.secret, self.now).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
        self.login()
        self.assertEqual(self.enter(code[:3] + " " + code[3:])["Location"], "/ops/")


class RecoveryCodeTests(PanelBase):
    def setUp(self):
        super().setUp()
        turn_on_totp(self.admin, self.now - 4 * STEP)
        self.codes = totp.new_recovery_codes(self.admin)

    def test_a_recovery_code_signs_in_once_and_not_twice(self):
        code = self.codes[0]
        self.login()
        r = self.enter(code, field="recovery_code")
        self.assertEqual(r["Location"], "/ops/")
        used = AuditEvent.objects.get(action="admin_web_recovery_code_used")
        self.assertEqual(used.details, {"remaining": 7})
        self.assertEqual(AuditEvent.objects.get(action="admin_web_login").details, {"second_step": "recovery_code"})
        self.client.post("/ops/logout/")
        self.login()
        r = self.enter(code, field="recovery_code")
        self.assertContains(r, "رقم الاسترداد غير صحيح، أو استُعمل من قبل", status_code=400)
        self.assertEqual(self.enter(self.codes[1].upper().replace("-", " "), field="recovery_code")["Location"], "/ops/")
        for c in self.codes:
            self.assertNotIn(c, logged())

    def test_new_codes_need_the_password_and_replace_the_old(self):
        self.login()
        self.enter(self.codes[0], field="recovery_code")
        r = self.client.post("/ops/security/recovery-codes/", {"password": "wrong"})
        self.assertContains(r, "كلمة المرور غير صحيحة", status_code=400)
        self.assertIsNone(r.context["recovery_codes"])
        r = self.client.post("/ops/security/recovery-codes/", {"password": PASSWORD})
        fresh = r.context["recovery_codes"]
        self.assertEqual(len(fresh), 8)
        self.assertIsNone(totp.use_recovery_code(self.admin, self.codes[1]))  # the old ones stop working
        self.assertEqual(totp.use_recovery_code(self.admin, fresh[0]), 7)
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_recovery_codes_regenerated").exists())
        self.assertNotContains(self.client.get("/ops/security/recovery-codes/"), fresh[1])
        for c in fresh:
            self.assertNotIn(c, logged())


class DisableTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.secret = turn_on_totp(self.admin, self.now - 4 * STEP)
        self.codes = totp.new_recovery_codes(self.admin)
        self.login()
        self.enter(code_at(self.secret, self.now - STEP))

    def test_needs_the_password_and_a_code(self):
        url = "/ops/security/disable/"
        self.assertContains(self.client.post(url, {"password": PASSWORD}), "اكتب رمزًا صحيحًا", status_code=400)
        self.assertContains(self.client.post(url, {"password": "wrong", "code": code_at(self.secret, self.now)}),
                            "كلمة المرور غير صحيحة", status_code=400)
        self.assertTrue(AdminTotp.objects.filter(user=self.admin).exists())
        r = self.client.post(url, {"password": PASSWORD, "code": code_at(self.secret, self.now)})
        self.assertEqual(r["Location"], "/ops/security/")
        self.assertFalse(AdminTotp.objects.filter(user=self.admin).exists())
        self.assertFalse(AdminRecoveryCode.objects.filter(user=self.admin).exists())
        event = AuditEvent.objects.get(action="admin_web_totp_disabled")
        self.assertEqual(event.details, {"confirmed_with": "totp"})
        self.client.post("/ops/logout/")
        self.assertEqual(self.login()["Location"], "/ops/")  # the password alone again

    def test_or_with_a_recovery_code(self):
        r = self.client.post("/ops/security/disable/", {"password": PASSWORD, "recovery_code": self.codes[2]})
        self.assertEqual(r["Location"], "/ops/security/")
        self.assertFalse(AdminTotp.objects.filter(user=self.admin).exists())
        self.assertEqual(AuditEvent.objects.get(action="admin_web_totp_disabled").details,
                         {"confirmed_with": "recovery_code"})
        self.assertNotIn(self.codes[2], logged())
