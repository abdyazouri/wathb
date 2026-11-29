"""Funding approve, reject and allocate are saved with their audit entry, or not at all."""
from django.urls import reverse
from rest_framework.test import APITransactionTestCase

from accounts.models import Role
from audit.models import AuditEvent
from funding.models import FundingAllocation, FundingBudget, FundingProposal, FundingProposalStatus
from funding.tests.test_funding import make_business, make_job, make_proposal, make_user
from jobs.models import JobListing
from yawmiyati.tests.forced_failures import RollbackAssertions, audit_fails


class FundingAuditRollbackTests(RollbackAssertions, APITransactionTestCase):

    def setUp(self):
        super().setUp()
        self.admin = make_user("0599030090", Role.ADMIN, is_staff=True)
        self.funder = make_user("0599030091", Role.FUNDER)
        _, self.biz_profile = make_business("0599030092")
        self.proposal = make_proposal(self.funder, total_amount=500_000)
        self.client.force_authenticate(user=self.admin)

    def state(self):
        proposal = FundingProposal.objects.get(pk=self.proposal.pk)
        budget = FundingBudget.objects.filter(proposal=proposal).values_list("reserved_amount", flat=True).first()
        return (proposal.status, proposal.approved_by_id, proposal.rejection_reason, budget,
                FundingAllocation.objects.count(), list(JobListing.objects.values_list("pk", "is_funded")),
                AuditEvent.objects.count())

    def test_approve_rolls_back_when_audit_fails(self):
        before = self.assert_rolls_back(
            audit_fails, lambda: self.client.post(reverse("admin-funding-approve", args=[self.proposal.pk])),
            self.state)
        self.assertEqual((before[0], before[3]), (FundingProposalStatus.PROPOSED, None))

    def test_reject_rolls_back_when_audit_fails(self):
        before = self.assert_rolls_back(
            audit_fails,
            lambda: self.client.post(reverse("admin-funding-reject", args=[self.proposal.pk]),
                                     {"reason": "خارج النطاق"}, format="json"),
            self.state)
        self.assertEqual((before[0], before[2]), (FundingProposalStatus.PROPOSED, ""))

    def test_allocate_rolls_back_when_audit_fails(self):
        FundingProposal.objects.filter(pk=self.proposal.pk).update(status=FundingProposalStatus.APPROVED)
        FundingBudget.objects.create(proposal=self.proposal, total_amount=500_000, currency="ILS")
        job = make_job(self.biz_profile)
        before = self.assert_rolls_back(
            audit_fails,
            lambda: self.client.post(reverse("admin-funding-allocate", args=[self.proposal.pk]),
                                     {"job_listing_id": str(job.pk), "amount": 10000}, format="json"),
            self.state)
        self.assertEqual((before[3], before[4], before[5]), (0, 0, [(job.pk, False)]))
