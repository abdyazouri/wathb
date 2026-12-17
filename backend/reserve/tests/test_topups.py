"""Top-ups into the reserved balance: recorded by the admin (validated, idempotent on the same reference, a different
use of a reference refused), the fee borne as set (the business by default: it is credited what arrived), the last
source wallet kept, a waiting seat funded at once, «أعلمنا بتحويلك» matched, a void never takes money already
committed; the business sees its balance and Wathb's merchant wallet; concurrent top-ups never double-credit."""
import threading

from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from audit.models import AuditEvent
from reserve import weeks
from reserve.models import ClaimStatus, OperatingEntry, ReserveAccount, ReserveSeat, ReserveTopUp, SeatStatus
from reserve.tests.helpers import DAY, SHARE_PER_DAY, Fixture
from reserve.tests.test_weeks import H, ON

URL = "/api/v1/admin/reserve/topups/"


class TopUpBase(Fixture):
    def setUp(self):
        self.admin = self.make_admin()
        self.start = timezone.localdate() + 20 * DAY
        self.p = self.programme(self.start, weeks=4)
        self.p.wathb_funded_on = timezone.localdate()
        self.p.save(update_fields=["wathb_funded_on"])
        self.b = self.business("أ")
        self.join(self.p, self.b)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def record(self, **body):
        data = {"business": self.b.pk, "programme": self.p.pk, "amount_sent": 10_000, "fee": 0,
                "reference": "JP-777", "source_wallet": "0599123456", "source_provider": "JAWWAL_PAY", **body}
        return self.api.post(URL, data, format="json")


@ON
class TopUpTests(TopUpBase, TestCase):
    def test_recorded_validated_and_idempotent(self):
        for body, code in (({"amount_sent": 0}, "amount"), ({"fee": 10_000}, "fee"), ({"reference": " "}, "reference"),
                           ({"source_wallet": ""}, "source_wallet"),
                           ({"received_on": (timezone.localdate() + DAY).isoformat()}, "future_date")):
            r = self.record(**body)
            self.assertEqual((r.status_code, r.data["error"]), (400, code), body)
        r = self.record(fee=150)
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual((r.data["topup"]["amount_credited"]["amount"], r.data["account"]["free"]["amount"]),
                         (9_850, 9_850))  # the business bears the fee: credited what arrived
        again = self.record(fee=150)
        self.assertEqual((again.status_code, ReserveTopUp.objects.count()), (201, 1))  # same reference: idempotent
        self.assertEqual(ReserveAccount.objects.get().free, 9_850)
        self.assertEqual(self.record(amount_sent=5_000).data["error"], "duplicate_reference")
        account = ReserveAccount.objects.get()
        self.assertEqual((account.last_source_wallet, account.last_source_provider), ("0599123456", "JAWWAL_PAY"))
        self.assertTrue(AuditEvent.objects.filter(action="reserve_topup_recorded").exists())

    @override_settings(RESERVE_TOPUP_FEE_BEARER="wathb")
    def test_wathb_can_bear_the_fee(self):
        r = self.record(fee=150)
        self.assertEqual(r.data["topup"]["amount_credited"]["amount"], 10_000)
        self.assertEqual(OperatingEntry.objects.get().amount, -150)

    def test_a_waiting_seat_is_funded_by_the_topup(self):
        days = weeks.work_days(self.p, self.start)
        request, *_ = weeks.timeline(self.p, self.start, days)
        weeks.open_weeks(request + H)
        seat = ReserveSeat.objects.get()
        self.record(amount_sent=seat.share - 1, reference="JP-1")
        self.assertEqual(ReserveSeat.objects.get().status, SeatStatus.INVITED)
        self.record(amount_sent=1, reference="JP-2")
        seat.refresh_from_db()
        account = ReserveAccount.objects.get()
        self.assertEqual((seat.status, account.free, account.committed), (SeatStatus.FUNDED, 0, 2 * 6 * SHARE_PER_DAY))

    def test_a_void_never_takes_committed_money(self):
        days = weeks.work_days(self.p, self.start)
        request, *_ = weeks.timeline(self.p, self.start, days)
        weeks.open_weeks(request + H)
        topup = self.record(amount_sent=2 * 6 * SHARE_PER_DAY).data["topup"]  # funds the seat
        r = self.api.post(f"{URL}{topup['id']}/void/", {"reason": "خطأ"}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "spent"))
        other = self.record(amount_sent=500, reference="JP-9").data["topup"]
        self.assertEqual(self.api.post(f"{URL}{other['id']}/void/", {"reason": ""}, format="json").data["error"],
                         "note")
        r = self.api.post(f"{URL}{other['id']}/void/", {"reason": "سُجّل مرتين"}, format="json")
        self.assertEqual((r.status_code, ReserveAccount.objects.get().free), (200, 0))

    def test_the_business_notifies_and_sees_its_balance(self):
        business = APIClient()
        business.force_authenticate(self.b.user)
        r = business.post("/api/v1/programmes/reserve/notify-transfer/",
                          {"programme": self.p.pk, "amount": 10_000, "reference": "JP-5", "source_wallet": "0599"},
                          format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(ReserveAccount.objects.filter(business=self.b).first(), None)  # adds nothing by itself
        claim = self.api.get(URL).data["claims"][0]
        self.record(reference="JP-5", claim=claim["id"])
        from reserve.models import TopUpClaim
        self.assertEqual(TopUpClaim.objects.get().status, ClaimStatus.MATCHED)
        with self.settings(WATHB_MERCHANT_WALLET="0599000777"):
            mine = business.get("/api/v1/programmes/reserve/").data
        self.assertEqual((mine["merchant"]["wallet"], mine["accounts"][0]["free"]["amount"]), ("0599000777", 10_000))

    def test_refused_while_off(self):
        with self.settings(RESERVED_WAGES_ENABLED=False):
            self.assertEqual(self.record().data["error"], "disabled")


@ON
class ConcurrentTopUpTests(TopUpBase, TransactionTestCase):
    def test_the_same_reference_twice_at_once_credits_once(self):
        barrier = threading.Barrier(2)
        codes = []

        def send():
            try:
                barrier.wait()
                api = APIClient()
                api.force_authenticate(self.admin)
                codes.append(api.post(URL, {"business": self.b.pk, "programme": self.p.pk, "amount_sent": 10_000,
                                            "reference": "JP-CC", "source_wallet": "0599"}, format="json").status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=send) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(ReserveTopUp.objects.count(), 1)
        self.assertEqual(ReserveAccount.objects.get().free, 10_000)
