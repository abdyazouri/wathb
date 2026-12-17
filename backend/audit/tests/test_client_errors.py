"""An answer an app cannot read is reported by the app (POST app/errors/): the code the user sees, the path, the
endpoint, the platform and the version; no personal data; rate-limited; the same code within an hour counts on one
row; deleted after 30 days; the admin searches it by code."""
import datetime

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from audit import client_errors
from audit.models import ClientError

URL = "/api/v1/app/errors/"
BODY = {"code": "I-3F9A2C", "path": "wages/: حقل ناقص: $.results[0].amount",
        "endpoint": "wages/3fa85f64-5717-4562-b3fc-2c963f66afa6/payment/?x=1", "platform": "ios",
        "app_version": "1.2.0 (11)"}


class ClientErrorTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_stored_without_personal_data_and_merged(self):
        r = self.client.post(URL, BODY, content_type="application/json")
        self.assertEqual(r.status_code, 204)
        e = ClientError.objects.get()
        self.assertEqual((e.code, e.platform, e.endpoint), ("I-3F9A2C", "ios", "wages/:id/payment/"))
        self.client.post(URL, BODY, content_type="application/json")
        self.assertEqual((ClientError.objects.count(), ClientError.objects.get().count), (1, 2))
        self.client.post(URL, {**BODY, "path": "x +970599123456 y", "code": "A-00000F", "platform": "android",
                               "endpoint": "jobs/42/"}, content_type="application/json")
        other = ClientError.objects.get(code="A-00000F")
        self.assertNotIn("599123456", other.path)
        self.assertEqual(other.endpoint, "jobs/:id/")

    def test_invalid_reports_are_refused(self):
        for bad in ({**BODY, "code": "hello"}, {**BODY, "platform": "web"}, {}):
            self.assertEqual(self.client.post(URL, bad, content_type="application/json").status_code, 400)
        self.assertFalse(ClientError.objects.exists())

    def test_rate_limited(self):
        codes = [self.client.post(URL, BODY, content_type="application/json").status_code for _ in range(31)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(codes.count(204), 30)

    def test_deleted_after_30_days(self):
        self.client.post(URL, BODY, content_type="application/json")
        self.assertEqual(client_errors.purge(timezone.now() + datetime.timedelta(days=29)), 0)
        self.assertEqual(client_errors.purge(timezone.now() + datetime.timedelta(days=31)), 1)

    def test_the_admin_searches_by_code(self):
        self.client.post(URL, BODY, content_type="application/json")
        self.client.post(URL, {**BODY, "code": "A-ABCDEF", "platform": "android"}, content_type="application/json")
        admin = User.objects.create_user("+970599770001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        api = APIClient()
        api.force_authenticate(admin)
        rows = api.get("/api/v1/admin/app-errors/", {"code": "3f9a"}).data
        self.assertEqual([r["code"] for r in rows], ["I-3F9A2C"])
        self.assertEqual(rows[0]["path"], BODY["path"])
        worker = User.objects.create_user("+970599770002", "Worker-Pass-123", role=Role.WORKER, is_verified=True)
        api.force_authenticate(worker)
        self.assertEqual(api.get("/api/v1/admin/app-errors/").status_code, 403)
