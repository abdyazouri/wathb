"""The admin's file of fund business-days «جاهز للدفع» (GET /api/v1/admin/fund/daily/ready.csv): one line per READY
day with the support wallet and provider, confirmed and counted workers and the rate (amount = counted × rate), no
worker names or phones; the download is audited without the wallet."""
import csv
import io

from rest_framework.test import APIClient

from audit.models import AuditEvent
from fund import daily
from fund.tests.test_daily import D1, DailyBase

URL = "/api/v1/admin/fund/daily/ready.csv"


class DailyFileTests(DailyBase):
    def download(self, user=None, **query):
        api = APIClient()
        api.force_authenticate(user or self.admin)
        return api.get(URL, {"from": D1.isoformat(), "to": D1.isoformat(), **query})

    def rows(self, response):
        text = response.content.decode("utf-8")
        self.assertTrue(text.startswith("﻿"))
        return list(csv.reader(io.StringIO(text.lstrip("﻿"))))

    def test_ready_days_with_counts_rate_and_wallet(self):
        workers = [self.worker(name=f"عامل سري {i}") for i in range(3)]
        for w in workers:
            self.work(w)  # three confirmed, capacity 2
        r = self.download()
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "text/csv; charset=utf-8"))
        header, *lines = self.rows(r)
        self.assertEqual(header, ["key", "date", "programme", "business_id", "business", "confirmed_workers",
                                  "counted_workers", "rate_ils", "amount_ils", "wallet", "wallet_provider", "note",
                                  "payer"])
        self.assertEqual(len(lines), 1)
        row = dict(zip(header, lines[0]))
        self.assertEqual((row["date"], row["confirmed_workers"], row["counted_workers"], row["rate_ils"],
                          row["amount_ils"], row["wallet"], row["wallet_provider"], row["note"]),
                         (D1.isoformat(), "3", "2", "20.00", "40.00", '="0599111222"', "JAWWAL_PAY", ""))  # as text
        self.assertEqual(row["payer"], "fund")
        content = r.content.decode("utf-8")
        for w in workers:
            self.assertNotIn(w.worker_profile.full_name, content)
            self.assertNotIn(w.phone, content)
            self.assertNotIn(w.phone.replace("+970", "0"), content)
        event = AuditEvent.objects.get(action="fund_daily_file_downloaded")
        self.assertEqual(event.details["rows"], 1)
        self.assertNotIn("0599111222", str(event.details))

    def test_only_ready_days(self):
        self.work(self.worker(), status="AWAITING_ACK", proof="")  # waiting for the worker
        self.assertEqual(len(self.rows(self.download())), 1)  # the header only
        day = self.day()
        self.assertEqual(day.state, daily.WAITING)

    def test_a_paid_day_leaves_the_file(self):
        self.work(self.worker())
        daily.record_payment(self.p, self.b, D1, "JP-FUND-1", self.admin)
        self.assertEqual(len(self.rows(self.download())), 1)

    def test_no_wallet_is_said(self):
        self.b.support_wallet = ""
        self.b.save(update_fields=["support_wallet"])
        self.work(self.worker())
        header, line = self.rows(self.download())
        self.assertEqual(dict(zip(header, line))["note"], "no_wallet")

    def test_admins_only(self):
        from programmes.tests.helpers import make_business
        user, _ = make_business("+970599777001")
        self.assertEqual(self.download(user=user).status_code, 403)

    def test_a_name_never_runs_as_a_formula(self):
        self.b.legal_name = "=HYPERLINK(\"http://x\",\"y\")"
        self.b.save(update_fields=["legal_name"])
        self.work(self.worker())
        header, line = self.rows(self.download())
        self.assertEqual(dict(zip(header, line))["business"], "'=HYPERLINK(\"http://x\",\"y\")")
