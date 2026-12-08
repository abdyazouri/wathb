"""Money and state fixes before the institution account (work order «حساب المؤسسة», part 1):
the «لم يتم العمل» dispute resolved for the worker creates the wage, proof_level, dispute assignment in
the audit log, applicant order by confirmed paid days, and the worker sees disputes about their tasks."""
import datetime
import importlib

from django.apps import apps as django_apps
from django.urls import reverse
from django.utils import timezone
from rest_framework import status

from assignments.models import Assignment, AssignmentStatus, CompletionStatus
from assignments.tests.test_assignments import make_assignment, make_job, make_worker
from assignments.tests.test_wage_request import WageRequestTestBase
from audit.models import AuditEvent
from disputes.models import Dispute
from jobs.models import ApplicationStatus, JobApplication, JobListing
from wages.models import (
    PaymentDeclaration, PaymentDeclarationStatus, ProofLevel, WageObligation, WageObligationStatus,
)


class NotDoneDisputeTests(WageRequestTestBase):

    def open_not_done(self):
        self.assertEqual(self.request_wage().status_code, status.HTTP_201_CREATED)
        r = self.not_done(category="WORKER_NO_SHOW", description="لم يحضر")
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        return Dispute.objects.get(assignment=self.assignment, category="WORKER_NO_SHOW")

    def resolve(self, dispute, **data):
        return self.as_user(self.admin).post(reverse("admin-dispute-resolve", args=[dispute.pk]),
                                             {"resolution_notes": "اتصلنا بالطرفين", **data}, format="json")

    def test_resolved_for_the_worker_creates_the_wage_with_the_frozen_terms(self):
        dispute = self.open_not_done()
        # The job's terms change after the worker accepted; the wage keeps the frozen terms.
        JobListing.objects.filter(pk=self.job.pk).update(wage_amount=1)
        r = self.resolve(dispute, outcome="worker")
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        wage = WageObligation.objects.get(assignment=self.assignment)
        self.assertEqual((wage.amount, wage.status), (9000, WageObligationStatus.DUE))
        self.assignment.refresh_from_db()
        self.assertEqual(self.assignment.status, AssignmentStatus.COMPLETED)
        self.assertEqual(self.assignment.completion_record.status, CompletionStatus.CONFIRMED)
        event = AuditEvent.objects.get(action="dispute_wage_created")
        self.assertEqual((event.object_id, event.details["amount"], event.actor), (str(wage.pk), 9000, self.admin))
        self.assertEqual(AuditEvent.objects.get(action="dispute_resolved").details["outcome"], "worker")

    def test_resolved_for_the_business_creates_no_wage(self):
        dispute = self.open_not_done()
        self.assertEqual(self.resolve(dispute, outcome="business").status_code, status.HTTP_200_OK)
        self.assertFalse(WageObligation.objects.filter(assignment=self.assignment).exists())

    def test_resolved_without_outcome_keeps_the_old_behaviour(self):
        dispute = self.open_not_done()
        self.assertEqual(self.resolve(dispute).status_code, status.HTTP_200_OK)
        self.assertFalse(WageObligation.objects.filter(assignment=self.assignment).exists())

    def test_outcome_only_for_a_not_done_dispute(self):
        other = Dispute.objects.create(category="OTHER", assignment=self.assignment, raised_by=self.worker,
                                       description="x")
        self.assertEqual(self.resolve(other, outcome="worker").status_code, status.HTTP_400_BAD_REQUEST)
        dispute = self.open_not_done()
        self.assertEqual(self.resolve(dispute, outcome="maybe").status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(WageObligation.objects.exists())


class ProofLevelTests(WageRequestTestBase):

    def due_wage(self):
        self.assertEqual(self.confirm_and_pay().status_code, status.HTTP_200_OK)
        wage = WageObligation.objects.get(assignment=self.assignment)
        self.assertEqual(wage.proof_level, "")
        return wage

    def declare(self, wage):
        r = self.as_user(self.biz_user).post(reverse("wage-declare-payment", args=[wage.pk]),
                                             {"transaction_reference": "JP-1"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED, r.data)
        return PaymentDeclaration.objects.get(wage_obligation=wage)

    def test_worker_acknowledgement(self):
        wage = self.due_wage()
        self.declare(wage)
        self.as_user(self.worker).post(reverse("wage-acknowledge", args=[wage.pk]), {}, format="json")
        wage.refresh_from_db()
        self.assertEqual((wage.status, wage.proof_level), (WageObligationStatus.VERIFIED_PAID, ProofLevel.WORKER_ACK))

    def test_admin_phone_confirmation(self):
        wage = self.due_wage()
        self.declare(wage)
        r = self.as_user(self.admin).patch(reverse("wage-admin-phone-resolve", args=[wage.pk]),
                                           {"action": "confirmed_by_phone", "notes": "أكّد بالهاتف"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_200_OK, r.data)
        wage.refresh_from_db()
        self.assertEqual(wage.proof_level, ProofLevel.ADMIN_PHONE)

    def test_dispute_settled_as_paid(self):
        wage = self.due_wage()
        declaration = self.declare(wage)
        self.as_user(self.worker).post(reverse("wage-dispute-payment", args=[wage.pk]),
                                       {"description": "لم يصلني"}, format="json")
        r = self.as_user(self.admin).post(reverse("wage-admin-verify", args=[wage.pk, declaration.pk]),
                                          {"action": "verify", "review_notes": "رأينا الإيصال"}, format="json")
        self.assertEqual(r.status_code, status.HTTP_201_CREATED if r.status_code == 201 else status.HTTP_200_OK, r.data)
        wage.refresh_from_db()
        self.assertEqual((wage.status, wage.proof_level), (WageObligationStatus.VERIFIED_PAID, ProofLevel.DISPUTE_RESOLVED))

    def test_api_shows_proof_level(self):
        wage = self.due_wage()
        wage.mark_verified_paid(ProofLevel.WORKER_ACK)
        r = self.as_user(self.worker).get(reverse("wage-detail", args=[wage.pk]))
        self.assertEqual(r.data["proof_level"], "WORKER_ACK")


class ProofLevelDataMigrationTests(WageRequestTestBase):
    """0007 fills old VERIFIED_PAID wages from the audit log and the declarations; the rest is UNKNOWN."""

    def paid_wage(self, worker_phone):
        worker = make_worker(worker_phone)
        assignment = make_assignment(self.job, worker, assign_status=AssignmentStatus.COMPLETED)
        return WageObligation.objects.create(assignment=assignment, amount=9000, currency="ILS",
                                             due_date=timezone.localdate(), status=WageObligationStatus.VERIFIED_PAID)

    def declaration(self, wage, decl_status, notes=""):
        return PaymentDeclaration.objects.create(
            wage_obligation=wage, declared_amount=9000, currency="ILS", payment_date=timezone.localdate(),
            payment_method="JAWWAL_PAY", transaction_reference="JP", declared_by=self.biz_user,
            status=decl_status, review_notes=notes)

    def test_fill(self):
        ack = self.paid_wage("+970599020101")
        self.declaration(ack, PaymentDeclarationStatus.ACKNOWLEDGED)
        phone = self.paid_wage("+970599020102")
        self.declaration(phone, PaymentDeclarationStatus.VERIFIED, "[تأكيد هاتفي عبر المشرف] نعم")
        settled = self.paid_wage("+970599020103")
        decl = self.declaration(settled, PaymentDeclarationStatus.VERIFIED, "رأينا الإيصال")
        AuditEvent.objects.create(action="payment_verified", model_name="PaymentDeclaration", object_id=str(decl.pk))
        auto = self.paid_wage("+970599020104")
        self.declaration(auto, PaymentDeclarationStatus.ACKNOWLEDGED)
        AuditEvent.objects.create(action="payment_auto_acknowledged", model_name="WageObligation", object_id=str(auto.pk))
        unknown = self.paid_wage("+970599020105")
        unpaid = self.paid_wage("+970599020106")
        WageObligation.objects.filter(pk=unpaid.pk).update(status=WageObligationStatus.DUE)

        importlib.import_module("wages.migrations.0007_fill_wage_proof_level").fill(django_apps, None)

        levels = dict(WageObligation.objects.values_list("pk", "proof_level"))
        self.assertEqual(levels[ack.pk], "WORKER_ACK")
        self.assertEqual(levels[phone.pk], "ADMIN_PHONE")
        self.assertEqual(levels[settled.pk], "DISPUTE_RESOLVED")
        self.assertEqual(levels[auto.pk], "PROVIDER_CONFIRMED")
        self.assertEqual(levels[unknown.pk], "UNKNOWN")
        self.assertEqual(levels[unpaid.pk], "")


class DisputeAssignAuditTests(WageRequestTestBase):

    def test_assignment_is_audited(self):
        dispute = Dispute.objects.create(category="OTHER", assignment=self.assignment, raised_by=self.worker,
                                         description="x")
        r = self.as_user(self.admin).post(reverse("admin-dispute-assign", args=[dispute.pk]))
        self.assertEqual(r.status_code, status.HTTP_200_OK)
        event = AuditEvent.objects.get(action="dispute_assigned")
        self.assertEqual((event.object_id, event.actor), (str(dispute.pk), self.admin))


class WorkerSeesBusinessDisputesTests(WageRequestTestBase):

    def test_worker_sees_the_not_done_dispute_about_their_task(self):
        self.request_wage()
        self.not_done(category="WORK_INCOMPLETE", description="لم يكتمل")
        dispute = Dispute.objects.get()
        rows = self.as_user(self.worker).get(reverse("dispute-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual([r["id"] for r in rows], [str(dispute.pk)])
        self.assertEqual(self.as_user(self.worker).get(reverse("dispute-detail", args=[dispute.pk])).status_code, 200)
        self.assertEqual(self.as_user(self.worker).get(reverse("dispute-events", args=[dispute.pk])).status_code, 200)
        # Another worker does not.
        self.assertEqual(self.as_user(self.other_worker).get(reverse("dispute-detail", args=[dispute.pk])).status_code, 404)
        rows = self.as_user(self.other_worker).get(reverse("dispute-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual(rows, [])


class ApplicantOrderTests(WageRequestTestBase):

    def test_fewest_confirmed_paid_days_this_month_first(self):
        open_job = make_job(self.biz_profile, work_date=timezone.localdate() + datetime.timedelta(days=3))
        busy, fresh = make_worker("+970599020201"), make_worker("+970599020202")
        # busy: two VERIFIED_PAID days this month, and attendance records do not matter.
        for i in range(2):
            day = make_job(self.biz_profile, work_date=timezone.localdate().replace(day=1), title=f"d{i}")
            a = make_assignment(day, busy, assign_status=AssignmentStatus.COMPLETED)
            WageObligation.objects.create(assignment=a, amount=100, currency="ILS", due_date=day.work_date,
                                          status=WageObligationStatus.VERIFIED_PAID, proof_level="WORKER_ACK")
        # fresh: a confirmed attendance but no paid day.
        day = make_job(self.biz_profile, work_date=timezone.localdate().replace(day=1), title="att")
        a = make_assignment(day, fresh, assign_status=AssignmentStatus.ACCEPTED)
        from assignments.models import AttendanceRecord
        AttendanceRecord.objects.create(assignment=a, submitted_by=fresh, work_date=day.work_date, status="CONFIRMED")
        JobApplication.objects.create(job=open_job, worker=busy, status=ApplicationStatus.PENDING)
        JobApplication.objects.create(job=open_job, worker=fresh, status=ApplicationStatus.PENDING)
        rows = self.as_user(self.biz_user).get(reverse("job-applications", args=[open_job.pk])).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        order = [r["worker_phone"] for r in rows]
        self.assertLess(order.index(fresh.phone), order.index(busy.phone))
