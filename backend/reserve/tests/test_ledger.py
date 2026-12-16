"""The reserved balance's ledger: every movement is an entry; no bucket ever goes below zero (in the code and in
the database); the entries always add up to what the account holds; every movement is audited."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from audit.models import AuditEvent
from reserve import ledger
from reserve.models import EntryKind, ReserveAccount
from reserve.tests.helpers import DAY, Fixture
from django.utils import timezone


class LedgerTests(Fixture, TestCase):
    def setUp(self):
        self.admin = self.make_admin()
        self.programme = self.programme(timezone.localdate() + 10 * DAY)
        self.business_ = self.business()

    def account(self):
        return ledger.account_for(self.programme, self.business_)

    def test_moves_and_the_entries_add_up(self):
        with transaction.atomic():
            a = self.account()
            ledger.move(a, EntryKind.TOPUP, 10_000, self.admin)
            ledger.move(a, EntryKind.COMMIT, 9_000, self.admin)
            ledger.move(a, EntryKind.HOLD, 3_000, self.admin)
            ledger.move(a, EntryKind.PAYOUT, 3_000, self.admin)
            ledger.move(a, EntryKind.HOLD, 3_000, self.admin)
            ledger.move(a, EntryKind.RELEASE, 3_000, self.admin)
            ledger.move(a, EntryKind.UNCOMMIT, 3_000, self.admin)
            ledger.move(a, EntryKind.REFUND, 5_000, self.admin)
        a = ReserveAccount.objects.get(pk=a.pk)
        self.assertEqual((a.free, a.committed, a.held), (2_000, 0, 0))
        self.assertEqual(ledger.entries_total(a), a.total)
        self.assertEqual(AuditEvent.objects.filter(action__startswith="reserve_").count(), 8)

    def test_never_below_zero(self):
        with transaction.atomic():
            a = self.account()
            ledger.move(a, EntryKind.TOPUP, 1_000)
            for kind, amount in ((EntryKind.COMMIT, 1_001), (EntryKind.HOLD, 1), (EntryKind.REFUND, 1_001),
                                 (EntryKind.PAYOUT, 1)):
                with self.assertRaises(ledger.ReserveError):
                    ledger.move(a, kind, amount)
            for bad in (0, -5, 1.5, True):
                with self.assertRaises(ledger.ReserveError):
                    ledger.move(a, EntryKind.TOPUP, bad)
        self.assertEqual(ReserveAccount.objects.get(pk=a.pk).free, 1_000)

    def test_the_database_refuses_a_negative_bucket(self):
        a = ledger.account_for(self.programme, self.business_, lock=False)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ReserveAccount.objects.filter(pk=a.pk).update(free=-1)
