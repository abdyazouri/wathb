"""Ordinary day opportunities behave exactly as before with PLACEMENTS_ENABLED on: the existing assignment, wage
request and job tests run a second time under the setting, unchanged. Plus the portal page and the institution API of
phase 2, and the setting off for what phase 2 added to existing responses."""
from django.test import override_settings
from django.urls import reverse

from assignments.tests import test_assignments as cycle
from assignments.tests import test_wage_request as wage_request
from jobs.tests import test_jobs as jobs
from placements.tests.helpers import api, make_member, sign_in_member
from placements.tests.test_days import DayBase, gaza
from programmes.models import MemberRole

ON_ONLY = override_settings(PLACEMENTS_ENABLED=True)


@ON_ONLY
class AcceptWithPlacementsOn(cycle.AssignmentAcceptTests):
    pass


@ON_ONLY
class AttendanceWithPlacementsOn(cycle.AttendanceTests):
    pass


@ON_ONLY
class CompletionWithPlacementsOn(cycle.CompletionTests):
    pass


@ON_ONLY
class AutoConfirmWithPlacementsOn(cycle.AutoConfirmTests):
    pass


@ON_ONLY
class BusinessCompleteWithPlacementsOn(cycle.BusinessCompleteTests):
    pass


@ON_ONLY
class ConfirmAndPayWithPlacementsOn(wage_request.ConfirmAndPayTests):
    pass


@ON_ONLY
class RemindersWithPlacementsOn(wage_request.SilenceAndRemindersTests):
    pass


@ON_ONLY
class JobStateMachineWithPlacementsOn(jobs.JobStateMachineTests):
    pass


@ON_ONLY
class ApplicationOfferWithPlacementsOn(jobs.ApplicationOfferTests):
    pass


@ON_ONLY
class WorkerApplicationsListWithPlacementsOn(jobs.WorkerApplicationsListTests):
    pass


class PortalAndOrgApiTests(DayBase):

    def test_portal_page_and_org_api_list_the_placement_and_its_seat(self):
        self.accept(gaza(self.working_day(), 9))
        manager = make_member(self.programme, MemberRole.MANAGER, email="m@p2.org")
        finance = make_member(self.programme, MemberRole.FINANCE, email="f@p2.org")
        sign_in_member(self.client, manager)
        r = self.client.get(reverse("programmes:placements"))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn("مهندس موقع", html)
        self.assertNotIn("0599", html)  # pseudonyms, no phones
        self.assertIn("فرص العمل الممتدة", self.client.get(reverse("programmes:dashboard")).content.decode())
        self.client.logout()
        sign_in_member(self.client, finance)
        self.assertEqual(self.client.get(reverse("programmes:placements")).status_code, 200)  # FINANCE reads it since phase 6
        from rest_framework.test import APIClient
        client = APIClient()
        login = client.post("/api/v1/org/auth/login/", {"email": manager.user.email, "password": "Strong-Pass-2026!"}, format="json")
        self.assertEqual(login.status_code, 200, login.content[:300])
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.json()['access']}")
        data = client.get(f"/api/v1/org/programmes/{self.programme.pk}/placements/").json()
        self.assertEqual(data["placements"][0]["title"], "مهندس موقع")
        self.assertEqual(data["placements"][0]["seat_rows"][0]["status"], "ACTIVE")
        self.assertEqual(data["placements"][0]["seat_rows"][0]["days"][0]["state"], "UPCOMING")
        self.assertNotIn("+970", str(data))
        from assignments.models import Assignment
        task_pk = Assignment.objects.get(job__placement_seat=self.seat).pk
        with override_settings(PLACEMENTS_ENABLED=False):
            self.assertEqual(client.get(f"/api/v1/org/programmes/{self.programme.pk}/placements/").status_code, 404)
            self.client.logout()
            sign_in_member(self.client, manager)
            self.assertEqual(self.client.get(reverse("programmes:placements")).status_code, 404)
            self.assertNotIn("فرص العمل الممتدة", self.client.get(reverse("programmes:dashboard")).content.decode())
            task = api(self.worker).get(f"/api/v1/assignments/{task_pk}/").json()
            self.assertNotIn("completion_label", task)
            self.assertNotIn("placement_seat_id", task)


# Phase 4: an ordinary day's declare, acknowledge, auto steps, admin phone follow-up and dispute, unchanged with the
# setting on (the existing wage and dispute tests run a second time under it).
from disputes.tests import test_disputes as disputes  # noqa: E402
from wages.tests import test_payments as payments  # noqa: E402
from wages.tests import test_wages as wages  # noqa: E402


@ON_ONLY
class PaymentDeclarationWithPlacementsOn(wages.PaymentDeclarationTests):
    pass


@ON_ONLY
class PaymentAcknowledgmentWithPlacementsOn(wages.PaymentAcknowledgmentTests):
    pass


@ON_ONLY
class PaymentDisputeWithPlacementsOn(wages.PaymentDisputeTests):
    pass


@ON_ONLY
class AdminVerifyPaymentWithPlacementsOn(wages.AdminVerifyPaymentTests):
    pass


@ON_ONLY
class AdminPhoneResolveWithPlacementsOn(wages.AdminPhoneResolveTests):
    pass


@ON_ONLY
class ListCallSideEffectWithPlacementsOn(wages.ListCallSideEffectTests):
    pass


@ON_ONLY
class AcknowledgementWindowWithPlacementsOn(payments.AcknowledgementWindowTests):
    pass


@ON_ONLY
class ManualModeWithPlacementsOn(payments.ManualModeTests):
    pass


@ON_ONLY
class WageDisputeResolveWithPlacementsOn(disputes.WageDisputeResolveTests):
    pass
