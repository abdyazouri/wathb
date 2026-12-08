"""Simple programmes: validation, the funding path / institution kind rule, stage, OPEN vs LIST, and the
per-business weekly cap (capacity × operating days)."""
import datetime

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from observers.models import ObserverLevel
from programmes import ledger as L
from programmes import services
from programmes.models import Eligibility, FundingPath, Institution, InstitutionKind, Stage
from programmes.tests.helpers import HASH_KEY, make_business, make_day, make_programme, make_worker, saturday_on_or_before
from programmes.tests import test_eligibility as eligibility


def valid(**overrides):
    institution = overrides.pop("institution", None) or Institution.objects.create(name="جمعية")
    fields = dict(institution=institution, name="برنامج", start_date=datetime.date(2027, 1, 2),
                  end_date=datetime.date(2027, 1, 29), reference_daily_wage=4000, support_per_day=2000,
                  support_cap_per_day=2000, support_budget=100000, category="FOOD",
                  share_payment_method="تعويض أسبوعي للمنشأة من قناة المؤسسة")
    fields.update(overrides)
    return services.create_programme(**fields)


class ProgrammeValidationTests(TestCase):
    def test_a_simple_programme_and_its_defaults(self):
        p = valid()
        self.assertEqual((p.funding_path, p.eligibility, p.operating_days_per_week), (FundingPath.INSTITUTION_INDIRECT,
                                                                                      Eligibility.OPEN, 6))
        self.assertEqual((p.worker_visibility, p.mou_signed, p.data_sharing_signed), (ObserverLevel.PSEUDONYMISED, False, False))

    def test_invalid_programmes_are_refused(self):
        for overrides, field in (
                ({"start_date": datetime.date(2027, 2, 1)}, "end_date"),
                ({"support_per_day": 4500, "support_cap_per_day": 4500}, "support_per_day"),
                ({"support_budget": 0}, "support_budget"),
                ({"category": "SPACE"}, "category"),
                ({"operating_days_per_week": 0}, "operating_days_per_week"),
                ({"operating_days_per_week": 8}, "operating_days_per_week"),
        ):
            with self.subTest(field=field, overrides=overrides):
                with self.assertRaises(ValidationError) as ctx:
                    valid(**overrides)
                self.assertIn(field, ctx.exception.message_dict)

    def test_fund_exactly_when_the_institution_is_the_wathb_fund(self):
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        association = Institution.objects.create(name="جمعية", kind=InstitutionKind.ASSOCIATION)
        self.assertEqual(valid(institution=fund, funding_path=FundingPath.FUND).funding_path, FundingPath.FUND)
        for institution, path in ((fund, FundingPath.INSTITUTION_INDIRECT), (fund, FundingPath.INSTITUTION_DIRECT),
                                  (association, FundingPath.FUND)):
            with self.subTest(kind=institution.kind, path=path):
                with self.assertRaises(ValidationError) as ctx:
                    valid(institution=institution, funding_path=path)
                self.assertIn("funding_path", ctx.exception.message_dict)
        self.assertEqual(valid(institution=association, funding_path=FundingPath.INSTITUTION_DIRECT).funding_path,
                         FundingPath.INSTITUTION_DIRECT)

    def test_stage_comes_from_the_dates(self):
        today = timezone.localdate()
        day = datetime.timedelta(days=1)
        self.assertEqual(valid(start_date=today + day, end_date=today + 9 * day).stage, Stage.BEFORE_START)
        self.assertEqual(valid(start_date=today, end_date=today).stage, Stage.RUNNING)
        self.assertEqual(valid(start_date=today - 9 * day, end_date=today - day).stage, Stage.ENDED)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class OpenEligibilityTests(APITestCase):
    publish = eligibility.EligibilityTests.publish
    listed_titles = eligibility.EligibilityTests.listed_titles
    setUp = eligibility.EligibilityTests.setUp

    def test_open_programme_any_worker_sees_and_applies_with_the_note(self):
        self.programme.eligibility = Eligibility.OPEN
        self.programme.save(update_fields=["eligibility"])
        job = self.publish(timezone.localdate() + datetime.timedelta(days=1))
        self.assertEqual(job.programme, self.programme)
        self.assertIn(str(job.pk), self.listed_titles(self.outsider))
        self.client.force_authenticate(user=self.outsider)
        detail = self.client.get(reverse("job-detail", args=[job.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["programme_note"], f"هذه الفرصة مدعومة من {self.programme.institution.name}.")
        self.assertEqual(self.client.post(reverse("job-apply", args=[job.pk]), {}, format="json").status_code, 201)

    def test_list_programme_keeps_todays_behaviour_and_has_no_note(self):
        self.assertEqual(self.programme.eligibility, Eligibility.LIST)
        job = self.publish(timezone.localdate() + datetime.timedelta(days=1))
        self.assertNotIn(str(job.pk), self.listed_titles(self.outsider))
        self.client.force_authenticate(user=self.listed)
        self.assertIsNone(self.client.get(reverse("job-detail", args=[job.pk])).data["programme_note"])


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class BusinessWeeklyCapTests(TestCase):
    def test_capacity_times_operating_days_caps_the_week(self):
        week = saturday_on_or_before(timezone.localdate()) - datetime.timedelta(days=14)
        programme = make_programme(start=week, operating_days_per_week=2, weekly_days_cap_per_business=5)
        _, small = make_business("+970599310001", name="منشأة صغيرة")
        small.capacity = 1
        small.save(update_fields=["capacity"])
        _, plain = make_business("+970599310002", name="منشأة أخرى")
        self.assertEqual(services.add_business(programme, small, week).weekly_cap, 2)
        self.assertIsNone(services.add_business(programme, plain, week).weekly_cap)
        for i in range(6):
            worker = make_worker(f"+9705993101{i:02d}")
            for business in (small, plain):
                make_day(programme, business, worker, week + datetime.timedelta(days=i % 6), "VERIFIED_PAID", "WORKER_ACK")
        ledger = L.Ledger(programme)
        self.assertEqual(ledger.line(week, small.pk).verified_days, 2)  # its own cap: 1 × 2
        self.assertEqual(ledger.line(week, plain.pk).verified_days, 5)  # the programme-wide cap, as today
        self.assertEqual(ledger.line(week, small.pk).amount_due, 2 * programme.support_rate)
