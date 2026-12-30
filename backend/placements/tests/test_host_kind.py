"""Section 6: the host kind. Backfilled to PRIVATE_BUSINESS, set only by the admin on the business page, shown in the
institution portal, changing no permission."""
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from accounts.models import BusinessProfile, HostKind
from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from placements.tests.helpers import ON, api, make_business, make_day, make_member, make_programme, make_worker, sign_in_member
from programmes.tests.helpers import HASH_KEY


class BackfillMigrationTests(TransactionTestCase):
    """A business row made before the column existed reads PRIVATE_BUSINESS after the migration."""

    def test_existing_rows_are_private_businesses(self):
        executor = MigrationExecutor(connection)
        executor.migrate([("accounts", "0018_session_version")])
        old = executor.loader.project_state([("accounts", "0018_session_version")]).apps
        User = old.get_model("accounts", "User")
        Old = old.get_model("accounts", "BusinessProfile")
        user = User.objects.create(phone="+970599770001", role="BUSINESS", password="x")
        Old.objects.create(user=user, legal_name="قديمة", contact_name="ق", contact_phone="+970599770001",
                           verification_status="APPROVED")
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
        self.assertEqual(BusinessProfile.objects.get(legal_name="قديمة").host_kind, HostKind.PRIVATE_BUSINESS)
        BusinessProfile.objects.filter(legal_name="قديمة").delete()
        from accounts.models import User as CurrentUser
        CurrentUser.objects.filter(phone="+970599770001").delete()


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class HostKindTests(PanelBase):

    def setUp(self):
        super().setUp()
        self.business_user, self.bp = make_business("+970599770002", name="شركة النور")

    def test_default_and_admin_sets_it_with_audit(self):
        self.assertEqual(self.bp.host_kind, HostKind.PRIVATE_BUSINESS)
        self.sign_in()
        with ON:
            page = self.client.get(f"/ops/people/businesses/{self.bp.pk}/").content.decode()
            self.assertIn('name="host_kind"', page)
            r = self.client.post(f"/ops/people/businesses/{self.bp.pk}/", {"action": "host_kind", "host_kind": "COMPANY"})
            self.assertEqual(r.status_code, 302)
            self.bp.refresh_from_db()
            self.assertEqual(self.bp.host_kind, HostKind.COMPANY)
            event = AuditEvent.objects.get(action="business_host_kind_set")
            self.assertEqual((event.details["before"], event.details["after"]), ("PRIVATE_BUSINESS", "COMPANY"))
            r = self.client.post(f"/ops/people/businesses/{self.bp.pk}/", {"action": "host_kind", "host_kind": "NOPE"})
            self.assertEqual(r.status_code, 400)

    def test_the_business_cannot_set_it_through_its_profile(self):
        with ON:
            r = api(self.business_user).patch("/api/v1/businesses/profile/", {"host_kind": "COMPANY"}, format="json")
            self.assertIn(r.status_code, (200, 400))
            self.bp.refresh_from_db()
            self.assertEqual(self.bp.host_kind, HostKind.PRIVATE_BUSINESS)
            self.assertNotIn("host_kind", api(self.business_user).get("/api/v1/businesses/profile/").json())

    def test_portal_table_shows_it_only_when_on(self):
        programme = make_programme()
        worker = make_worker("+970599770003")
        import datetime
        from django.utils import timezone
        make_day(programme, self.bp, worker, timezone.localdate() - datetime.timedelta(days=2))
        member = make_member(programme)
        sign_in_member(self.client, member)
        self.assertNotIn("نوع الجهة المستضيفة", self.client.get(reverse("programmes:businesses")).content.decode())
        self.bp.host_kind = HostKind.MUNICIPALITY
        self.bp.save(update_fields=["host_kind"])
        with ON:
            page = self.client.get(reverse("programmes:businesses")).content.decode()
            self.assertIn("نوع الجهة المستضيفة", page)
            self.assertIn("بلدية", page)
