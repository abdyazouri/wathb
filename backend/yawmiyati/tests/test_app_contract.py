"""The current mobile releases against this server: the same endpoints and request bodies as the Android release
(1.2.0, versionCode 7) and the iOS release (com.wathb.app 1.0.1), read from their sources on main, signed in with
real JWTs. Every response field an app requires (non-optional in iOS, used non-null in Android) must be present and
non-null, with the JSON type the app decodes."""
import datetime

from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from notifications.models import Notification, NotificationType

PASSWORD = "Contract-Pass-2026"
PAGE = ("count", "next", "previous", "results")
USER = {"id": str, "phone": str, "role": str, "is_verified": bool, "date_joined": str}
JOB_ANDROID = {"id": str, "title": str, "description": str, "business_name": str, "business_verification_status": str,
               "location_city": str, "location_address": str, "work_date": str, "start_time": str, "end_time": str,
               "num_workers_needed": int, "required_skills": str, "wage_amount": int, "wage_currency": str,
               "wage_basis": str, "wage_display": str, "payment_method": str, "attendance_requirements": str,
               "cancellation_policy": str, "additional_conditions": str, "status": str, "is_funded": bool,
               "version": int, "created_at": str}
APPLICATION = {"id": str, "job": str, "job_title": str, "status": str, "cover_note": str, "applied_at": str}
ASSIGNMENT = {"id": str, "job": str, "job_title": str, "worker_phone": str, "business_name": str, "status": str,
              "cancellation_reason": str}
COMPLETION = {"id": str, "assignment": str, "submitted_by_phone": str, "submitted_at": str, "notes": str,
              "status": str}
DECLARATION = {"id": str, "wage_obligation": str, "declared_amount": int, "currency": str, "payment_date": str,
               "payment_method": str, "transaction_reference": str, "declared_by_phone": str, "declared_at": str,
               "status": str, "review_notes": str}
WAGE = {"id": str, "assignment": str, "worker_phone": str, "job_title": str, "amount": int, "currency": str,
        "amount_display": str, "due_date": str, "status": str, "created_at": str, "declarations": list}
NOTIFICATION = {"id": str, "title": str, "body": str, "is_read": bool, "created_at": str, "notification_type": str}


class AppContractTests(APITestCase):
    def setUp(self):
        self.business_user = User.objects.create_user("+970599880001", PASSWORD, role=Role.BUSINESS, is_verified=True)
        BusinessProfile.objects.create(user=self.business_user, legal_name="منشأة العقد", contact_name="م",
                                       contact_phone="+970599880001", location_city="غزة",
                                       verification_status="APPROVED")
        self.worker_user = User.objects.create_user("+970599880002", PASSWORD, role=Role.WORKER, is_verified=True)
        WorkerProfile.objects.create(user=self.worker_user, full_name="عامل العقد", location_city="غزة")

    # ── helpers ──
    def fields(self, data, spec, where):
        for name, kind in spec.items():
            self.assertIn(name, data, f"{where}: {name} missing")
            self.assertIsNotNone(data[name], f"{where}: {name} is null")
            if kind is int:
                self.assertTrue(isinstance(data[name], int) and not isinstance(data[name], bool), f"{where}: {name}")
            else:
                self.assertIsInstance(data[name], kind, f"{where}: {name}")

    def page(self, data, where):
        for key in PAGE:
            self.assertIn(key, data, f"{where}: {key}")
        self.assertIsInstance(data["results"], list)
        return data["results"]

    def sign_in(self, phone):
        r = self.client.post("/api/v1/auth/login/", {"phone": phone, "password": PASSWORD}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data["access"] and r.data["refresh"])
        api = APIClient()
        api.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}", HTTP_ACCEPT_LANGUAGE="ar")
        me = self.ok(api.get("/api/v1/auth/me/"))
        self.fields(me, USER, "auth/me")
        self.assertIn(me.get("must_change_password"), (False, None))
        self.assertIn(me.get("consent_required"), (False, None))
        return api, r.data["refresh"]

    def ok(self, response, code=200):
        """The JSON the app receives (not the serializer's Python values)."""
        self.assertEqual(response.status_code, code, getattr(response, "data", response))
        return response.json() if response.content else {}

    # ── flows ──
    def test_sign_in_and_token_refresh(self):
        _, refresh = self.sign_in("0599880002")  # local format, as typed
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.data["access"])
        self.assertTrue(r.data["refresh"])  # rotation: both apps store the new one
        stale = self.client.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json")
        self.assertIn(stale.status_code, (400, 401))  # the only codes that sign an app out
        self.client.post("/api/v1/auth/logout/", {"refresh": r.data["refresh"], "device_token": ""}, format="json")

    def cycle(self, job_body, cover_note_body, declare_body, acknowledge_body, completion_body):
        business, _ = self.sign_in("0599880001")
        worker, _ = self.sign_in("0599880002")
        job = self.ok(business.post("/api/v1/jobs/", job_body, format="json"), 201)
        self.fields(job, JOB_ANDROID, "jobs create")
        self.ok(business.post(f"/api/v1/jobs/{job['id']}/submit/"))
        published = self.ok(business.post(f"/api/v1/jobs/{job['id']}/publish/"))
        self.assertEqual(published["status"], "PUBLISHED")
        listed = self.page(self.ok(worker.get("/api/v1/jobs/", {"page": 1})), "jobs list")
        self.assertIn(job["id"], [row["id"] for row in listed])
        for row in listed:
            self.fields(row, JOB_ANDROID, "jobs list row")
        self.fields(self.ok(worker.get(f"/api/v1/jobs/{job['id']}/")), JOB_ANDROID, "job detail")
        application = self.ok(worker.post(f"/api/v1/jobs/{job['id']}/apply/", cover_note_body, format="json"), 201)
        self.fields(application, APPLICATION, "apply")
        rows = self.page(self.ok(business.get(f"/api/v1/jobs/{job['id']}/applications/")), "applications")
        self.assertEqual(len(rows), 1)
        offered = self.ok(business.patch(f"/api/v1/jobs/{job['id']}/applications/{application['id']}/",
                                         {"action": "offer"}, format="json"))
        assignment_id = offered["assignment_id"]
        self.assertTrue(assignment_id)
        assignment = self.ok(worker.post(f"/api/v1/assignments/{assignment_id}/accept/"))
        self.fields(assignment, ASSIGNMENT, "accept")
        self.page(self.ok(worker.get("/api/v1/assignments/")), "assignments")
        completion = self.ok(worker.post(f"/api/v1/assignments/{assignment_id}/completion/", completion_body,
                                         format="json"), 201)
        self.fields(completion, COMPLETION, "completion")
        self.ok(business.patch(f"/api/v1/assignments/{assignment_id}/completion/confirm/"))
        wages = self.page(self.ok(business.get("/api/v1/wages/")), "wages (business)")
        wage = next(w for w in wages if w["assignment"] == assignment_id)
        self.fields(wage, WAGE, "wage")
        self.assertIn(wage["status"], ("PENDING", "DUE"))  # the business pay action shows
        declaration = self.ok(business.post(f"/api/v1/wages/{wage['id']}/declare-payment/", declare_body,
                                            format="json"), 201)
        self.fields(declaration, DECLARATION, "declare-payment")
        wage = next(w for w in self.page(self.ok(worker.get("/api/v1/wages/")), "wages (worker)") if w["id"] == wage["id"])
        self.assertEqual(wage["status"], "AWAITING_ACK")  # the worker's confirm button shows
        acknowledged = self.ok(worker.post(f"/api/v1/wages/{wage['id']}/acknowledge/", acknowledge_body, format="json"))
        self.fields(acknowledged, WAGE, "acknowledge")
        self.assertEqual(acknowledged["status"], "VERIFIED_PAID")
        for who in (worker, business):
            for n in self.page(self.ok(who.get("/api/v1/notifications/")), "notifications"):
                self.fields(n, NOTIFICATION, "notification")

    def test_android_release_cycle(self):
        today = timezone.localdate().isoformat()
        self.cycle(
            {"title": "ترتيب مخزن", "description": "فرصة عمل", "location_address": "مدينة غزة", "location_city": "غزة",
             "work_date": today, "start_time": "08:00", "end_time": "14:00", "num_workers_needed": 1,
             "wage_amount": 5000, "wage_currency": "ILS", "wage_basis": "PER_DAY", "required_skills": "",
             "attendance_requirements": "", "cancellation_policy": "", "additional_conditions": "", "is_funded": False},
            {"cover_note": ""}, {"transaction_reference": "JP-7"}, {}, {"notes": ""})  # the app asks for the number

    def test_ios_release_cycle(self):
        today = timezone.localdate().isoformat()
        self.cycle(  # iOS leaves out the optional texts and is_funded
            {"title": "ترتيب مخزن", "description": "فرصة عمل", "location_address": "مدينة غزة", "location_city": "غزة",
             "work_date": today, "start_time": "08:00", "end_time": "14:00", "num_workers_needed": 1,
             "wage_amount": 5000, "wage_currency": "ILS", "wage_basis": "PER_DAY"},
            {"cover_note": "جاهز"}, {"transaction_reference": "JP-1"}, {"password": PASSWORD}, {"notes": ""})

    def test_new_notification_types_read_like_the_old_ones(self):
        worker, _ = self.sign_in("0599880002")
        for kind in (NotificationType.FUND_WEEK_ACTIVATED, NotificationType.DAILY_SUPPORT_PAID,
                     NotificationType.WORKER_ABSENCE, NotificationType.SUPPORTED_OPPORTUNITIES,
                     NotificationType.SUPPORT_PAYMENT_RECORDED):
            Notification.objects.create(recipient=self.worker_user, notification_type=kind, title="ت", body="ب",
                                        related_model="Programme", related_id="1")
        rows = self.page(self.ok(worker.get("/api/v1/notifications/")), "notifications")
        self.assertEqual(len(rows), 5)
        for n in rows:
            self.fields(n, NOTIFICATION, "new notification")
        self.ok(worker.post("/api/v1/notifications/read-all/", {}, format="json"))

    def test_app_config(self):
        data = self.ok(self.client.get("/api/v1/app/config/"))
        for key, kind in (("min_supported_version_code", int), ("latest_version_code", int), ("support_whatsapp", str)):
            self.assertIsInstance(data[key], kind)
        self.assertNotIn("demo_mode", data)
