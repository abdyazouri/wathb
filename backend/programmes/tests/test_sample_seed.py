"""The sample programme (programmes/sample_seed.py, demo service only): its data, and what the institution's pages show
for it: 474 verified days and 6 with other proof, 240 workers, 10 of 10 businesses, wages 19,200 ₪, support due and
paid 9,600 ₪, 96% of the budget, the balance (in 10,000, paid 9,600, returned 400, left 0), nothing that needs
attention, and the final report."""
import time
from collections import defaultdict
from html import unescape

from django.test import TestCase
from django.urls import reverse

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from fund.models import DailyPayment
from programmes import ledger as L
from programmes import sample_seed
from programmes.i18n import text
from programmes.models import BusinessConfirmation, InstitutionMember
from programmes.views import Fmt

AR, EN = Fmt("ar"), Fmt("en")


class SampleSeedTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user("+970599450099", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        cls.programme = sample_seed.seed(cls.admin)

    def sign_in(self, lang="ar"):
        member = InstitutionMember.objects.get(institution=self.programme.institution, language=lang)
        self.assertFalse(member.user.has_usable_password())
        self.client.force_login(member.user, backend="programmes.backends.InstitutionEmailBackend")
        session = self.client.session
        session["org_login_at"] = time.time()
        session.save()

    def page(self, name, query=""):
        response = self.client.get(reverse(f"programmes:{name}") + query)
        self.assertEqual(response.status_code, 200)
        return unescape(response.content.decode())

    def test_the_data(self):
        p = self.programme
        self.assertEqual((p.institution.name, p.name, p.region), ("مؤسسة تجريبية", "برنامج التشغيل التجريبي", "غزة"))
        self.assertEqual((p.payer, p.eligibility, p.operating_days_per_week, p.mou_signed), ("WATHB", "OPEN", 6, True))
        self.assertEqual(p.wathb_funded_on, sample_seed.FUNDED)
        ledger = L.Ledger(p)
        c = L.count(ledger.days)
        self.assertEqual((c.total, c.verified, c.other_proof), (480, 474, 6))
        self.assertEqual(dict(c.other_by_proof), {"ADMIN_PHONE": 4, "DISPUTE_RESOLVED": 2})
        per_worker = defaultdict(list)
        for d in ledger.days:
            per_worker[d.worker_id].append(d)
        self.assertEqual(len(per_worker), 240)
        for days in per_worker.values():
            self.assertEqual(len(days), 2)
            self.assertEqual(len({d.work_date for d in days}), 2)
            self.assertEqual(len({d.business_id for d in days}), 2)
        per_business_day = defaultdict(int)
        for d in ledger.days:
            per_business_day[(d.business_id, d.work_date)] += 1
        self.assertEqual(set(per_business_day.values()), {2})
        self.assertEqual(len({d.work_date for d in ledger.days}), 24)
        self.assertTrue(all(d.work_date.weekday() != 4 for d in ledger.days))  # never a Friday
        weeks_with_other = {d.week for d in ledger.days if d.kind == L.OTHER_PROOF}
        self.assertEqual(len(weeks_with_other), 4)  # spread over the weeks
        payments = DailyPayment.objects.filter(programme=p)
        self.assertEqual(payments.count(), 240)
        self.assertEqual(sum(payments.values_list("amount", flat=True)), 960_000)
        self.assertFalse(payments.exclude(business_status=BusinessConfirmation.CONFIRMED).exists())
        self.assertEqual(len({(x.recorded_at.date()) for x in payments}), 24)  # each on its own date
        businesses = BusinessProfile.objects.filter(programme_memberships__programme=p)
        self.assertEqual(businesses.count(), 10)
        self.assertTrue(all(b.is_test and b.capacity == 2 for b in businesses))
        self.assertFalse(WorkerProfile.objects.filter(user__assignments__job__programme=p, is_test=False).exists())

    def test_the_dashboard(self):
        self.sign_in()
        page = self.page("dashboard")
        for words in (AR.n(474), AR.n(6), AR.n(240), AR.money(1_920_000),
                      AR.money(960_000), f"المدفوع منها {AR.money(960_000)}", f"{AR.n(96)}٪", "لا شيء يحتاج انتباهك الآن."):
            self.assertIn(words, page)
        self.assertIn(f"من {AR.n(10)}", page)
        self.assertNotIn('class="bar warn"', page)

    def test_the_balance(self):
        self.sign_in()
        page = self.page("balance")
        b = text("ar")["balance"]
        for label, amount in ((b["incoming"], 1_000_000), (b["paid"], 960_000), (b["returned"], 40_000),
                              (b["held"], 0)):
            self.assertIn(f'<th scope="row">{label}</th><td>{AR.money(amount)}</td>', page)
        self.assertNotIn("يُعاد إليكم المتبقي حتى", page)  # nothing left to return

    def test_the_final_report(self):
        self.sign_in()
        page = self.page("reports")
        self.assertIn("التقرير النهائي", page)
        final = page[page.index("التقرير النهائي"):]
        self.assertIn(AR.money(960_000), final)
        self.assertIn(f"{AR.money(960_000)} ({AR.n(96)}٪)", final)

    def test_in_english(self):
        self.sign_in("en")
        page = self.page("dashboard")
        self.assertIn(EN.money(960_000), page)
        self.assertIn("96%", page)
        self.assertIn("Nothing needs your attention right now.", page)
