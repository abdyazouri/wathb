"""An admin's phone on a dispute is shown only to admins; workers and businesses see «إدارة وَثْب»."""
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Role
from disputes.models import Dispute, DisputeCategory, DisputeEvent
from disputes.serializers import WATHB_TEAM
from disputes.tests.test_disputes import make_business, make_job_and_assignment, make_user, make_worker

ADMIN_PHONE = "+970599011900"
WORKER_PHONE = "+970599011902"


class AdminPhoneHiddenTests(APITestCase):

    def setUp(self):
        self.admin = make_user(ADMIN_PHONE, Role.ADMIN, is_staff=True)
        self.biz_user, bp = make_business("+970599011901")
        self.worker = make_worker(WORKER_PHONE)
        self.assignment = make_job_and_assignment(bp, self.worker)[1]
        self.dispute = Dispute.objects.create(
            category=DisputeCategory.OTHER, assignment=self.assignment, raised_by=self.worker,
            description="لم يكتمل الاتفاق.",
        )
        DisputeEvent.objects.create(dispute=self.dispute, actor=self.worker, action="opened")
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(reverse("admin-dispute-assign", args=[self.dispute.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        # The assign response is for the admin app: the admin's own phone.
        self.assertEqual(response.data["assigned_to_phone"], ADMIN_PHONE)

    def detail(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse("dispute-detail", args=[self.dispute.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return response.data

    def events(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse("dispute-events", args=[self.dispute.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        rows = response.data["results"] if isinstance(response.data, dict) else response.data
        return {row["action"]: row["actor_phone"] for row in rows}

    def test_worker_and_business_see_wathb_team_not_the_admin_phone(self):
        for user in (self.worker, self.biz_user):
            with self.subTest(role=user.role):
                data = self.detail(user)
                self.assertEqual(data["assigned_to_phone"], WATHB_TEAM)
                self.assertEqual(data["raised_by_phone"], WORKER_PHONE)
                actors = self.events(user)
                self.assertEqual(actors["assigned"], WATHB_TEAM)
                self.assertEqual(actors["opened"], WORKER_PHONE)
                self.assertNotIn(ADMIN_PHONE, str(data) + str(actors))

    def test_admin_still_sees_the_admin_phone(self):
        data = self.detail(self.admin)
        self.assertEqual(data["assigned_to_phone"], ADMIN_PHONE)
        self.assertEqual(self.events(self.admin)["assigned"], ADMIN_PHONE)

    def test_a_dispute_raised_by_an_admin_shows_wathb_team(self):
        self.dispute.raised_by = self.admin
        self.dispute.save(update_fields=["raised_by"])
        self.assertEqual(self.detail(self.biz_user)["raised_by_phone"], WATHB_TEAM)
        self.assertEqual(self.detail(self.admin)["raised_by_phone"], ADMIN_PHONE)

    def test_the_resolve_response_for_the_admin_keeps_the_phone(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(reverse("admin-dispute-resolve", args=[self.dispute.pk]),
                                    {"resolution_notes": "تمت التسوية بالاتفاق."}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["assigned_to_phone"], ADMIN_PHONE)
        self.assertEqual(self.events(self.worker)["resolved"], WATHB_TEAM)
