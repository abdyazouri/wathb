"""The weekly reconciliation: wages declared and not confirmed after RECONCILIATION_WAGE_HOURS (the same list as
«الأجور المتأخرة»), disputed wages, a reference used twice, support payments not answered after
RECONCILIATION_SUPPORT_DAYS, «لم يصلني» until «تم الحل»; the admin's JSON and CSV (no worker names or phones,
audited); the institution's own section and CSV."""
import csv
import datetime
import io

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from audit.models import AuditEvent
from disputes.models import Dispute, DisputeStatus
from fund.models import DailyPayment
from programmes import ledger as L
from programmes import services
from programmes.models import BusinessConfirmation, FundingPath, MemberRole, SupportPayment
from programmes.tests.helpers import make_business, make_day, make_member, make_programme, make_worker, \
    saturday_on_or_before
from reporting import reconciliation
from wages.models import PaymentDeclaration, PaymentDeclarationStatus

DAY = datetime.timedelta(days=1)
PASSWORD = "Strong-Pass-2026!"


class ReconciliationBase(TestCase):
    def setUp(self):
        self.now = timezone.now()
        self.programme = make_programme(funding_path=FundingPath.INSTITUTION_DIRECT)
        self.week = saturday_on_or_before(self.programme.start_date)
        if self.week < self.programme.start_date:
            self.week += 7 * DAY
        self.monday = self.week + 2 * DAY
        self.biz_user, self.business = make_business("+970599660001", name="منشأة المطابقة")
        services.add_business(self.programme, self.business, self.programme.start_date)
        self.admin = User.objects.create_user("+970599660009", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.n = 0

    def worker(self):
        self.n += 1
        return make_worker(f"+97059967{self.n:04d}", name=f"عامل سري {self.n}")

    def declared(self, hours_ago, reference="JP-1", day=None, status="AWAITING_ACK"):
        task = make_day(self.programme, self.business, self.worker(), day or self.monday, status)
        wage = task.wage_obligation
        d = PaymentDeclaration.objects.create(wage_obligation=wage, declared_amount=wage.amount, currency="ILS",
                                              payment_date=self.monday, payment_method="JAWWAL_PAY",
                                              transaction_reference=reference, declared_by=self.biz_user)
        PaymentDeclaration.objects.filter(pk=d.pk).update(declared_at=self.now - datetime.timedelta(hours=hours_ago))
        return wage

    def report(self):
        return reconciliation.for_admin(self.monday, now=self.now)


class AdminReconciliationTests(ReconciliationBase):
    def test_wages_declared_and_not_confirmed_after_24_hours(self):
        old = self.declared(30, reference="JP-OLD")
        self.declared(2, reference="JP-NEW")
        items = self.report()["sections"]["wages_unconfirmed"]
        self.assertEqual([i["id"] for i in items], [str(old.pk)])
        self.assertEqual((items[0]["reference"], items[0]["waiting_hours"]), ("JP-OLD", 30))
        self.assertEqual(items[0]["amount_display"], "٥٠ ₪")
        with override_settings(RECONCILIATION_WAGE_HOURS=1):
            self.assertEqual(len(self.report()["sections"]["wages_unconfirmed"]), 2)

    def test_the_stale_wage_list_uses_the_same_hours(self):
        old = self.declared(30, reference="JP-OLD")
        self.declared(2, reference="JP-NEW")
        api = APIClient()
        api.force_authenticate(self.admin)
        self.assertEqual([w["id"] for w in api.get("/api/v1/admin/disputes/stale-wages/").data], [str(old.pk)])
        with override_settings(RECONCILIATION_WAGE_HOURS=1):
            self.assertEqual(len(api.get("/api/v1/admin/disputes/stale-wages/").data), 2)

    def test_disputed_wages(self):
        wage = self.declared(1, status="DISPUTED")
        Dispute.objects.create(category="PAYMENT_NOT_RECEIVED", assignment=wage.assignment, wage_obligation=wage,
                               raised_by=wage.assignment.worker, description="لم يصل", status=DisputeStatus.OPEN)
        items = self.report()["sections"]["wages_disputed"]
        self.assertEqual([i["id"] for i in items], [str(wage.pk)])

    def test_a_reference_used_twice(self):
        a = self.declared(1, reference="JP 123-45")
        b = self.declared(1, reference="jp12345")
        self.declared(1, reference="JP-OTHER")
        rejected = self.declared(1, reference="JP-REJ")
        PaymentDeclaration.objects.filter(wage_obligation=rejected).update(status=PaymentDeclarationStatus.REJECTED)
        self.declared(1, reference="jp-rej")
        items = self.report()["sections"]["duplicate_references"]
        self.assertEqual(len(items), 1)
        self.assertEqual(sorted(u["id"] for u in items[0]["uses"]), sorted([str(a.pk), str(b.pk)]))

    def test_a_reference_shared_with_a_support_payment(self):
        self.declared(1, reference="BANK-77")
        make_day(self.programme, self.business, self.worker(), self.monday, "VERIFIED_PAID", "WORKER_ACK")
        L.record_payment(self.programme, self.week, self.business.pk, "bank 77", self.admin)
        kinds = sorted(u["kind"] for u in self.report()["sections"]["duplicate_references"][0]["uses"])
        self.assertEqual(kinds, ["institution_support", "wage"])

    def test_support_payments_not_answered_after_3_days_and_not_received_until_resolved(self):
        make_day(self.programme, self.business, self.worker(), self.monday, "VERIFIED_PAID", "WORKER_ACK")
        payment = L.record_payment(self.programme, self.week, self.business.pk, "BANK-1", self.admin)
        self.assertEqual(self.report()["counts"]["institution_unconfirmed"], 0)  # recent
        SupportPayment.objects.filter(pk=payment.pk).update(recorded_at=self.now - 4 * DAY)
        self.assertEqual(self.report()["counts"]["institution_unconfirmed"], 1)
        SupportPayment.objects.filter(pk=payment.pk).update(business_status=BusinessConfirmation.NOT_RECEIVED)
        counts = self.report()["counts"]
        self.assertEqual((counts["institution_unconfirmed"], counts["institution_not_received"]), (0, 1))
        SupportPayment.objects.filter(pk=payment.pk).update(admin_resolved_at=self.now)
        self.assertEqual(self.report()["counts"]["institution_not_received"], 0)

    def test_fund_daily_payments(self):
        fund = make_programme(funding_path=FundingPath.FUND, name="برنامج الصندوق")
        kwargs = dict(programme=fund, business=self.business, confirmed_workers=1, rate=2000, amount=2000,
                      recorded_by=self.admin)
        pending = DailyPayment.objects.create(work_date=self.monday, reference="F-1", **kwargs)
        lost = DailyPayment.objects.create(work_date=self.monday + DAY, reference="F-2",
                                           business_status=BusinessConfirmation.NOT_RECEIVED, **kwargs)
        DailyPayment.objects.create(work_date=self.monday - 7 * DAY, reference="F-3", **kwargs)  # another week
        DailyPayment.objects.filter(work_date__lte=self.monday).update(recorded_at=self.now - 4 * DAY)
        sections = self.report()["sections"]
        self.assertEqual([i["id"] for i in sections["fund_unconfirmed"]], [str(pending.pk)])
        self.assertEqual([i["id"] for i in sections["fund_not_received"]], [str(lost.pk)])
        DailyPayment.objects.filter(pk=lost.pk).update(admin_resolved_at=self.now, admin_resolution_notes="وصل")
        self.assertEqual(self.report()["counts"]["fund_not_received"], 0)

    def test_another_week_is_not_listed(self):
        self.declared(30, day=self.monday + 7 * DAY)
        self.assertEqual(self.report()["counts"]["wages_unconfirmed"], 0)

    def test_the_admin_api_and_csv(self):
        wage = self.declared(30, reference="JP-OLD")
        api = APIClient()
        api.force_authenticate(self.admin)
        r = api.get("/api/v1/admin/reconciliation/", {"week": self.monday.isoformat()})
        self.assertEqual((r.status_code, r.data["week_start"], r.data["counts"]["wages_unconfirmed"]),
                         (200, self.week.isoformat(), 1))
        self.assertEqual(r.data["thresholds"], {"wage_hours": 24, "support_days": 3})
        self.assertEqual(api.get("/api/v1/admin/reconciliation/", {"week": "x"}).status_code, 400)
        r = api.get("/api/v1/admin/reconciliation/export/", {"week": self.monday.isoformat()})
        text = r.content.decode("utf-8").lstrip("﻿")
        header, *rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(header, reconciliation.CSV_HEADER)
        self.assertEqual((rows[0][0], rows[0][1], rows[0][7], rows[0][8], rows[0][9]),
                         ("wages_unconfirmed", str(wage.pk), "AWAITING_ACK", "30h", "JP-OLD"))
        self.assertNotIn("عامل سري", text)
        self.assertNotIn("59967", text)  # no worker phone
        self.assertTrue(AuditEvent.objects.filter(action="reconciliation_downloaded").exists())
        worker = make_worker("+970599660099")
        api.force_authenticate(worker)
        self.assertEqual(api.get("/api/v1/admin/reconciliation/").status_code, 403)


class InstitutionSectionTests(ReconciliationBase):
    def setUp(self):
        super().setUp()
        make_day(self.programme, self.business, self.worker(), self.monday, "VERIFIED_PAID", "WORKER_ACK")
        payment = L.record_payment(self.programme, self.week, self.business.pk, "BANK-1", self.admin)
        SupportPayment.objects.filter(pk=payment.pk).update(recorded_at=self.now - 4 * DAY)
        other = make_programme(name="برنامج آخر")
        _, other_business = make_business("+970599660050", name="منشأة أخرى")
        services.add_business(other, other_business, other.start_date)
        self.manager = make_member(self.programme, MemberRole.MANAGER, password=PASSWORD)

    def test_the_statements_page_and_csv_show_this_programme_only(self):
        self.client.post(reverse("programmes:login"), {"email": self.manager.user.email, "password": PASSWORD})
        page = self.client.get(reverse("programmes:statements"), {"week": self.week.isoformat()}).content.decode()
        self.assertIn("ما لم يتطابق في هذا الأسبوع", page)
        self.assertIn("«منشأة المطابقة»: دُفع لها", page)
        self.assertNotIn("منشأة أخرى", page)
        r = self.client.get(reverse("programmes:statement-unmatched-csv"), {"week": self.week.isoformat()})
        text = r.content.decode("utf-8")
        self.assertIn("unconfirmed", text)
        self.assertIn("منشأة المطابقة", text)
        self.assertNotIn("عامل سري", text)
        rec = reconciliation.for_institution(self.programme, self.monday, now=self.now)
        self.assertEqual((len(rec["unconfirmed"]), len(rec["not_received"])), (1, 0))
