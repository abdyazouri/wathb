"""«الرسائل النصية» (GET admin/sms/summary/): the server's answer has exactly the shape of the fixture the iPhone
test decodes (ios/WathbTests/Fixtures/sms_summary.json): the same keys at every level, the same JSON types (null
allowed where the fixture has a value). A key renamed or added on either side fails here or in the iPhone test."""
import json
from pathlib import Path

from rest_framework.test import APITestCase

from accounts.models import Role, User

FIXTURE = Path(__file__).resolve().parents[3] / "ios" / "WathbTests" / "Fixtures" / "sms_summary.json"


def shape(value):
    if isinstance(value, dict):
        return {k: shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [shape(value[0])] if value else []
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return "null" if value is None else "string"


class SmsSummaryContractTests(APITestCase):
    def assert_same(self, server, fixture, where="$"):
        if isinstance(fixture, dict):
            self.assertIsInstance(server, dict, where)
            self.assertEqual(set(server), set(fixture), f"{where}: keys")
            for key in fixture:
                self.assert_same(server[key], fixture[key], f"{where}.{key}")
        elif isinstance(fixture, list):
            self.assertIsInstance(server, list, where)
            if server and fixture:
                self.assert_same(server[0], fixture[0], f"{where}[0]")
        elif server != "null":
            self.assertEqual(server, fixture, where)

    def test_the_answer_has_the_fixtures_shape(self):
        admin = User.objects.create_user("+970599730001", "Admin-Pass-123", role=Role.ADMIN, is_verified=True)
        self.client.force_authenticate(admin)
        with self.settings(HOTSMS_API_TOKEN=""):  # not configured: no call to HotSMS
            r = self.client.get("/api/v1/admin/sms/summary/")
        self.assertEqual(r.status_code, 200)
        self.assert_same(shape(r.json()), shape(json.loads(FIXTURE.read_text())))
        self.assertIn("last_24h", r.json()["phone_codes"])
