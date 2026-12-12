"""«محفظة استلام الأجر»: behind WAGE_WALLET_CHOICE_ENABLED; an SMS code to the registered number (the password only
when codes are off or for a test account, never after a failed send); audited with the last 4 digits and told to the
worker; frozen on the assignment at acceptance, so the business pays the frozen wallet at its provider; older rows
stay Jawwal Pay on the registered phone; the admin can change one assignment's wallet before the wage is declared."""
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Role, WorkerProfile
from assignments.models import Assignment, AssignmentStatus
from audit.models import AuditEvent
from jobs.models import ApplicationStatus, JobApplication, JobListing
from notifications.models import Notification, NotificationType
from sms.models import CodePurpose, PhoneCode
from sms.tests.test_codes import CodeBase
from wages.models import PaymentDeclaration, WageObligationStatus
from wages.tests.test_wages import make_business, make_job_and_assignment, make_obligation, make_user, make_worker

ON = override_settings(WAGE_WALLET_CHOICE_ENABLED=True)
PALPAY = "+970569123987"
URL = "/api/v1/workers/wage-wallet/"


class WalletBase(CodeBase):
    """SMS codes on (sms.tests.test_codes.CodeBase: HotSMS faked, the send synchronous)."""

    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599061001")
        self.api = APIClient()
        self.api.force_authenticate(self.worker)

    def send_code(self):
        return self.api.post(URL + "send-code/", {}, format="json")

    def change(self, **body):
        with self.captureOnCommitCallbacks(execute=True):
            return self.api.post(URL, body, format="json")


class AppConfigTests(TestCase):
    def test_the_flag_in_app_config(self):
        self.assertIs(self.client.get("/api/v1/app/config/").data["wage_wallet_choice_enabled"], False)
        with ON:
            self.assertIs(self.client.get("/api/v1/app/config/").data["wage_wallet_choice_enabled"], True)


class FlagOffTests(WalletBase):
    def test_off_hides_and_refuses(self):
        self.assertFalse(self.api.get(URL).data["enabled"])
        self.assertEqual(self.send_code().status_code, 403)
        r = self.change(provider="PALPAY", wallet=PALPAY, code="000000", current_password="P@ss1234")
        self.assertEqual((r.status_code, r.data["error"]), (403, "disabled"))
        self.assertEqual(WorkerProfile.objects.get(user=self.worker).wage_wallet_provider, "JAWWAL_PAY")
        self.assertFalse(PhoneCode.objects.exists())

    def test_the_default_is_jawwal_pay_on_the_registered_phone(self):
        data = self.api.get(URL).data
        self.assertEqual((data["provider"], data["provider_name"], data["wallet"], data["uses_registered_phone"]),
                         ("JAWWAL_PAY", "Jawwal Pay", self.worker.phone, True))
        self.assertEqual([p["value"] for p in data["providers"]], ["JAWWAL_PAY", "PALPAY", "BANK_OF_PALESTINE"])


@ON
class SmsCodeTests(WalletBase):
    def test_a_code_to_the_registered_number_changes_the_wallet(self):
        self.assertEqual(self.api.get(URL).data["verification"], "sms")
        self.assertEqual(self.send_code().status_code, 200)
        row = PhoneCode.objects.get()
        self.assertEqual((row.phone, row.purpose, row.user), (self.worker.phone, CodePurpose.WAGE_WALLET, self.worker))
        text = self.fake.calls[-1]["json"]["message"]
        self.assertTrue(text.startswith("رمز تغيير محفظة أجرك في تطبيق وثب: "))
        self.assertLessEqual(len(text), 70)
        r = self.change(provider="PALPAY", wallet="0569123987", code=self.last_code())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["provider"], r.data["wallet"], r.data["uses_registered_phone"]),
                         ("PALPAY", PALPAY, False))
        profile = WorkerProfile.objects.get(user=self.worker)
        self.assertEqual((profile.wage_wallet_provider, profile.wage_wallet), ("PALPAY", PALPAY))
        event = AuditEvent.objects.get(action="wage_wallet_changed")
        self.assertEqual(event.details, {"provider_before": "JAWWAL_PAY", "wallet_last4_before": "1001",
                                         "provider": "PALPAY", "wallet_last4": "3987", "confirmed_by": "sms"})
        self.assertNotIn("569123987", str(event.details))
        note = Notification.objects.get(recipient=self.worker, notification_type=NotificationType.WAGE_WALLET_CHANGED)
        self.assertIn("PalPay", note.body)
        self.assertIn("٣٩٨٧", note.body)
        self.assertNotIn("0569123987", note.body)

    def test_a_wrong_code_or_none_changes_nothing(self):
        self.send_code()
        r = self.change(provider="PALPAY", wallet=PALPAY, code="000000")
        self.assertEqual((r.status_code, r.data["error"]), (400, "wrong"))
        r = self.change(provider="PALPAY", wallet=PALPAY, current_password="P@ss1234")  # no fallback to the password
        self.assertEqual(r.status_code, 400)
        self.assertEqual(WorkerProfile.objects.get(user=self.worker).wage_wallet, "")
        self.assertFalse(AuditEvent.objects.filter(action="wage_wallet_changed").exists())

    def test_a_failed_send_does_not_fall_back_to_the_password(self):
        from sms.tests.test_outbox import refused
        self.fake.answers["POST /messages/send"] = [refused()]
        self.assertEqual(self.send_code().status_code, 502)
        self.assertEqual(self.api.get(URL).data["verification"], "sms")
        r = self.change(provider="PALPAY", wallet=PALPAY, current_password="P@ss1234")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(WorkerProfile.objects.get(user=self.worker).wage_wallet, "")

    def test_the_same_limits_as_every_code(self):
        self.assertEqual(self.send_code().status_code, 200)
        r = self.send_code()
        self.assertEqual((r.status_code, r.data["error"]), (429, "cooldown"))

    def test_bad_values(self):
        self.send_code()
        code = self.last_code()
        self.assertEqual(self.change(provider="CASH", wallet=PALPAY, code=code).data["error"], "provider")
        self.assertEqual(self.change(provider="PALPAY", wallet="12345", code=code).data["error"], "wallet")
        self.assertEqual(self.change(provider="PALPAY", wallet="+15551234567", code=code).data["error"], "wallet")

    def test_back_to_the_registered_phone(self):
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet=PALPAY, wage_wallet_provider="PALPAY")
        self.send_code()
        r = self.change(provider="BANK_OF_PALESTINE", wallet="", code=self.last_code())
        self.assertEqual((r.data["wallet"], r.data["uses_registered_phone"], r.data["provider_name"]),
                         (self.worker.phone, True, "بنك فلسطين"))
        self.assertEqual(WorkerProfile.objects.get(user=self.worker).wage_wallet, "")

    def test_only_workers(self):
        user, _ = make_business("+970599061099")
        self.api.force_authenticate(user)
        self.assertEqual(self.api.get(URL).status_code, 403)


@ON
@override_settings(SMS_OTP_ENABLED=False)
class PasswordTests(WalletBase):
    def test_the_password_only_when_codes_are_off(self):
        self.assertEqual(self.api.get(URL).data["verification"], "password")
        self.assertEqual(self.send_code().status_code, 503)
        r = self.change(provider="PALPAY", wallet=PALPAY, current_password="wrong")
        self.assertEqual((r.status_code, r.data["error"]), (400, "current_password"))
        r = self.change(provider="PALPAY", wallet=PALPAY, current_password="P@ss1234")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(AuditEvent.objects.get(action="wage_wallet_changed").details["confirmed_by"], "password")


@ON
class TestAccountTests(WalletBase):
    def test_a_test_account_never_gets_an_sms(self):
        self.worker.worker_profile.is_test = True
        self.worker.worker_profile.save(update_fields=["is_test"])
        self.assertEqual(self.api.get(URL).data["verification"], "password")
        r = self.send_code()
        self.assertEqual((r.status_code, r.data["error"]), (400, "test_account"))
        self.assertEqual(self.change(provider="PALPAY", wallet=PALPAY, current_password="P@ss1234").status_code, 200)
        self.assertFalse(PhoneCode.objects.exists())


class AcceptanceBase(WalletBase):
    def setUp(self):
        super().setUp()
        self.biz_user, self.biz = make_business("+970599061002")
        self.biz.jawwal_pay_wallet = "+970599061009"
        self.biz.save(update_fields=["jawwal_pay_wallet"])
        self.job, self.done = make_job_and_assignment(self.biz, self.worker, wage_amount=8000)

    def offer(self):
        job = JobListing.objects.get(pk=self.job.pk)
        job.pk = None
        job.save()
        application = JobApplication.objects.create(job=job, worker=self.worker, status=ApplicationStatus.OFFERED)
        return Assignment.objects.create(job=job, worker=self.worker, application=application, terms_snapshot={},
                                         status=AssignmentStatus.OFFERED)

    def accept(self, assignment):
        r = self.api.post(f"/api/v1/assignments/{assignment.pk}/accept/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return Assignment.objects.get(pk=assignment.pk)

    def pay_info(self, assignment):
        wage = make_obligation(assignment, wage_amount=8000, obligation_status=WageObligationStatus.DUE)
        business = APIClient()
        business.force_authenticate(self.biz_user)
        return wage, business, business.get(reverse("wage-payment", args=[wage.pk])).data


@ON
class FrozenAtAcceptanceTests(AcceptanceBase):
    def test_the_business_pays_the_wallet_frozen_at_acceptance(self):
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet=PALPAY, wage_wallet_provider="PALPAY")
        assignment = self.accept(self.offer())
        self.assertEqual((assignment.payee_wallet, assignment.payee_wallet_provider), (PALPAY, "PALPAY"))
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet="", wage_wallet_provider="JAWWAL_PAY")
        wage, business, info = self.pay_info(assignment)
        self.assertEqual((info["worker_wallet"], info["worker_wallet_provider"], info["worker_wallet_provider_name"]),
                         (PALPAY, "PALPAY", "PalPay"))
        self.assertEqual(info["mode"], "manual")
        r = business.post(reverse("wage-declare-payment", args=[wage.pk]), {"transaction_reference": "PP-1"},
                          format="json")
        self.assertEqual(r.status_code, 201, r.data)
        declaration = PaymentDeclaration.objects.get(wage_obligation=wage)
        self.assertEqual((declaration.payment_method, declaration.payee_wallet), ("PALPAY", PALPAY))

    @override_settings(JAWWAL_PAY_AUTOMATIC=True, PAYMENT_PROVIDER="fake")
    def test_automatic_transfers_only_for_jawwal_pay(self):
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet=PALPAY, wage_wallet_provider="PALPAY")
        wage, business, info = self.pay_info(self.accept(self.offer()))
        self.assertEqual(info["mode"], "manual")
        r = business.post(reverse("wage-payment-initiate", args=[wage.pk]), {}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("تطبيق PalPay", r.data["detail"])
        _, _, jawwal = self.pay_info(self.done)  # an older row: Jawwal Pay, so automatic
        self.assertEqual(jawwal["mode"], "automatic")

    def test_an_older_assignment_stays_jawwal_pay_on_the_registered_phone(self):
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet=PALPAY, wage_wallet_provider="PALPAY")
        self.assertEqual((self.done.payee_wallet, self.done.payee_wallet_provider), ("", ""))
        _, _, info = self.pay_info(self.done)
        self.assertEqual((info["worker_wallet"], info["worker_wallet_provider"], info["worker_wallet_provider_name"]),
                         (self.worker.phone, "JAWWAL_PAY", "Jawwal Pay"))


@ON
class AdminPayeeWalletTests(AcceptanceBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user("+970599061090", Role.ADMIN, is_verified=True)

    def admin_change(self, assignment, **body):
        api = APIClient()
        api.force_authenticate(self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            return api.post(f"/api/v1/admin/assignments/{assignment.pk}/payee-wallet/", body, format="json")

    def test_the_admin_changes_one_assignment_before_the_wage_is_declared(self):
        wage = make_obligation(self.done, wage_amount=8000, obligation_status=WageObligationStatus.DUE)
        self.assertEqual(self.admin_change(self.done, provider="PALPAY", wallet=PALPAY).data["error"], "note")
        r = self.admin_change(self.done, provider="PALPAY", wallet="0569123987", note="اتصل العامل: محفظة جوال معطّلة")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Assignment.objects.get(pk=self.done.pk).payee_wallet, PALPAY)
        event = AuditEvent.objects.get(action="payee_wallet_changed_by_admin")
        self.assertEqual((event.details["wallet_last4_before"], event.details["wallet_last4"]), ("1001", "3987"))
        self.assertNotIn("569123987", str(event.details))
        note = Notification.objects.get(recipient=self.biz_user, notification_type="PAYEE_WALLET_CHANGED")
        self.assertIn("PalPay", note.body)
        wage.status = WageObligationStatus.AWAITING_ACK
        wage.save(update_fields=["status"])
        r = self.admin_change(self.done, provider="JAWWAL_PAY", wallet="0599061001", note="x")
        self.assertEqual(r.status_code, 409)

    @override_settings(WAGE_WALLET_CHOICE_ENABLED=False)
    def test_only_the_number_while_the_choice_is_off(self):
        r = self.admin_change(self.done, provider="PALPAY", wallet=PALPAY, note="x")
        self.assertEqual((r.status_code, r.data["error"]), (400, "provider"))
        self.assertEqual(self.admin_change(self.done, provider="JAWWAL_PAY", wallet=PALPAY, note="x").status_code, 200)



@ON
class AdminWorkerAssignmentsTests(AcceptanceBase):
    """The same day: the admin finds the worker who calls and changes the wallet on one of his assignments."""

    def setUp(self):
        super().setUp()
        self.admin = make_user("+970599061091", Role.ADMIN, is_verified=True)
        self.admin_api = APIClient()
        self.admin_api.force_authenticate(self.admin)
        self.url = f"/api/v1/admin/workers/{self.worker.worker_profile.pk}/payable-assignments/"

    def test_accepted_assignments_not_declared_paid(self):
        WorkerProfile.objects.filter(user=self.worker).update(wage_wallet=PALPAY, wage_wallet_provider="PALPAY")
        today = self.accept(self.offer())  # accepted today, no wage yet
        paid = self.accept(self.offer())
        make_obligation(paid, obligation_status=WageObligationStatus.AWAITING_ACK)  # declared: not listed
        due = make_obligation(self.done, obligation_status=WageObligationStatus.DUE)
        r = self.admin_api.get(self.url)
        self.assertEqual(r.status_code, 200)
        listed = {row["assignment"]: row for row in r.data}
        self.assertEqual(set(listed), {str(today.pk), str(self.done.pk)})
        self.assertEqual((listed[str(today.pk)]["worker_wallet_provider_name"], listed[str(today.pk)]["wage_status"]),
                         ("PalPay", None))
        self.assertEqual(listed[str(self.done.pk)]["wage_status"], due.status)
        r = self.admin_api.post(f"/api/v1/admin/assignments/{today.pk}/payee-wallet/",
                          {"provider": "JAWWAL_PAY", "wallet": "0599061001", "note": "اتصل العامل"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual({row["assignment"]: row for row in self.admin_api.get(self.url).data}[str(today.pk)]
                         ["worker_wallet_provider"], "JAWWAL_PAY")

    def test_admins_only(self):
        api = APIClient()
        api.force_authenticate(self.worker)
        self.assertEqual(api.get(self.url).status_code, 403)
        self.assertEqual(self.admin_api.get("/api/v1/admin/workers/999999/payable-assignments/").status_code, 404)
