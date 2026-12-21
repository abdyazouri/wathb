"""Part 2: the programme data model. Phone fingerprints, the worker list, one programme at a time per
business, web-only institution accounts."""
import datetime

from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Role, User
from audit.models import AuditEvent
from programmes import services
from programmes.models import EligibleWorker, MemberRole, ProgrammeBusiness
from programmes.tests.helpers import HASH_KEY, make_business, make_member, make_programme, make_worker

CSV = "phone,ref\n0599100001,R-1\n0599100002,R-2\n0599100002,R-2b\nnot-a-number,R-3\n0599100003,R-4\n"


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class WorkerListTests(TestCase):

    def setUp(self):
        self.programme = make_programme()
        self.registered = make_worker("+970599100001")

    def test_import_matches_registered_and_keeps_only_a_fingerprint(self):
        result = services.import_workers(self.programme, CSV)
        self.assertEqual(result.summary, {"matched": 1, "not_registered_yet": 2, "already_listed": 1,
                                          "invalid_rows": [5], "cleaned": 0})
        rows = list(EligibleWorker.objects.filter(programme=self.programme))
        self.assertEqual(len(rows), 3)
        self.assertEqual({r.reference for r in rows}, {"R-1", "R-2", "R-4"})
        self.assertEqual([r.worker for r in rows if r.worker], [self.registered])
        for r in rows:
            self.assertEqual(len(r.phone_hash), 64)
            self.assertNotIn("0599100", r.phone_hash)
        self.assertEqual(len({r.pseudonym for r in rows}), 3)
        event = AuditEvent.objects.get(action="eligible_workers_imported")
        self.assertNotIn("0599100", str(event.details))

    def test_a_listed_number_is_linked_when_the_worker_registers(self):
        services.import_workers(self.programme, CSV)
        newcomer = make_worker("+970599100002")
        eligible = EligibleWorker.objects.get(programme=self.programme, reference="R-2")
        self.assertEqual(eligible.worker, newcomer)
        self.assertIsNotNone(eligible.matched_at)
        self.assertTrue(AuditEvent.objects.filter(action="eligible_worker_matched").exists())

    def test_fingerprint_is_keyed_and_normalised(self):
        self.assertEqual(services.phone_hash("0599100001"), services.phone_hash("+970599100001"))
        with override_settings(ELIGIBILITY_HASH_KEY="other"):
            other = services.phone_hash("0599100001")
        self.assertNotEqual(other, services.phone_hash("0599100001"))

    @override_settings(ELIGIBILITY_HASH_KEY="")
    def test_no_key_no_import(self):
        with self.assertRaises(ImproperlyConfigured):
            services.import_workers(self.programme, CSV)
        self.assertFalse(EligibleWorker.objects.exists())

    def test_csv_needs_a_phone_column(self):
        with self.assertRaises(ValueError):
            services.import_workers(self.programme, "mobile,ref\n0599100001,R\n")


class BusinessMembershipTests(TestCase):

    def setUp(self):
        self.programme = make_programme()
        _, self.business = make_business("+970599100101")

    def test_one_programme_at_a_time(self):
        services.add_business(self.programme, self.business, self.programme.start_date)
        other = make_programme(start=self.programme.start_date + datetime.timedelta(days=7))
        with self.assertRaises(ValueError):
            services.add_business(other, self.business, other.start_date)
        # After the first programme ends, the business can join another.
        later = make_programme(start=self.programme.end_date + datetime.timedelta(days=1))
        services.add_business(later, self.business, later.start_date)
        self.assertEqual(ProgrammeBusiness.objects.filter(business=self.business).count(), 2)

    def test_left_business_can_join_another(self):
        m = services.add_business(self.programme, self.business, self.programme.start_date)
        m.left_on = self.programme.start_date + datetime.timedelta(days=3)
        m.save()
        other = make_programme(start=self.programme.start_date + datetime.timedelta(days=7))
        services.add_business(other, self.business, other.start_date)

    def test_only_verified_businesses(self):
        _, pending = make_business("+970599100102", approved=False)
        with self.assertRaises(ValueError):
            services.add_business(self.programme, pending)

    def test_programme_for_a_work_date(self):
        services.add_business(self.programme, self.business, self.programme.start_date)
        self.assertEqual(services.programme_for(self.business, self.programme.start_date), self.programme)
        self.assertIsNone(services.programme_for(self.business, self.programme.end_date + datetime.timedelta(days=1)))
        self.assertIsNone(services.programme_for(self.business, self.programme.start_date - datetime.timedelta(days=1)))

    def test_programme_end_after_start(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_programme(end_date=timezone.localdate() - datetime.timedelta(days=400))


class InstitutionAccountTests(APITestCase):

    def test_member_has_no_password_and_no_phone_until_the_link(self):
        programme = make_programme()
        member, link = services.create_member(institution=programme.institution, name="سارة",
                                              email="Finance@Example.org", role=MemberRole.FINANCE)
        self.assertEqual(member.user.role, Role.INSTITUTION)
        self.assertEqual(member.user.email, "finance@example.org")
        self.assertFalse(member.user.has_usable_password())
        self.assertTrue(member.user.phone.startswith("org-"))
        self.assertIn("/org/set-password/", link)
        self.assertNotIn(link, str(list(AuditEvent.objects.values_list("details", flat=True))))

    def test_members_cannot_use_the_apps_or_the_api(self):
        member = make_member(make_programme())
        r = self.client.post(reverse("auth-login"), {"phone": member.user.phone, "password": "Strong-Pass-2026!"})
        self.assertIn(r.status_code, (400, 401))
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(member.user).access_token
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.assertEqual(self.client.get(reverse("notification-list")).status_code, 403)
