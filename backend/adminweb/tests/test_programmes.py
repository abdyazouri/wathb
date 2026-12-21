"""«البرامج» in the admin web panel: the list, a programme's page and its fund weeks (no «تسوية الآن» on production),
cancelling before the start with the apps' words and the name, the daily payments (paying with the amount and the
name, «تم الحل», absent with the worker's name, the ready file), the same audit events as the API, and the overview's
scheduler line."""
import datetime

from django.utils import timezone
from rest_framework.test import APIClient

from adminweb.tests.helpers import password_sign_in
from audit.models import AuditEvent
from fund import daily
from fund.models import DailyPayment, WorkerAbsence
from fund.tests.test_daily import D1, DailyBase
from programmes.models import BusinessConfirmation, FundingPath, Payer, Programme
from yawmiyati.app_rules import texts

FIELDS = ("actor_id", "action", "model_name", "details")


class Base(DailyBase):
    def setUp(self):
        super().setUp()
        password_sign_in(self, "0599950001", "Admin-Pass-2026")
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def ask(self, url, **body):
        r = self.client.post(url, body)
        self.assertEqual(r.status_code, 200, r.context.get("error") if r.context else r)
        self.assertIsNotNone(r.context["ask"], r.context.get("error"))
        return r.context["ask"]

    def confirm(self, url, ask, **extra):
        return self.client.post(url, {"action": ask["action"], "confirm": "1", "token": ask["token"],
                                      **ask.get("fields", {}), **extra})

    def future(self, name="برنامج قادم", **extra):
        start = timezone.localdate() + datetime.timedelta(days=10)
        return Programme.objects.create(
            institution=self.fund, name=name, start_date=start, end_date=start + datetime.timedelta(days=60),
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=1_000_000,
            category="CONSTRUCTION", funding_path=extra.pop("funding_path", FundingPath.FUND),
            operating_days_per_week=6, share_payment_method="x", **extra)

    def last_two(self, action):
        return list(AuditEvent.objects.filter(action=action).order_by("timestamp").values(*FIELDS, "ip_address"))[-2:]


class ProgrammePageTests(Base):
    def test_the_list_and_a_fund_programme_with_its_weeks(self):
        r = self.client.get("/ops/programmes/")
        self.assertContains(r, self.p.name)
        self.assertContains(r, "جارٍ")
        page = self.client.get(r.context["rows"][0]["url"])
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "أسابيع الصندوق")
        self.assertContains(page, "٢٤٠ ₪")  # the reserved quorum
        self.assertEqual(len(page.context["fund"]["weeks"]), 1)
        self.assertNotContains(page, "settle-now")
        self.assertNotContains(page, 'value="settle"')
        self.assertFalse(page.context["programme"]["can_cancel"])  # started

    def test_cancel_asks_with_the_name_and_the_apps_words(self):
        p = self.future()
        url = f"/ops/programmes/{p.pk}/"
        ask = self.ask(url, action="cancel", note="خطأ في التاريخ")
        self.assertEqual(ask["question"], f"إلغاء «{p.name}» قبل بدايته؟ {texts()['programme_cancel_admin']}")
        self.assertIsNone(Programme.objects.get(pk=p.pk).cancelled_on)
        r = self.confirm(url, ask)
        self.assertEqual(r["Location"], url)
        self.assertIsNotNone(Programme.objects.get(pk=p.pk).cancelled_on)
        self.assertEqual(self.confirm(url, ask)["Location"], url)  # a refresh: nothing more
        other = self.future("برنامج آخر")
        self.api.post(f"/api/v1/admin/programmes/{other.pk}/cancel/", {"note": "خطأ في التاريخ"}, format="json")
        web, app = self.last_two("programme_cancelled")
        self.assertEqual({k: web[k] for k in FIELDS}, {k: app[k] for k in FIELDS})
        self.assertTrue(web["ip_address"] and app["ip_address"])

    def test_wathb_pays_has_its_own_words(self):
        p = self.future(funding_path=FundingPath.INSTITUTION_DIRECT, payer=Payer.WATHB)
        ask = self.ask(f"/ops/programmes/{p.pk}/", action="cancel")
        self.assertIn(texts()["wathb_cancel_admin"], ask["question"])

    def test_a_started_programme_cannot_be_cancelled(self):
        r = self.client.post(f"/ops/programmes/{self.p.pk}/", {"action": "cancel"})
        self.assertIn("بدأ البرنامج", self.client.get(r["Location"]).content.decode())
        self.assertIsNone(Programme.objects.get(pk=self.p.pk).cancelled_on)


class DailyTests(Base):
    URL = "/ops/programmes/daily/?from={d}&to={d}"

    def url(self, day=D1):
        return self.URL.format(d=day.isoformat())

    def test_the_day_list_shows_what_the_app_shows(self):
        self.work(self.worker("سامي"))
        r = self.client.get(self.url())
        [group] = r.context["groups"]
        [day] = group["days"]
        self.assertEqual((day["state"], day["can_pay"]), ("READY", True))
        self.assertContains(r, "سامي")
        self.assertContains(r, "جاهز للدفع")
        self.assertNotContains(r, "+9705988")  # no phone before «اتصل بالعامل» is due

    def test_pay_asks_with_the_amount_and_the_name_then_records_once(self):
        self.work(self.worker())
        url = self.url()
        ask = self.ask(url, action="pay", programme=self.p.pk, business=self.b.pk, date=D1.isoformat(), reference="JP-7")
        self.assertIn(f"دفع ٢٠ ₪ إلى {self.b.legal_name}", ask["question"])
        self.assertFalse(DailyPayment.objects.exists())
        self.confirm(url, ask)
        self.assertEqual(DailyPayment.objects.get().reference, "JP-7")
        self.confirm(url, ask)
        self.assertEqual(DailyPayment.objects.count(), 1)
        event = AuditEvent.objects.get(action="fund_daily_payment_recorded")
        self.assertEqual((event.actor, event.details["amount"]), (self.admin, 2000))

    def test_a_confirmation_for_another_reference_pays_nothing(self):
        self.work(self.worker())
        ask = self.ask(self.url(), action="pay", programme=self.p.pk, business=self.b.pk, date=D1.isoformat(),
                       reference="JP-7")
        self.confirm(self.url(), ask, reference="JP-8")
        self.assertFalse(DailyPayment.objects.exists())

    def test_absent_asks_with_the_workers_name(self):
        task = self.work(self.worker("ليلى"), status="AWAITING_ACK", proof="")
        url = self.url()
        ask = self.ask(url, action="absent", assignment=str(task.pk))
        self.assertIn("«ليلى» لم يحضر", ask["question"])
        self.assertFalse(WorkerAbsence.objects.exists())
        self.confirm(url, ask)
        self.assertTrue(WorkerAbsence.objects.filter(assignment=task).exists())
        self.assertTrue(AuditEvent.objects.filter(action="fund_worker_marked_absent", object_id=str(task.pk)).exists())
        self.assertEqual(self.client.post(url, {"action": "absent", "assignment": "not-a-uuid"}).status_code, 404)

    def test_resolve_a_not_received_report_as_the_api(self):
        self.work(self.worker())
        daily.record_payment(self.p, self.b, D1, "JP-1", self.admin)
        payment = DailyPayment.objects.get()
        payment.business_status = BusinessConfirmation.NOT_RECEIVED
        payment.save(update_fields=["business_status"])
        url = self.url()
        r = self.client.post(url, {"action": "resolve", "payment": payment.pk, "notes": ""})
        self.assertContains(r, "اكتب ملاحظات الحل", status_code=400)
        self.client.post(url, {"action": "resolve", "payment": payment.pk, "notes": "وصل بعد يوم"})
        self.assertIsNotNone(DailyPayment.objects.get().admin_resolved_at)
        DailyPayment.objects.update(admin_resolved_at=None)
        self.api.post(f"/api/v1/admin/fund/daily/payments/{payment.pk}/resolve/", {"notes": "وصل بعد يوم"},
                      format="json")
        web, app = self.last_two("daily_support_issue_resolved")
        self.assertEqual({k: web[k] for k in FIELDS}, {k: app[k] for k in FIELDS})

    def test_the_ready_file_as_the_api(self):
        self.work(self.worker())
        r = self.client.get(f"/ops/programmes/daily/ready.csv?from={D1}&to={D1}")
        self.assertEqual(r["Content-Type"], "text/csv; charset=utf-8")
        body = r.content.decode("utf-8-sig")
        self.assertIn(self.b.legal_name, body)
        self.assertIn("0599111222", body)  # the support wallet, as in the app's file
        api = self.api.get(f"/api/v1/admin/fund/daily/ready.csv?from={D1}&to={D1}")
        self.assertEqual(api.content.decode("utf-8-sig"), body)
        web, app = self.last_two("fund_daily_file_downloaded")
        self.assertEqual({k: web[k] for k in FIELDS}, {k: app[k] for k in FIELDS})
        self.assertNotIn("0599111222", str(web["details"]))
