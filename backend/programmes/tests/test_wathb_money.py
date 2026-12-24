"""«وَثْب يدفع عنكم», phase c: the admin records the money (transfers in, returns, keeping the rest, carrying it to the
next programme, cancelling before the start, voiding a mistake), each locked, audited and emailed to the institution's
MANAGER and FINANCE (amount, date, the reference's last 4) with a correction when voided; what can go back never
includes what the open days may still cost."""
import threading

from django.db import connection
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from audit.models import AuditEvent
from fund.models import OutboxEmail
from programmes import wathb
from programmes.models import MemberRole, MoneyKind, Payer, ProgrammeMoney
from programmes.tests.helpers import make_day, make_member, make_programme, make_worker
from programmes.tests.test_wathb_daily import DAY, TODAY, WathbBase

URL = "/api/v1/admin/programmes/{}/money/"


class MoneyBase(WathbBase):
    def setUp(self):
        self.fixture()
        self.api = APIClient()
        self.api.force_authenticate(self.admin)
        self.url = URL.format(self.programme.pk)
        for role in (MemberRole.MANAGER, MemberRole.FINANCE, MemberRole.ME):
            make_member(self.programme, role, email=f"{role.lower()}-money@example.org")

    def post(self, path, **body):
        with self.captureOnCommitCallbacks(execute=True):
            return self.api.post(self.url + path, body, format="json")


class IncomingAndReturnTests(MoneyBase, TestCase):
    def test_incoming_validated_audited_emailed_and_funding(self):
        for body, code in (({"amount": 0, "reference": "T"}, "amount"), ({"amount": 100}, "reference"),
                           ({"amount": 100, "reference": "T", "on_date": (TODAY + DAY).isoformat()}, "future_date")):
            r = self.post("incoming/", **body)
            self.assertEqual((r.status_code, r.data["error"]), (400, code))
        r = self.post("incoming/", amount=12_000, reference="BANK-778899", on_date=(TODAY - DAY).isoformat())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["balance"]["incoming"]["amount"], 12_000)
        self.assertIsNone(r.data["balance"]["funded_on"])
        self.assertEqual(self.post("incoming/", amount=5, reference="bank-778899").data["error"], "duplicate_reference")
        r = self.post("incoming/", amount=8_000, reference="BANK-2")
        self.assertEqual(r.data["balance"]["funded_on"], TODAY.isoformat())
        self.assertEqual(AuditEvent.objects.filter(action="wathb_money_recorded").count(), 2)
        mails = OutboxEmail.objects.filter(kind="programme_money")
        self.assertEqual(sorted({m.to_email for m in mails}),
                         ["finance-money@example.org", "manager-money@example.org"])  # not ME
        first = mails.filter(body__contains="••••8899").first()
        self.assertIsNotNone(first)
        self.assertNotIn("BANK-778899", first.body)
        self.assertIn("لا تُخصم أي رسوم لوَثْب من هذا الرصيد.", first.body)

    def test_a_return_never_includes_what_the_open_days_may_cost(self):
        self.post("incoming/", amount=self.budget, reference="IN-1")
        self.funded_from(self.start)
        make_day(self.programme, self.businesses[0], self.worker(), self.start + DAY, "AWAITING_ACK")  # open: 2,500
        self.assertEqual(wathb.returnable(self.programme), self.budget - 2_500)
        r = self.post("returns/", amount=self.budget, reference="R-1")
        self.assertEqual((r.status_code, r.data["error"]), (400, "over_returnable"))
        r = self.post("returns/", amount=self.budget - 2_500, reference="R-1")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["balance"]["returned"]["amount"], self.budget - 2_500)
        self.assertTrue(OutboxEmail.objects.filter(subject__startswith="إعادة من رصيد").exists())

    def test_only_admins_and_only_wathb_programmes(self):
        other = make_programme(institution=self.programme.institution, name="تدفعه المؤسسة")
        self.assertEqual(self.api.get(URL.format(other.pk)).status_code, 404)
        worker = make_worker("+970599480099")
        api = APIClient()
        api.force_authenticate(worker)
        self.assertEqual(api.get(self.url).status_code, 403)


class KeepCarryVoidCancelTests(MoneyBase, TestCase):
    def setUp(self):
        super().setUp()
        self.post("incoming/", amount=self.budget, reference="IN-1")

    def test_keep_for_next_then_carry_counts_toward_the_next_funding(self):
        self.assertEqual(self.post("keep-for-next/", note="").data["error"], "note")
        r = self.post("keep-for-next/", note="طلب كتابي من المؤسسة بتاريخ ١٢/١٢")
        self.assertEqual(r.data["balance"]["kept_for_next"]["amount"], self.budget)
        self.assertFalse(r.data["balance"]["return_due"])
        nxt = make_programme(institution=self.programme.institution, name="البرنامج القادم", payer=Payer.WATHB,
                             start=TODAY + 10 * DAY, support_budget=self.budget)
        foreign = make_programme(name="مؤسسة أخرى", payer=Payer.WATHB, start=TODAY + 10 * DAY)
        self.assertEqual(self.post("carry/", to_programme=foreign.pk, amount=100).data["error"], "same_institution")
        self.assertEqual(self.post("carry/", to_programme=nxt.pk, amount=self.budget + 1).data["error"],
                         "over_returnable")
        r = self.post("carry/", to_programme=nxt.pk, amount=self.budget)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["balance"]["carried_out"]["amount"], self.budget)
        nxt.refresh_from_db()
        self.assertEqual(nxt.wathb_funded_on, TODAY)  # CARRY_IN counts toward its funding
        into = ProgrammeMoney.objects.get(programme=nxt, kind=MoneyKind.CARRY_IN)
        self.assertEqual(into.counterpart.programme_id, self.programme.pk)
        self.assertTrue(OutboxEmail.objects.filter(body__contains="البرنامج القادم").exists())

    def test_void_a_mistake_with_a_correction_never_spent_money(self):
        entry = ProgrammeMoney.objects.get(programme=self.programme, reference="IN-1")
        self.post("returns/", amount=1_000, reference="R-1")
        self.assertEqual(self.post(f"entries/{entry.pk}/void/", reason="").data["error"], "note")
        r = self.post(f"entries/{entry.pk}/void/", reason="مبلغ خاطئ")
        self.assertEqual((r.status_code, r.data["error"]), (400, "void_spent"))  # 1,000 went back from it
        self.assertIsNone(ProgrammeMoney.objects.get(pk=entry.pk).voided_at)
        returned = ProgrammeMoney.objects.get(programme=self.programme, reference="R-1")
        self.assertEqual(self.post(f"entries/{returned.pk}/void/", reason="لم تُرسل").status_code, 200)
        r = self.post(f"entries/{entry.pk}/void/", reason="مبلغ خاطئ")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["balance"]["incoming"]["amount"], 0)
        self.assertIsNone(r.data["balance"]["funded_on"])  # nothing was paid: unfunded
        self.assertTrue(OutboxEmail.objects.filter(subject__startswith="تصحيح").exists())
        self.assertEqual(self.post(f"entries/{entry.pk}/void/", reason="x").data["error"], "already_voided")

    def test_cancel_before_the_start_only(self):
        self.assertEqual(self.post("cancel/").data["error"], "started")
        later = make_programme(institution=self.programme.institution, name="لم يبدأ", payer=Payer.WATHB,
                               start=TODAY + 5 * DAY, support_budget=5_000)
        url = URL.format(later.pk)
        with self.captureOnCommitCallbacks(execute=True):
            self.api.post(url + "incoming/", {"amount": 5_000, "reference": "L-1"}, format="json")
            r = self.api.post(url + "cancel/", {"note": "ألغت المؤسسة البرنامج"}, format="json")
        b = r.data["balance"]
        self.assertEqual((b["cancelled_on"], b["return_deadline"], b["returnable"]["amount"]),
                         (TODAY.isoformat(), (TODAY + 14 * DAY).isoformat(), 5_000))
        self.assertTrue(b["return_due"])


class ConcurrentReturnTests(MoneyBase, TransactionTestCase):
    def setUp(self):
        super().setUp()
        wathb.record_incoming(self.programme, 10_000, TODAY, "IN-1", self.admin)

    def test_two_returns_at_once_never_overdraw(self):
        barrier = threading.Barrier(2)
        results = []

        def give_back(reference):
            try:
                barrier.wait()
                wathb.record_return(self.programme, 10_000, TODAY, reference, self.admin)
                results.append("returned")
            except wathb.MoneyError as exc:
                results.append(str(exc))
            finally:
                connection.close()

        threads = [threading.Thread(target=give_back, args=(f"R-{i}",)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sorted(results), ["over_returnable", "returned"])
        self.assertEqual(wathb.money(self.programme)["returned"], 10_000)
