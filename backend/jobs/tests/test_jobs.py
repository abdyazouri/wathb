import datetime

from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User, Role, BusinessProfile, WorkerProfile
from assignments.models import Assignment, AssignmentStatus
from funding.models import FundingProposal, FundingBudget, FundingAllocation
from jobs.models import JobListing, JobListingStatus, JobApplication, ApplicationStatus


def make_user(phone, role, password="P@ss1234", **kwargs):
    return User.objects.create_user(phone, password, role=role, **kwargs)


def make_business(phone="+970599014001"):
    user = make_user(phone, Role.BUSINESS)
    bp = BusinessProfile.objects.create(
        user=user,
        legal_name="Test Co",
        contact_name="Owner",
        contact_phone="0599000000",
        verification_status="APPROVED",
    )
    user.is_verified = True
    user.save(update_fields=["is_verified"])
    return user, bp


def make_worker(phone="+970599014002", **kwargs):
    user = make_user(phone, Role.WORKER, **kwargs)
    WorkerProfile.objects.create(user=user, full_name="Test Worker")
    return user


def make_job(business_profile, **kwargs):
    defaults = dict(
        title="Day Laborer",
        description="Help needed",
        location_address="123 St",
        location_city="Gaza City",
        work_date=datetime.date.today() + datetime.timedelta(days=1),
        start_time="08:00",
        end_time="17:00",
        num_workers_needed=1,
        wage_amount=10000,
        wage_currency="ILS",
        wage_basis="PER_DAY",
        payment_method="JAWWAL_PAY",
        status=JobListingStatus.DRAFT,
        is_funded=False,
    )
    defaults.update(kwargs)
    return JobListing.objects.create(business=business_profile, **defaults)


class JobStateMachineTests(APITestCase):

    def setUp(self):
        self.biz_user, self.biz_profile = make_business()
        self.job = make_job(self.biz_profile)
        self.client.force_authenticate(user=self.biz_user)

    def test_draft_can_transition_to_pending_review(self):
        self.assertTrue(self.job.can_transition_to(JobListingStatus.PENDING_REVIEW))

    def test_draft_can_transition_to_cancelled(self):
        self.assertTrue(self.job.can_transition_to(JobListingStatus.CANCELLED))

    def test_draft_cannot_transition_to_published_directly(self):
        self.assertFalse(self.job.can_transition_to(JobListingStatus.PUBLISHED))

    def test_completed_job_has_no_valid_transitions(self):
        self.job.status = JobListingStatus.COMPLETED
        self.assertFalse(self.job.can_transition_to(JobListingStatus.CANCELLED))
        self.assertFalse(self.job.can_transition_to(JobListingStatus.IN_PROGRESS))

    def test_cancelled_job_has_no_valid_transitions(self):
        self.job.status = JobListingStatus.CANCELLED
        self.assertFalse(self.job.can_transition_to(JobListingStatus.DRAFT))
        self.assertFalse(self.job.can_transition_to(JobListingStatus.PUBLISHED))

    def test_publish_draft_job_returns_400(self):
        response = self.client.post(reverse("job-publish", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("لا يمكن نشر فرصة عمل حالتها «مسودة»", response.data["detail"])

    def test_publish_pending_review_job_succeeds(self):
        self.job.status = JobListingStatus.PENDING_REVIEW
        self.job.save(update_fields=["status"])
        response = self.client.post(reverse("job-publish", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobListingStatus.PUBLISHED)

    def test_cancel_published_job(self):
        self.job.status = JobListingStatus.PUBLISHED
        self.job.save(update_fields=["status"])
        response = self.client.post(
            reverse("job-cancel", args=[self.job.pk]),
            {"reason": "test cancellation"},
            format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobListingStatus.CANCELLED)

    def test_cancel_cancelled_job_returns_400(self):
        self.job.status = JobListingStatus.CANCELLED
        self.job.save(update_fields=["status"])
        response = self.client.post(reverse("job-cancel", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_version_increments_on_update(self):
        self.job.status = JobListingStatus.DRAFT
        self.job.save()
        initial_version = self.job.version
        response = self.client.patch(
            reverse("job-detail", args=[self.job.pk]),
            {"title": "Updated Title", "description": "Updated"},
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.job.refresh_from_db()
        self.assertEqual(self.job.version, initial_version + 1)


class JobPublishPermissionTests(APITestCase):

    def test_unverified_business_cannot_publish(self):
        user = make_user("+970599014003", Role.BUSINESS)
        bp = BusinessProfile.objects.create(
            user=user, legal_name="Unverified Co",
            contact_name="Owner", contact_phone="0599000001",
            verification_status="PENDING",
        )
        self.client.force_authenticate(user=user)
        job = make_job(bp, status=JobListingStatus.PENDING_REVIEW)
        response = self.client.post(reverse("job-publish", args=[job.pk]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_worker_cannot_publish_job(self):
        worker = make_worker("+970599014004")
        biz_user, biz_profile = make_business("+970599014005")
        job = make_job(biz_profile, status=JobListingStatus.PENDING_REVIEW)
        self.client.force_authenticate(user=worker)
        response = self.client.post(reverse("job-publish", args=[job.pk]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class FundedJobPublishTests(APITestCase):

    def setUp(self):
        self.biz_user, self.biz_profile = make_business()
        self.funder = make_user("+970599014006", Role.FUNDER)
        self.admin = make_user("+970599014007", Role.ADMIN, is_staff=True)

    def test_funded_job_without_allocation_cannot_publish(self):
        job = make_job(self.biz_profile, is_funded=True, status=JobListingStatus.PENDING_REVIEW)
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.post(reverse("job-publish", args=[job.pk]))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("تخصيص تمويل", response.data["detail"])

    def test_funded_job_with_active_allocation_can_publish(self):
        job = make_job(self.biz_profile, is_funded=True, status=JobListingStatus.PENDING_REVIEW)
        proposal = FundingProposal.objects.create(
            funder=self.funder, title="Gaza Fund", description="...",
            total_amount=100000, currency="ILS", status="APPROVED",
        )
        budget = FundingBudget.objects.create(
            proposal=proposal, total_amount=100000, currency="ILS"
        )
        FundingAllocation.objects.create(
            budget=budget, job_listing=job, amount=10000, currency="ILS",
            status="RESERVED",
        )
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.post(reverse("job-publish", args=[job.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)


class ApplicationTests(APITestCase):

    def setUp(self):
        self.biz_user, self.biz_profile = make_business()
        self.worker = make_worker(is_verified=True)  # only a verified worker may apply
        self.job = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)

    def test_unverified_worker_cannot_apply(self):
        """Until the admin verifies the worker, no job accepts their application."""
        worker = make_worker("+970599014090")
        self.client.force_authenticate(user=worker)
        other = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)
        for job in (self.job, other):
            response = self.client.post(reverse("job-apply", args=[job.pk]), {"cover_note": ""}, format="json")
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
            self.assertEqual(response.data["error"], "worker_not_verified")
            self.assertIn("توثيق حسابك", response.data["detail"])
        self.assertFalse(JobApplication.objects.filter(worker=worker).exists())

    def test_worker_can_apply_once_verified(self):
        worker = make_worker("+970599014091")
        self.client.force_authenticate(user=worker)
        self.assertEqual(self.client.post(reverse("job-apply", args=[self.job.pk])).status_code,
                         status.HTTP_400_BAD_REQUEST)
        worker.is_verified = True  # the admin verified the worker
        worker.save(update_fields=["is_verified"])
        self.assertEqual(self.client.post(reverse("job-apply", args=[self.job.pk])).status_code,
                         status.HTTP_201_CREATED)

    def test_worker_can_apply_to_published_job(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(reverse("job-apply", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(
            JobApplication.objects.filter(job=self.job, worker=self.worker).exists()
        )

    def test_worker_cannot_apply_twice(self):
        self.client.force_authenticate(user=self.worker)
        self.client.post(reverse("job-apply", args=[self.job.pk]))
        response = self.client.post(reverse("job-apply", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            JobApplication.objects.filter(job=self.job, worker=self.worker).count(), 1
        )

    def test_worker_cannot_apply_to_non_published_job(self):
        draft_job = make_job(self.biz_profile, status=JobListingStatus.DRAFT)
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(reverse("job-apply", args=[draft_job.pk]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_business_cannot_apply(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.post(reverse("job-apply", args=[self.job.pk]))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class ApplicationOfferTests(APITestCase):

    def setUp(self):
        self.biz_user, self.biz_profile = make_business()
        self.worker = make_worker()
        self.job = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)
        self.app = JobApplication.objects.create(
            job=self.job, worker=self.worker, status=ApplicationStatus.PENDING
        )

    def _offer_url(self):
        return reverse("application-action", args=[self.job.pk, self.app.pk])

    def test_offer_creates_assignment(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.patch(self._offer_url(), {"action": "offer"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(
            Assignment.objects.filter(job=self.job, worker=self.worker).exists()
        )

    def test_offer_sets_assignment_status_offered(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        self.assertEqual(assignment.status, AssignmentStatus.OFFERED)

    def test_offer_sets_application_status_offered(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, ApplicationStatus.OFFERED)

    def test_offer_twice_is_idempotent(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        # Re-offer after worker declined: reset app status manually for test
        self.app.status = ApplicationStatus.PENDING
        self.app.save(update_fields=["status"])
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        assignment.status = AssignmentStatus.DECLINED
        assignment.save(update_fields=["status"])
        response = self.client.patch(self._offer_url(), {"action": "offer"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            Assignment.objects.filter(job=self.job, worker=self.worker).count(), 1
        )

    def test_cannot_offer_non_pending_application(self):
        self.app.status = ApplicationStatus.OFFERED
        self.app.save(update_fields=["status"])
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.patch(self._offer_url(), {"action": "offer"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_reject_application(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.patch(self._offer_url(), {"action": "reject"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, ApplicationStatus.REJECTED)

    def test_worker_can_withdraw_offered_application(self):
        self.app.status = ApplicationStatus.OFFERED
        self.app.save(update_fields=["status"])
        self.client.force_authenticate(user=self.worker)
        response = self.client.patch(self._offer_url(), {"action": "withdraw"})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, ApplicationStatus.WITHDRAWN)

    def test_withdrawing_an_offer_cancels_the_assignment(self):
        """«سحب العرض»: the worker can no longer accept it."""
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        self.client.patch(self._offer_url(), {"action": "reject"})
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        self.assertEqual(assignment.status, AssignmentStatus.CANCELLED)
        self.assertIsNotNone(assignment.cancelled_at)
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(reverse("assignment-accept", args=[assignment.pk]))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobListingStatus.PUBLISHED)

    def test_worker_withdrawing_an_offered_application_declines_the_offer(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        self.client.force_authenticate(user=self.worker)
        self.client.patch(self._offer_url(), {"action": "withdraw"})
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        self.assertEqual(assignment.status, AssignmentStatus.DECLINED)

    def test_stale_offer_with_rejected_application_cannot_be_accepted(self):
        """Rows left OFFERED before the fix are refused at accept."""
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        self.app.status = ApplicationStatus.REJECTED
        self.app.save(update_fields=["status"])
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        self.assertEqual(assignment.status, AssignmentStatus.OFFERED)
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(reverse("assignment-accept", args=[assignment.pk]))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.app.refresh_from_db()
        self.assertEqual(self.app.status, ApplicationStatus.REJECTED)

    def test_offer_then_accept_still_works(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.patch(self._offer_url(), {"action": "offer"})
        assignment = Assignment.objects.get(job=self.job, worker=self.worker)
        self.client.force_authenticate(user=self.worker)
        response = self.client.post(reverse("assignment-accept", args=[assignment.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_worker_cannot_use_offer_action(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.patch(self._offer_url(), {"action": "offer"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)


class ApplicationAssignmentIdTests(APITestCase):
    """assignment_id is present in JobApplicationSerializer response."""

    def setUp(self):
        from accounts.models import User, Role, BusinessProfile, WorkerProfile
        self.biz_user = User.objects.create_user("+970599014010", "P@ss1234", role=Role.BUSINESS)
        bp = BusinessProfile.objects.create(
            user=self.biz_user, legal_name="AssignId Co", contact_name="Owner",
            contact_phone="0599000200", verification_status="APPROVED",
        )
        self.biz_user.is_verified = True
        self.biz_user.save(update_fields=["is_verified"])
        self.worker = User.objects.create_user("+970599014011", "P@ss1234", role=Role.WORKER)
        WorkerProfile.objects.create(user=self.worker, full_name="Id Worker")
        import datetime
        self.job = JobListing.objects.create(
            business=bp, title="Test", description="Desc",
            location_address="Gaza", location_city="Gaza",
            work_date=datetime.date.today() + datetime.timedelta(days=1),
            start_time="08:00", end_time="17:00", num_workers_needed=1,
            wage_amount=5000, wage_currency="ILS", wage_basis="PER_DAY",
            payment_method="JAWWAL_PAY",
            status=JobListingStatus.PUBLISHED,
        )
        self.app = JobApplication.objects.create(
            job=self.job, worker=self.worker, status=ApplicationStatus.PENDING
        )

    def _list_url(self):
        return reverse("job-applications", args=[self.job.pk])

    def test_assignment_id_is_null_before_offer(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._list_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        app_data = response.data["results"][0]
        self.assertIn("assignment_id", app_data)
        self.assertIsNone(app_data["assignment_id"])

    def test_assignment_id_populated_after_offer(self):
        from assignments.models import Assignment, AssignmentStatus
        assign = Assignment.objects.create(
            job=self.job, worker=self.worker, application=self.app,
            terms_snapshot={}, status=AssignmentStatus.OFFERED,
        )
        self.app.status = ApplicationStatus.OFFERED
        self.app.save(update_fields=["status"])
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._list_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        app_data = response.data["results"][0]
        self.assertEqual(app_data["assignment_id"], str(assign.pk))

    def test_worker_name_and_phone_in_application_response(self):
        self.worker.phone = "+970599123456"
        self.worker.save(update_fields=["phone"])
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._list_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        app_data = response.data["results"][0]
        self.assertEqual(app_data["worker_name"], "Id Worker")
        self.assertEqual(app_data["worker_phone"], "+970599123456")

    def test_unverified_worker_shows_is_verified_false(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._list_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        app_data = response.data["results"][0]
        self.assertIn("worker_is_verified", app_data)
        self.assertFalse(app_data["worker_is_verified"])

    def test_verified_worker_shows_is_verified_true(self):
        self.worker.is_verified = True
        self.worker.save(update_fields=["is_verified"])
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._list_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        app_data = response.data["results"][0]
        self.assertTrue(app_data["worker_is_verified"])


class WorkerApplicationsListTests(APITestCase):
    """GET /workers/applications/ — worker sees own applications."""

    def setUp(self):
        self.biz_user, self.biz_profile = make_business("+970599015001")
        self.worker = make_worker("+970599015002")
        self.other_worker = make_worker("+970599015003")
        self.job = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)
        self.app = JobApplication.objects.create(
            job=self.job, worker=self.worker, status=ApplicationStatus.PENDING
        )

    def _url(self):
        return reverse("worker-applications")

    def test_worker_sees_own_applications(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], str(self.app.pk))

    def test_worker_does_not_see_other_workers_applications(self):
        JobApplication.objects.create(
            job=self.job, worker=self.other_worker, status=ApplicationStatus.PENDING
        )
        self.client.force_authenticate(user=self.worker)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_business_cannot_access_worker_applications(self):
        self.client.force_authenticate(user=self.biz_user)
        response = self.client.get(self._url())
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_status_field_present(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get(self._url())
        self.assertIn("status", response.data["results"][0])
        self.assertEqual(response.data["results"][0]["status"], "PENDING")


class BusinessTrackRecordTests(APITestCase):
    """business_track_record on JobListingSerializer."""

    def setUp(self):
        self.biz_user, self.biz_profile = make_business("+970599016001")
        self.worker = make_worker("+970599016002")
        self.job = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)

    def _detail_url(self):
        return reverse("job-detail", args=[self.job.pk])

    def test_new_business_returns_new_label(self):
        self.client.force_authenticate(user=self.worker)
        response = self.client.get(self._detail_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        track = response.data["business_track_record"]
        self.assertEqual(track["label"], "منشأة جديدة")
        self.assertEqual(track["total_paid_days"], 0)

    def test_paid_days_shown_after_verified_payment(self):
        import datetime
        from assignments.models import Assignment, AssignmentStatus
        from wages.models import WageObligation, WageObligationStatus
        app = JobApplication.objects.create(
            job=self.job, worker=self.worker, status=ApplicationStatus.PENDING
        )
        assignment = Assignment.objects.create(
            job=self.job, worker=self.worker, application=app,
            terms_snapshot={}, status=AssignmentStatus.COMPLETED,
        )
        WageObligation.objects.create(
            assignment=assignment,
            amount=10000,
            currency="ILS",
            due_date=datetime.date.today() + datetime.timedelta(days=3),
            status=WageObligationStatus.VERIFIED_PAID,
        )
        self.client.force_authenticate(user=self.worker)
        response = self.client.get(self._detail_url())
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        track = response.data["business_track_record"]
        self.assertEqual(track["total_paid_days"], 1)
        self.assertIn("دفعت", track["label"])


class TrackRecordOnTimeTests(APITestCase):
    """On time = the confirmed declaration's payment date on or before the due date (not updated_at); the label in
    Arabic-Indic digits with number agreement."""

    def setUp(self):
        self.biz_user, self.biz_profile = make_business("+970599018001")
        self.worker = make_worker("+970599018002")
        self.job = make_job(self.biz_profile, status=JobListingStatus.PUBLISHED)
        self.n = 0

    def paid_day(self, on_time=True, declaration="ACKNOWLEDGED"):
        from wages.models import PaymentDeclaration, WageObligation
        self.n += 1
        due = datetime.date(2026, 11, 1) + datetime.timedelta(days=self.n)
        job = make_job(self.biz_profile, status=JobListingStatus.COMPLETED, work_date=due)
        app = JobApplication.objects.create(job=job, worker=self.worker, status=ApplicationStatus.ACCEPTED)
        task = Assignment.objects.create(job=job, worker=self.worker, application=app, terms_snapshot={},
                                         status=AssignmentStatus.COMPLETED)
        wage = WageObligation.objects.create(assignment=task, amount=4000, currency="ILS", due_date=due,
                                             status="VERIFIED_PAID", proof_level="WORKER_ACK")
        PaymentDeclaration.objects.create(
            wage_obligation=wage, declared_amount=4000, currency="ILS", payment_method="JAWWAL_PAY",
            payment_date=due if on_time else due + datetime.timedelta(days=2), declared_by=self.biz_user,
            status=declaration)
        return wage

    def track(self):
        self.client.force_authenticate(user=self.worker)
        return self.client.get(reverse("job-detail", args=[self.job.pk])).data["business_track_record"]

    def test_counts_and_labels(self):
        cases = [  # (on time, late) → label
            ((0, 0), "منشأة جديدة"),
            ((1, 0), "دفعت أجور يوم واحد في الموعد"),
            ((0, 1), "دفعت أجور يوم واحد بعد الموعد"),
            ((2, 0), "دفعت أجور يومين، كلاهما في الموعد"),
            ((1, 1), "دفعت أجور يومين، منها يوم واحد في الموعد"),
            ((3, 0), "دفعت أجور ٣ أيام، كلها في الموعد"),
            ((2, 1), "دفعت أجور ٣ أيام، منها يومان في الموعد"),
            ((0, 4), "دفعت أجور ٤ أيام، كلها بعد الموعد"),
            ((10, 0), "دفعت أجور ١٠ أيام، كلها في الموعد"),
            ((11, 0), "دفعت أجور ١١ يومًا، كلها في الموعد"),
            ((15, 4), "دفعت أجور ١٩ يومًا، منها ١٥ يومًا في الموعد"),
            ((19, 0), "دفعت أجور ١٩ يومًا، كلها في الموعد"),
        ]
        from wages.models import PaymentDeclaration, WageObligation
        for (on_time, late), label in cases:
            PaymentDeclaration.objects.all().delete()
            WageObligation.objects.all().delete()
            for _ in range(on_time):
                self.paid_day(on_time=True)
            for _ in range(late):
                self.paid_day(on_time=False)
            t = self.track()
            self.assertEqual((t["label"], t["total_paid_days"], t["on_time_days"]),
                             (label, on_time + late, on_time), (on_time, late))

    def test_a_wage_paid_on_time_and_saved_later_stays_on_time(self):
        wage = self.paid_day(on_time=True)
        wage.save()  # updated_at moves past the due date
        self.assertGreater(wage.updated_at.date(), wage.due_date)
        self.assertEqual(self.track()["on_time_days"], 1)

    def test_only_a_confirmed_declaration_counts(self):
        self.paid_day(on_time=True, declaration="REJECTED")
        self.paid_day(on_time=True, declaration="VERIFIED")
        t = self.track()
        self.assertEqual((t["total_paid_days"], t["on_time_days"]), (2, 1))


class DaysCountTests(APITestCase):
    def test_agreement(self):
        from yawmiyati.money import days_count
        self.assertEqual([days_count(n) for n in (1, 2, 3, 10, 11, 19)],
                         ["يوم واحد", "يومين", "٣ أيام", "١٠ أيام", "١١ يومًا", "١٩ يومًا"])
        self.assertEqual(days_count(2, "nominative"), "يومان")


class JobCreateCurrencyAndPaymentMethodTests(APITestCase):
    """Owner decisions: ILS only; new jobs are paid with Jawwal Pay, set by the server."""

    def setUp(self):
        self.biz_user, self.biz_profile = make_business("+970599017001")
        self.client.force_authenticate(user=self.biz_user)

    def _body(self, **overrides):
        body = {
            "title": "Day Laborer",
            "description": "Help needed",
            "location_address": "123 St",
            "location_city": "Gaza City",
            "work_date": str(datetime.date.today() + datetime.timedelta(days=1)),
            "start_time": "08:00",
            "end_time": "17:00",
            "num_workers_needed": 1,
            "wage_amount": 10000,
            "wage_currency": "ILS",
            "wage_basis": "PER_DAY",
            "payment_method": "JAWWAL_PAY",
        }
        body.update(overrides)
        return body

    def test_server_sets_jawwal_pay_whatever_the_client_sends(self):
        for method in ("JAWWAL_PAY", "PALPAY", "BANK_OF_PALESTINE", "CASH", None):
            body = self._body() if method is None else self._body(payment_method=method)
            if method is None:
                del body["payment_method"]
            response = self.client.post(reverse("job-list"), body)
            self.assertEqual(response.status_code, status.HTTP_201_CREATED, msg=f"method={method}")
            self.assertEqual(response.data["payment_method"], "JAWWAL_PAY")
            self.assertEqual(response.data["wage_currency"], "ILS")

    def test_non_ils_currency_rejected(self):
        for currency in ("USD", "EUR", "JOD"):
            response = self.client.post(reverse("job-list"), self._body(wage_currency=currency))
            self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, msg=f"currency={currency}")
            self.assertIn("wage_currency", response.data["fields"])
        self.assertFalse(JobListing.objects.filter(business=self.biz_profile).exists())

    def test_update_cannot_switch_method_or_to_usd(self):
        job = make_job(self.biz_profile)
        response = self.client.patch(
            reverse("job-detail", args=[job.pk]), {"payment_method": "PALPAY"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)  # ignored: the server sets it
        response = self.client.patch(
            reverse("job-detail", args=[job.pk]), {"wage_currency": "USD"}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        job.refresh_from_db()
        self.assertEqual(job.payment_method, "JAWWAL_PAY")
        self.assertEqual(job.wage_currency, "ILS")


class WageDisplayTests(APITestCase):

    def test_wage_display_uses_shared_money_format(self):
        from jobs.serializers import JobListingSerializer
        _, biz_profile = make_business("+970599017101")
        job = make_job(biz_profile, wage_amount=2550)
        data = JobListingSerializer(job).data
        self.assertTrue(data["wage_display"].startswith("٢٥٫٥٠ ₪ / "), data["wage_display"])
        self.assertEqual(data["wage_amount"], 2550)
