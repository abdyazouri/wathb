"""A weekly cap on supported days changed after the programme started counts from the next week only: days already
worked keep the cap they were counted under (programmes.editing, programmes.ledger). Before the start it changes at
once. The admin API takes the cap and the descriptive fields through the same rule."""
import datetime

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from programmes import editing
from programmes import ledger as L
from programmes.models import ProgrammeBusiness, ProgrammeCapChange
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before

TODAY = timezone.localdate()
THIS_WEEK = saturday_on_or_before(TODAY)
LAST_WEEK = THIS_WEEK - datetime.timedelta(days=7)
NEXT_WEEK = THIS_WEEK + datetime.timedelta(days=7)


class CapChangeTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user("+970599700001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.programme = make_programme(start=LAST_WEEK - datetime.timedelta(days=7), weeks=6,
                                        weekly_days_cap_per_business=3)
        _, self.business = make_business("+970599700010", name="ورشة")
        self.membership = ProgrammeBusiness.objects.create(programme=self.programme, business=self.business,
                                                           joined_on=self.programme.start_date)
        for n in range(3):  # three verified days last week
            make_day(self.programme, self.business, make_worker(f"+97059970002{n}"),
                     LAST_WEEK + datetime.timedelta(days=n), wage_status="VERIFIED_PAID", proof="WORKER_ACK")

    def last_week_days(self):
        return L.Ledger(self.programme).line(LAST_WEEK, self.business.pk).verified_days

    def test_lowering_the_programme_cap_after_the_start_never_cuts_days_already_worked(self):
        self.assertEqual(self.last_week_days(), 3)
        changes = editing.update_programme(self.programme, {"weekly_days_cap_per_business": 1}, actor=self.admin)
        self.assertEqual(changes["weekly_days_cap_per_business"], ["3", "1", f"from {NEXT_WEEK}"])
        self.assertEqual(self.last_week_days(), 3)  # earned under 3: still 3
        ledger = L.Ledger(self.programme)
        self.assertEqual(ledger.cap_for(self.business.pk, THIS_WEEK), 3)  # the current week keeps it too
        self.assertEqual(ledger.cap_for(self.business.pk, NEXT_WEEK), 1)
        self.assertEqual(list(ProgrammeCapChange.objects.values_list("cap", "effective_from")),
                         [(3, saturday_on_or_before(self.programme.start_date)), (1, NEXT_WEEK)])

    def test_two_changes_in_one_week_keep_only_the_last(self):
        editing.update_programme(self.programme, {"weekly_days_cap_per_business": 1}, actor=self.admin)
        editing.update_programme(self.programme, {"weekly_days_cap_per_business": 2}, actor=self.admin)
        self.assertEqual(list(ProgrammeCapChange.objects.values_list("cap", flat=True)), [3, 2])
        self.assertEqual(L.Ledger(self.programme).cap_for(self.business.pk, NEXT_WEEK), 2)

    def test_a_business_cap_too(self):
        self.membership.weekly_cap = 3
        self.membership.save()
        effective = editing.change_business_cap(self.membership, 1, actor=self.admin)
        self.assertEqual(effective, NEXT_WEEK)
        self.assertEqual(self.last_week_days(), 3)
        self.assertEqual(L.Ledger(self.programme).cap_for(self.business.pk, NEXT_WEEK), 1)
        self.assertEqual(ProgrammeBusiness.objects.get(pk=self.membership.pk).weekly_cap, 1)

    def test_before_the_start_it_changes_at_once(self):
        future = make_programme(start=TODAY + datetime.timedelta(days=10), weekly_days_cap_per_business=3,
                                institution=self.programme.institution)
        editing.update_programme(future, {"weekly_days_cap_per_business": 1}, actor=self.admin)
        self.assertFalse(ProgrammeCapChange.objects.filter(programme=future).exists())
        self.assertEqual(L.Ledger(future).cap_for(self.business.pk, future.start_date), 1)

    def test_the_api_takes_the_cap_and_the_descriptive_fields_through_the_same_rule(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        url = f"/api/v1/admin/programmes/{self.programme.pk}/"
        r = api.patch(url, {"weekly_days_cap_per_business": 2, "donor": "مانح آخر", "mou_signed": True}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.last_week_days(), 3)
        r = api.patch(url, {"name": "اسم جديد"}, format="json")  # started: still locked, as before
        self.assertEqual((r.status_code, r.data["locked_fields"]), (400, ["name"]))
