"""The flags the apps read strictly (a missing one is an error, never a default that skips a step): the server always
sends each, with its JSON type. iPhone and Android decode them as required.
- consent_required, must_change_password, phone_verified: on auth/me, for every role;
- needs_wallet: on wages/<id>/payment/;
- blocked: on a report's answer and on the admin's report list;
- provider, wallet, uses_registered_phone: on the worker's wage wallet;
- min_supported_version_code, ios_min_supported_build, phone_verification_required: on app/config.
"""

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import Role, User, WorkerProfile
from assignments.models import Assignment, AssignmentStatus
from jobs.models import ApplicationStatus, JobApplication
from jobs.tests.test_c5_cancel import make_business, make_job
from wages.models import WageObligation, WageObligationStatus

PASSWORD = "Flags-Pass-2026"


class RequiredFlagsContractTests(APITestCase):
    def setUp(self):
        self.biz_user, self.bp = make_business("+970599750001")
        self.biz_user.set_password(PASSWORD)
        self.biz_user.save()
        self.worker = User.objects.create_user("+970599750002", PASSWORD, role=Role.WORKER, is_verified=True)
        WorkerProfile.objects.create(user=self.worker, full_name="عامل")
        self.admin = User.objects.create_user("+970599750003", PASSWORD, role=Role.ADMIN, is_verified=True)

    def has(self, data, key, kind, where):
        self.assertIn(key, data, f"{where}: {key} missing")
        value = data[key]
        if kind is int:
            self.assertTrue(isinstance(value, int) and not isinstance(value, bool), f"{where}: {key}={value!r}")
        else:
            self.assertIsInstance(value, kind, f"{where}: {key}={value!r}")

    def as_user(self, user):
        api = APIClient()
        api.force_authenticate(user)
        return api

    def test_the_users_flags(self):
        for user in (self.worker, self.biz_user, self.admin):
            me = self.as_user(user).get("/api/v1/auth/me/").json()
            for key in ("consent_required", "must_change_password", "phone_verified"):
                self.has(me, key, bool, f"auth/me ({user.role})")

    def test_needs_wallet_on_the_payment_screen(self):
        job = make_job(self.bp)
        app = JobApplication.objects.create(job=job, worker=self.worker, status=ApplicationStatus.ACCEPTED)
        task = Assignment.objects.create(job=job, worker=self.worker, application=app,
                                         terms_snapshot=job.material_terms_snapshot(),
                                         status=AssignmentStatus.COMPLETED, accepted_at=timezone.now())
        wage = WageObligation.objects.create(assignment=task, amount=5000, currency="ILS",
                                             due_date=timezone.localdate(), status=WageObligationStatus.DUE)
        info = self.as_user(self.biz_user).get(f"/api/v1/wages/{wage.pk}/payment/").json()
        self.has(info, "needs_wallet", bool, "wages/<id>/payment/")

    def test_blocked_on_reports(self):
        job = make_job(self.bp)
        r = self.as_user(self.worker).post("/api/v1/moderation/reports/",
                                           {"job": str(job.pk), "reason": "OTHER", "note": "اختبار"}, format="json")
        self.assertIn(r.status_code, (200, 201), r.json())
        self.has(r.json(), "blocked", bool, "moderation/reports/")
        rows = self.as_user(self.admin).get("/api/v1/admin/reports/").json()
        rows = rows.get("results", rows) if isinstance(rows, dict) else rows
        self.assertTrue(rows)
        self.has(rows[0], "blocked", bool, "admin/reports/")

    def test_the_wage_wallet(self):
        data = self.as_user(self.worker).get("/api/v1/workers/wage-wallet/").json()
        self.has(data, "provider", str, "workers/wage-wallet/")
        self.has(data, "wallet", str, "workers/wage-wallet/")
        self.has(data, "uses_registered_phone", bool, "workers/wage-wallet/")

    def test_app_config(self):
        data = self.client.get("/api/v1/app/config/").json()
        self.has(data, "min_supported_version_code", int, "app/config")
        self.has(data, "ios_min_supported_build", int, "app/config")
        self.has(data, "phone_verification_required", bool, "app/config")


