"""Test data (is_test businesses and workers, e.g. the Google Play review accounts) is kept apart from real
users and left out of the pilot summary (accounts/test_data.py). The observer dashboard has its own test
in observers/tests."""
import datetime

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from jobs.models import JobApplication, JobListingStatus
from jobs.tests.test_jobs import make_business, make_job, make_worker
from observers.tests.test_observers import make_paid_task

AT = datetime.datetime(2026, 12, 2, 12, tzinfo=datetime.timezone.utc)


class TestDataSetUp(APITestCase):

    def setUp(self):
        _, self.real_biz = make_business("+970599016001")
        _, self.test_biz = make_business("+970599016002")
        BusinessProfile.objects.filter(pk=self.test_biz.pk).update(is_test=True)
        self.real_worker = make_worker("+970599016003", is_verified=True)
        self.test_worker = make_worker("+970599016004", is_verified=True)
        WorkerProfile.objects.filter(user=self.test_worker).update(is_test=True)
        self.test_worker = User.objects.get(pk=self.test_worker.pk)  # as a request loads it (no cached profile)
        self.real_job = make_job(self.real_biz, title="فرصة حقيقية", status=JobListingStatus.PUBLISHED)
        self.test_job = make_job(self.test_biz, title="فرصة للمراجعة", status=JobListingStatus.PUBLISHED)


class KeptApartTests(TestDataSetUp):

    def listed(self, worker):
        self.client.force_authenticate(user=worker)
        response = self.client.get(reverse("job-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        return {row["title"] for row in rows}

    def test_each_worker_sees_only_their_side(self):
        self.assertEqual(self.listed(self.real_worker), {"فرصة حقيقية"})
        self.assertEqual(self.listed(self.test_worker), {"فرصة للمراجعة"})

    def test_details_and_applying_across_sides_are_not_found(self):
        for worker, other_job in ((self.real_worker, self.test_job), (self.test_worker, self.real_job)):
            with self.subTest(worker=worker.phone):
                self.client.force_authenticate(user=worker)
                detail = self.client.get(reverse("job-detail", args=[other_job.pk]))
                self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
                apply = self.client.post(reverse("job-apply", args=[other_job.pk]), {}, format="json")
                self.assertEqual(apply.status_code, status.HTTP_404_NOT_FOUND)
        self.assertFalse(JobApplication.objects.exists())

    def test_the_test_worker_can_apply_to_the_test_job(self):
        self.client.force_authenticate(user=self.test_worker)
        response = self.client.post(reverse("job-apply", args=[self.test_job.pk]), {}, format="json")
        self.assertIn(response.status_code, (status.HTTP_200_OK, status.HTTP_201_CREATED), response.data)

    def test_admins_see_both(self):
        admin = make_worker("+970599016005")
        admin.role = Role.ADMIN
        admin.save(update_fields=["role"])
        self.client.force_authenticate(user=admin)
        rows = self.client.get(reverse("job-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual({row["title"] for row in rows}, {"فرصة حقيقية", "فرصة للمراجعة"})


class PilotSummaryTests(TestDataSetUp):

    def test_test_data_is_left_out(self):
        make_paid_task(self.real_job, self.real_worker, AT, AT, AT, acknowledged=AT)
        make_paid_task(self.test_job, self.test_worker, AT, AT, AT, acknowledged=AT)
        admin = make_worker("+970599016006")
        admin.role = Role.ADMIN
        admin.save(update_fields=["role"])
        self.client.force_authenticate(user=admin)
        data = self.client.get(reverse("admin-pilot-summary")).data
        self.assertEqual(data["verified_businesses"], 1)
        self.assertEqual(data["verified_workers"], 1)
        self.assertEqual(data["published_jobs"], 1)
        self.assertEqual(data["applications"], 1)
        self.assertEqual(data["completed_worker_days"], 1)
        self.assertEqual(data["payments_verified_paid"], 1)
        self.assertEqual(data["total_verified_paid_minor_units"], 5000)


class CreateReviewAccountsTests(APITestCase):

    def run_command(self, business="0599017001", worker="0599017002"):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command("create_review_accounts", business_phone=business, worker_phone=worker, stdout=out)
        return out.getvalue()

    def test_creates_verified_test_accounts_and_a_test_opportunity(self):
        from jobs.models import JobListing
        output = self.run_command()
        business = User.objects.get(phone="+970599017001")
        worker = User.objects.get(phone="+970599017002")
        self.assertTrue(business.is_verified and worker.is_verified)
        self.assertTrue(business.business_profile.is_test)
        self.assertEqual(business.business_profile.legal_name, "مراجعة Google – منشأة")
        self.assertTrue(worker.worker_profile.is_test)
        self.assertEqual(worker.worker_profile.full_name, "مراجعة Google – عامل")
        job = JobListing.objects.get(business=business.business_profile)
        self.assertEqual(job.status, JobListingStatus.PUBLISHED)
        # The printed passwords work and are stored hashed only.
        passwords = [line.split("password ")[1] for line in output.splitlines() if "password " in line]
        self.assertEqual(len(passwords), 2)
        self.assertTrue(business.check_password(passwords[0]) and worker.check_password(passwords[1]))
        self.assertNotIn(passwords[0], business.password)
        # The review worker sees the review opportunity; it is not in the pilot summary.
        self.client.force_authenticate(user=worker)
        rows = self.client.get(reverse("job-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual([row["id"] for row in rows], [str(job.pk)])

    def test_refuses_when_a_phone_is_taken(self):
        from django.core.management.base import CommandError
        make_worker("+970599017002")
        with self.assertRaises(CommandError):
            self.run_command()
        self.assertFalse(User.objects.filter(phone="+970599017001").exists())


class ReviewNumbersTests(APITestCase):
    """The owner's chosen review numbers pass the phone validator at registration and sign-in."""

    def test_0590000001_and_0590000002_register_and_sign_in(self):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command("create_review_accounts", business_phone="0590000001", worker_phone="0590000002", stdout=out)
        passwords = [line.split("password ")[1] for line in out.getvalue().splitlines() if "password " in line]
        for phone, password in zip(("0590000001", "0590000002"), passwords):
            with self.subTest(phone=phone):
                response = self.client.post(reverse("auth-login"), {"phone": phone, "password": password})
                self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        # The same numbers also pass registration's validation (here: already taken, not invalid).
        response = self.client.post(reverse("auth-register"), {
            "phone": "0590000002", "password": "StrongPass123!", "role": Role.WORKER,
            "full_name": "x", "consent_version": 2})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("مسجّل مسبقاً", str(response.data))
        fresh = self.client.post(reverse("auth-register"), {
            "phone": "0590000003", "password": "StrongPass123!", "role": Role.WORKER,
            "full_name": "x", "consent_version": 2})
        self.assertEqual(fresh.status_code, status.HTTP_201_CREATED, fresh.data)


class ChangeReviewPhoneTests(APITestCase):

    def test_changes_only_review_accounts(self):
        from io import StringIO
        from django.core.management import call_command
        from django.core.management.base import CommandError
        call_command("create_review_accounts", business_phone="0590000001", worker_phone="0590000002", stdout=StringIO())
        call_command("change_review_phone", old="0590000001", new="0590000011", stdout=StringIO())
        business = User.objects.get(phone="+970590000011")
        self.assertEqual(business.business_profile.contact_phone, "+970590000011")
        self.assertFalse(User.objects.filter(phone="+970590000001").exists())
        real = make_worker("+970599018001")
        for old, new in (("0599018001", "0590000012"),   # a real account
                         ("0590000002", "0599018001"),   # the new number is taken
                         ("0590000099", "0590000013")):  # nobody has it
            with self.subTest(old=old):
                with self.assertRaises(CommandError):
                    call_command("change_review_phone", old=old, new=new, stdout=StringIO())
        real.refresh_from_db()
        self.assertEqual(real.phone, "+970599018001")
