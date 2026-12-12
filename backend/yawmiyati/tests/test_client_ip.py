"""The client's IP (yawmiyati.request_ip): the address our proxy appended to X-Forwarded-For, never one the client
wrote. A spoofed header cannot reset the donor login lockout, the SMS per-IP limit or the login throttle's key, and
audit rows record the right address, including the sites that used to log REMOTE_ADDR (the proxy on Render)."""
from django.test import RequestFactory, TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Role, User
from accounts.views import _LoginPerIPThrottle
from audit.models import AuditEvent
from sms.models import PhoneCode
from sms.tests.test_codes import CodeBase
from yawmiyati.request_ip import client_ip

REAL = "198.51.100.7"  # what Render's proxy appends
PROXY = "10.1.2.3"  # REMOTE_ADDR: the proxy itself


def request(xff=None, remote=PROXY):
    meta = {"REMOTE_ADDR": remote}
    if xff is not None:
        meta["HTTP_X_FORWARDED_FOR"] = xff
    return RequestFactory().get("/", **meta)


class ClientIpTests(TestCase):
    def test_the_entry_our_proxy_appended_not_the_first(self):
        self.assertEqual(client_ip(request(f"6.6.6.6, {REAL}")), REAL)
        self.assertEqual(client_ip(request(f"6.6.6.6,1.1.1.1 , {REAL}")), REAL)
        self.assertEqual(client_ip(request(REAL)), REAL)  # an honest client
        self.assertEqual(client_ip(request("2001:db8::1")), "2001:db8::1")

    @override_settings(TRUSTED_PROXY_HOPS=2)
    def test_two_hops(self):
        self.assertEqual(client_ip(request(f"6.6.6.6, {REAL}, 172.70.1.1")), REAL)
        self.assertEqual(client_ip(request(REAL)), PROXY)  # did not come through both proxies

    @override_settings(TRUSTED_PROXY_HOPS=0)
    def test_no_proxy_ignores_the_header(self):
        self.assertEqual(client_ip(request(f"6.6.6.6, {REAL}")), PROXY)

    def test_no_header_or_not_an_address(self):
        self.assertEqual(client_ip(request()), PROXY)
        self.assertEqual(client_ip(request("6.6.6.6, not-an-ip")), PROXY)
        self.assertEqual(client_ip(request("")), PROXY)
        self.assertIsNone(client_ip(request(remote="")))

    def test_the_login_throttle_keys_on_the_same_address(self):
        throttle = _LoginPerIPThrottle()
        self.assertEqual(throttle.get_ident(request(f"6.6.6.6, {REAL}")), REAL)
        self.assertEqual(throttle.get_ident(request(f"7.7.7.7, {REAL}")), REAL)


class DonorLockoutTests(TestCase):
    def login(self, n):
        return self.client.post("/donor/login/", {"email": f"guess{n}@example.com", "code": "WTHB-AAAA-AAAA"},
                                HTTP_X_FORWARDED_FOR=f"203.0.113.{n}, {REAL}")

    def test_a_spoofed_header_cannot_reset_the_lockout(self):
        for n in range(5):  # a new email and a new spoofed first entry every time
            self.assertEqual(self.login(n).status_code, 401)
        self.assertEqual(self.login(99).status_code, 429)
        rows = AuditEvent.objects.filter(action__in=("donor_login_failed", "donor_login_blocked"))
        self.assertEqual(set(rows.values_list("ip_address", flat=True)), {REAL})


class SmsPerIpTests(CodeBase):
    def test_a_spoofed_header_cannot_reset_the_per_ip_limit(self):
        for i in range(10):
            r = self.send(phone=f"05991000{i:02d}", ip=f"203.0.113.{i}, {REAL}")
            self.assertEqual(r.status_code, 200)
        r = self.send(phone="0599100099", ip=f"203.0.113.99, {REAL}")
        self.assertEqual((r.status_code, r.data["error"]), (429, "ip"))
        self.assertEqual(set(PhoneCode.objects.values_list("ip_address", flat=True)), {REAL})
        self.assertEqual(self.send(phone="0599100099", ip=f"203.0.113.99, 198.51.100.8").status_code, 200)


class AuditAddressTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599955501", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.api = APIClient()

    def test_a_former_remote_addr_site_records_the_client(self):
        user = User.objects.create_user("+970599955502", "Old-Pass-2026x", role=Role.WORKER, is_verified=True)
        self.api.force_authenticate(user)
        r = self.api.post("/api/v1/auth/change-password/",
                          {"current_password": "Old-Pass-2026x", "new_password": "New-Pass-2026-strong"},
                          format="json", HTTP_X_FORWARDED_FOR=f"6.6.6.6, {REAL}", REMOTE_ADDR=PROXY)
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(AuditEvent.objects.get(action="password_changed").ip_address, REAL)

    def test_the_admin_check_shows_how_the_server_sees_the_request(self):
        self.api.force_authenticate(self.admin)
        r = self.api.get("/api/v1/admin/request-ip/", HTTP_X_FORWARDED_FOR=f"6.6.6.6, {REAL}", REMOTE_ADDR=PROXY)
        self.assertEqual(r.json(), {"remote_addr": PROXY, "x_forwarded_for": ["6.6.6.6", REAL],
                                    "trusted_proxy_hops": 1, "client_ip": REAL})
        worker = User.objects.create_user("+970599955503", "Worker-Pass-2026", role=Role.WORKER)
        self.api.force_authenticate(worker)
        self.assertEqual(self.api.get("/api/v1/admin/request-ip/").status_code, 403)
