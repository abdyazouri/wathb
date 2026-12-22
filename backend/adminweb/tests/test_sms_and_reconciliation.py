"""The SMS page shows what the admin API shows for the same data, through the same functions, and never the webhook key,
the URL that carries it or the HotSMS token (on the page or in an audit event); its filters narrow as the API's do.
The weekly reconciliation names a mismatch row and shows it first; its CSV is the page's table row for row, in
shekels, with the programme and week in the file name. Both pages read in English."""
import csv
import io
import json
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework_simplejwt.tokens import RefreshToken

from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from programmes.payout import shekels
from reserve import sending
from reserve.models import EntryKind, ReserveEntry, WagePayout
from reserve.tests.helpers import PastWeekFixture
from reserve.tests.test_weeks import ON as RESERVE_ON
from sms.models import SmsMessage, SmsPurpose, SmsState
from sms.tests.helpers import DLR_KEY, ON, TOKEN, FakeHotSMS, ok
from sms.tests.test_admin import account


def make(n, purpose=SmsPurpose.TEST, state=SmsState.SENT, delivery="", **extra):
    return SmsMessage.objects.create(phone=f"+97059912{n:04d}", purpose=purpose, body="x", dedupe_key=f"k{n}",
                                     state=state, delivery_status=delivery, **extra)


@override_settings(**ON)
class SmsPageTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        make(1, state=SmsState.FAILED, attempts=5, last_error="رفضت HotSMS البيانات (422).", provider_http_status=422,
             provider_code=1500, total_cost="0")
        make(2, purpose=SmsPurpose.WAGE_REMINDER_WORKER, delivery="DELIVERED", total_cost="1", attempts=1,
             provider_http_status=200, provider_code=1001)
        make(3, purpose=SmsPurpose.PHONE_CODE, state=SmsState.UNKNOWN)
        make(4, purpose=SmsPurpose.WAGE_REMINDER_WORKER, delivery="UNDELIVERED")

    def page(self, query="", answers=None):
        with mock.patch("sms.hotsms.requests.request", side_effect=FakeHotSMS(answers or account())):
            return self.client.get(f"/ops/sms/{query}")

    def api(self, query=""):
        token = RefreshToken.for_user(self.admin).access_token
        with mock.patch("sms.hotsms.requests.request", side_effect=FakeHotSMS(account())):
            return self.client.get(f"/api/v1/admin/sms/messages/{query}", HTTP_AUTHORIZATION=f"Bearer {token}").json()

    def test_the_page_shows_what_the_api_shows(self):
        page_rows = self.page().context["rows"]
        api_rows = self.api()
        self.assertEqual([r["id"] for r in page_rows], [r["id"] for r in api_rows])
        for shown, given in zip(page_rows, api_rows):
            self.assertEqual((shown["phone"], shown["cost"], shown["can_resend"], shown["error"]),
                             (given["phone"], given["total_cost"], given["can_resend"], given["last_error"]))
            if given["provider_http_status"]:
                self.assertIn(f"HTTP {given['provider_http_status']}", shown["provider"])
                self.assertIn(str(given["provider_code"]), shown["provider"])
        failed = next(r for r in page_rows if r["state"] == "FAILED")
        self.assertEqual((failed["provider"], failed["attempts"]), ("HTTP 422 · رمز 1500", "٥"))
        content = self.page().content.decode()
        self.assertIn("+97059•••••01", content)
        self.assertNotIn("+970599120001", content)

    def test_never_the_key_or_token_on_the_page_or_in_the_audit(self):
        content = self.page().content.decode()
        answers = {"PUT /webhooks/dlr": ok({"url": "https://wathb.example.org/hooks/hotsms/dlr/?key=" + DLR_KEY,
                                            "state": "active"}),
                   "POST /webhooks/dlr/test": ok({}), **account()}
        fake = FakeHotSMS(answers)
        with mock.patch("sms.hotsms.requests.request", side_effect=fake):
            ask = self.client.post("/ops/sms/", {"action": "connect"}).context["ask"]
            r = self.client.post("/ops/sms/", {"action": "connect", "confirm": "1", "token": ask["token"]},
                                 follow=True)
        saved_url = next(c["json"]["url"] for c in fake.calls if c["method"] == "PUT")
        self.assertIn(DLR_KEY, saved_url)  # HotSMS got the key; nobody else did
        content += r.content.decode()
        details = json.dumps(list(AuditEvent.objects.values_list("details", flat=True)), ensure_ascii=False)
        for secret in (DLR_KEY, TOKEN, "hooks/hotsms"):
            self.assertNotIn(secret, content)
            self.assertNotIn(secret, details)
        self.assertTrue(AuditEvent.objects.filter(action="sms_webhook_connected").exists())

    def test_the_filters_narrow_as_the_apis_do(self):
        for query, expected in (("?purpose=WAGE_REMINDER_WORKER", {2, 4}), ("?state=FAILED", {1}),
                                ("?delivery=DELIVERED", {2}), ("?delivery=NONE", {1, 3}),
                                ("?purpose=WAGE_REMINDER_WORKER&delivery=UNDELIVERED", {4})):
            ids = {r["id"] for r in self.page(query).context["rows"]}
            numbers = {SmsMessage.objects.get(pk=i).dedupe_key for i in ids}
            self.assertEqual(numbers, {f"k{n}" for n in expected}, query)
            self.assertEqual(ids, {r["id"] for r in self.api(query)}, query)
        SmsMessage.objects.filter(dedupe_key="k1").update(created_at="2026-01-05T10:00:00+02:00")
        ids = {r["id"] for r in self.page("?from=2026-01-05&to=2026-01-05").context["rows"]}
        self.assertEqual(ids, {SmsMessage.objects.get(dedupe_key="k1").pk})

    def test_a_phone_code_is_never_resent_and_the_test_send_follows_the_api_rule(self):
        code = SmsMessage.objects.get(dedupe_key="k3")
        self.assertFalse(next(r for r in self.page().context["rows"] if r["id"] == code.pk)["can_resend"])
        with override_settings(SMS_SENDING_ENABLED=False), \
                mock.patch("sms.hotsms.requests.request", side_effect=FakeHotSMS(account())):
            r = self.client.post("/ops/sms/", {"action": "test"})
        self.assertContains(r, "SMS_SENDING_ENABLED", status_code=400)

    def test_the_page_reads_in_english(self):
        r = self.page("?lang=en")
        self.assertContains(r, "SMS delivery log")
        self.assertContains(r, "Last error and the provider")


@RESERVE_ON
class ReconciliationPageTests(PastWeekFixture, TestCase):
    def setUp(self):
        from adminweb.tests.helpers import password_sign_in, PASSWORD, make_admin
        from assignments.views import _create_wage_obligation
        self.past_setup(members=2)
        for business in (self.members[0], self.members[0], self.members[1]):
            _create_wage_obligation(self.assignment(business=business))
        self.paid = WagePayout.objects.filter(seat__business=self.members[0]).order_by("pk").first()
        sending.sent(self.paid, "JP-OUT-1", fee=0, actor=self.admin)
        panel_admin = make_admin()
        password_sign_in(self, panel_admin.phone, PASSWORD)
        self.url = f"/ops/programmes/reconciliation/?programme={self.p.pk}&week={self.week.week_start.isoformat()}"

    def test_a_healthy_week_says_so(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context["result"]["mismatches"], 0)
        self.assertContains(r, "كل الصفوف متطابقة")

    def test_a_mismatch_row_is_named_and_shown_first(self):
        ReserveEntry.objects.filter(kind=EntryKind.PAYOUT, payout=self.paid).delete()
        r = self.client.get(self.url)
        rows = r.context["result"]["rows"]
        self.assertTrue(rows[0]["mismatch"])
        self.assertEqual(rows[0]["name"], self.members[0].legal_name)
        self.assertFalse(rows[1]["mismatch"])
        self.assertContains(r, "صفوف لا تتطابق أرقامها")
        self.assertIn("المدفوع في سجلات الدفعات لا يساوي حركات الدفع في الرصيد.", rows[0]["reasons"])

    def test_the_csv_is_the_page_row_for_row(self):
        ReserveEntry.objects.filter(kind=EntryKind.PAYOUT, payout=self.paid).delete()  # with a mismatch in it
        page = self.client.get(self.url).context["result"]
        r = self.client.get(f"/ops/programmes/reconciliation/file/?programme={self.p.pk}"
                            f"&week={self.week.week_start.isoformat()}")
        self.assertIn(f'filename="reconciliation_programme-{self.p.pk}_week-{self.week.week_start.isoformat()}.csv"',
                      r["Content-Disposition"])
        lines = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
        header, body = lines[0], lines[1:]
        self.assertEqual(len(body), len(page["rows"]) + 1)
        for shown, line in zip(page["rows"] + [page["total"]], body):
            cells = dict(zip(header, line))
            self.assertEqual(cells["business"], "TOTAL" if shown is page["total"] else shown["name"])
            self.assertEqual([cells[f"{c}_ils"] for c in ("owed", "reserved", "paid", "came_back", "still_open")],
                             [shekels(a) for a in shown["figures"][1:]])
            self.assertEqual(bool(cells["mismatch"]), shown["mismatch"])
        self.assertTrue(AuditEvent.objects.filter(action="reconciliation_exported").exists())

    def test_the_page_reads_in_english(self):
        r = self.client.get(self.url + "&lang=en")
        self.assertContains(r, "Weekly reconciliation")
        self.assertContains(r, "Still open")
