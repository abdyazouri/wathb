"""«فرصة عمل جديدة»: who hears about a published opportunity, how often, and what the notification opens."""
import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import BusinessProfile, Role, User, WorkerProfile
from jobs.models import JobListing, JobListingStatus
from jobs.tests.test_admin_job_on_behalf import job_body
from jobs.tests.test_jobs import make_business, make_user, make_worker
from moderation.models import Block
from notifications import opportunities, push
from notifications.models import Notification, NotificationType

DAY = datetime.timedelta(days=1)


class NewOpportunityTests(APITestCase):
    def setUp(self):
        self.admin = make_user("+970599051000", Role.ADMIN)
        self.worker = self.verified("+970599051001")
        self.unverified = make_worker("+970599051002")
        User.objects.filter(pk=self.unverified.pk).update(is_verified=False)
        self.tester = self.verified("+970590020001")
        WorkerProfile.objects.filter(user=self.tester).update(is_test=True)
        self.owner, self.business = make_business("+970599051003")

    def verified(self, phone):
        user = make_worker(phone)
        User.objects.filter(pk=user.pk).update(is_verified=True)
        return user

    def draft(self, owner=None, **over):
        self.client.force_authenticate(owner or self.owner)
        r = self.client.post(reverse("job-list"), job_body(location_city="خانيونس", work_date=str(timezone.localdate() + DAY), **over), format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r.data["id"]

    def publish(self, owner=None, **over):
        pk = self.draft(owner, **over)
        self.assertEqual(self.client.post(reverse("job-submit", args=[pk])).status_code, 200)
        r = self.client.post(reverse("job-publish", args=[pk]))
        self.assertEqual(r.status_code, 200, r.data)
        return pk

    def told(self, *users):
        return [Notification.objects.filter(recipient=u, title="فرصة عمل جديدة").count() for u in users]

    def test_verified_workers_on_its_side_are_told_and_nobody_else(self):
        pk = self.publish()
        self.assertEqual(self.told(self.worker, self.unverified, self.tester, self.owner, self.admin), [1, 0, 0, 0, 0])
        n = Notification.objects.get(recipient=self.worker)
        self.assertEqual((n.notification_type, n.related_model, n.related_id), (NotificationType.SUPPORTED_OPPORTUNITIES, "JobListing", pk))
        self.assertIn("خانيونس", n.body)
        message = push.build_message(n)  # on the lock screen: fixed words only
        self.assertEqual((message["title"], message["body"]), ("فرصة عمل جديدة", "افتح وَثْب لتفاصيل فرصة العمل."))

    def test_a_test_opportunity_reaches_test_workers_only(self):
        owner, business = make_business("+970590010001")
        BusinessProfile.objects.filter(pk=business.pk).update(is_test=True)
        self.publish(User.objects.get(pk=owner.pk))
        self.assertEqual(self.told(self.worker, self.tester), [0, 1])

    def test_published_by_an_admin_too(self):
        pk = self.draft()
        self.assertEqual(self.told(self.worker), [0])  # a draft tells nobody
        self.client.force_authenticate(self.admin)
        r = self.client.post(reverse("admin-job-publish", args=[pk]), {"expected_version": JobListing.objects.get(pk=pk).version, "reason": "بطلبها"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.told(self.worker), [1])

    def test_a_draft_kept_past_its_day_is_neither_published_nor_announced(self):
        pk = self.draft()
        self.assertEqual(self.client.post(reverse("job-submit", args=[pk])).status_code, 200)
        JobListing.objects.filter(pk=pk).update(work_date=timezone.localdate() - DAY)
        mine = self.client.post(reverse("job-publish", args=[pk]))
        self.client.force_authenticate(self.admin)
        admins = self.client.post(reverse("admin-job-publish", args=[pk]), {"expected_version": JobListing.objects.get(pk=pk).version, "reason": "بطلبها"}, format="json")
        for r in (mine, admins):
            self.assertEqual((r.status_code, r.data["detail"]), (400, "مضى يوم هذه الفرصة. عدّل تاريخها ثم انشرها."))
        self.assertNotEqual(JobListing.objects.get(pk=pk).status, JobListingStatus.PUBLISHED)
        self.assertEqual(self.told(self.worker), [0])
        JobListing.objects.filter(pk=pk).update(work_date=timezone.localdate())  # its date moved to today
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.post(reverse("job-publish", args=[pk])).status_code, 200)
        self.assertEqual(self.told(self.worker), [1])

    def test_once_every_six_hours_however_many_are_published(self):
        for _ in range(3):
            self.publish()
        self.assertEqual(self.told(self.worker), [1])
        later = self.verified("+970599051004")  # verified since: not told yet, so the next one reaches him
        self.publish()
        self.assertEqual(self.told(self.worker, later), [1, 1])
        with mock.patch("django.utils.timezone.now", return_value=timezone.now() + opportunities.EVERY + datetime.timedelta(minutes=1)):
            self.publish()
        self.assertEqual(self.told(self.worker, later), [2, 2])

    def test_a_block_either_way_and_a_closed_account(self):
        other = self.verified("+970599051005")
        gone = self.verified("+970599051006")
        Block.objects.create(blocker=self.worker, blocked=self.owner)
        Block.objects.create(blocker=self.owner, blocked=other)
        User.objects.filter(pk=gone.pk).update(is_active=False)
        self.publish()
        self.assertEqual(self.told(self.worker, other, gone), [0, 0, 0])

    def test_a_programme_for_a_list_tells_its_list_only(self):
        from programmes.models import Eligibility, EligibleWorker
        from programmes.tests.helpers import make_programme
        listed = self.verified("+970599051007")
        programme = make_programme(eligibility=Eligibility.LIST)
        EligibleWorker.objects.create(programme=programme, phone_hash="x" * 64, pseudonym=1, worker=listed)
        job = JobListing.objects.get(pk=self.draft())
        job.programme = programme
        self.assertEqual(list(opportunities.recipients(job)), [listed])
        programme.eligibility = Eligibility.OPEN
        self.assertEqual(set(opportunities.recipients(job)), {listed, self.worker})

    def test_a_failure_never_undoes_the_publishing(self):
        with mock.patch.object(opportunities, "recipients", side_effect=RuntimeError("no")), self.assertLogs("notifications.opportunities", "ERROR"):
            pk = self.publish()
        self.assertEqual(JobListing.objects.get(pk=pk).status, JobListingStatus.PUBLISHED)
