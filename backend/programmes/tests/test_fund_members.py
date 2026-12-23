"""A «صندوق وَثْب» institution takes no members (the /org/ pages are not written for the fund's programmes): the
service refuses, with a clear message in the admin panel, the admin API and the command. Members that already
exist are left alone."""
from io import StringIO

from django.core.management import CommandError, call_command
from rest_framework.test import APIClient

from adminweb.tests.helpers import PanelBase
from programmes import services
from programmes.models import Institution, InstitutionKind, InstitutionMember

MESSAGE_AR = "مؤسسة «صندوق وَثْب» لا تقبل أعضاء، لأن صفحات حساب المؤسسة لا تعرض برامج الصندوق كما هي."


class FundMembersTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)

    def test_the_service_refuses(self):
        with self.assertRaises(services.FundInstitutionError):
            services.create_member(institution=self.fund, name="س", email="s@example.org", role="MANAGER")
        self.assertFalse(InstitutionMember.objects.filter(institution=self.fund).exists())

    def test_the_api(self):
        api = APIClient()
        api.force_authenticate(self.admin)
        r = api.post(f"/api/v1/admin/institutions/{self.fund.pk}/members/",
                     {"name": "س", "email": "s@example.org", "role": "MANAGER"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.data, {"error": "fund_institution", "detail": MESSAGE_AR})

    def test_the_panel(self):
        self.sign_in()
        r = self.client.post(f"/ops/institutions/{self.fund.pk}/", {"action": "member", "display_name": "س",
                                                                    "email": "s@example.org", "role": "MANAGER",
                                                                    "language": "ar"})
        self.assertContains(r, MESSAGE_AR, status_code=r.status_code)
        self.assertFalse(InstitutionMember.objects.filter(institution=self.fund).exists())

    def test_the_command(self):
        with self.assertRaisesMessage(CommandError, "A Wathb Fund institution takes no members"):
            call_command("create_institution_member", institution=self.fund.pk, name="س", email="s@example.org",
                         role="MANAGER", stdout=StringIO())

    def test_an_association_still_takes_members(self):
        other = Institution.objects.create(name="جمعية", kind=InstitutionKind.ASSOCIATION)
        member, _ = services.create_member(institution=other, name="س", email="s@example.org", role="MANAGER")
        self.assertEqual(member.institution, other)
