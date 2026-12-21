"""Part 5 API (the business's support payments, the admin's «لم أستلمها» items) and part 6 commands."""
import datetime
import tempfile
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import Role, User
from audit.models import AuditEvent
from programmes import ledger as L
from programmes import services
from programmes.models import EligibleWorker, Institution, InstitutionMember, MemberRole, Programme, ProgrammeBusiness
from programmes.tests.helpers import (
    HASH_KEY, make_business, make_day, make_member, make_programme, make_worker, saturday_on_or_before,
)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class SupportPaymentApiTests(APITestCase):

    def setUp(self):
        start = saturday_on_or_before(timezone.localdate()) - datetime.timedelta(days=7)
        self.programme = make_programme(start=start)
        self.biz_user, self.biz = make_business("+970599400001")
        self.other_user, _ = make_business("+970599400002")
        services.add_business(self.programme, self.biz, start)
        make_day(self.programme, self.biz, make_worker("+970599400003"), start, "VERIFIED_PAID", "WORKER_ACK")
        finance = make_member(self.programme, MemberRole.FINANCE, email="f@example.org")
        self.payment = L.record_payment(self.programme, start, self.biz.pk, "TRX-9", finance.user)
        self.admin = User.objects.create_user("+970599400009", "P@ss1234", role=Role.ADMIN, is_staff=True)

    def test_business_lists_and_confirms(self):
        self.client.force_authenticate(user=self.biz_user)
        rows = self.client.get(reverse("support-payment-list")).data
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["institution"], row["week_number"], row["amount"], row["amount_display"],
                          row["reference"], row["status"]), ("جمعية الأمل", 1, 2500, "٢٥ ₪", "TRX-9", "PENDING"))
        r = self.client.post(reverse("support-payment-confirm", args=[self.payment.pk]))
        self.assertEqual((r.status_code, r.data["status"]), (200, "CONFIRMED"))
        self.assertEqual(self.client.post(reverse("support-payment-not-received", args=[self.payment.pk])).status_code, 409)

    def test_other_business_and_worker_cannot(self):
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(self.client.get(reverse("support-payment-list")).data, [])
        self.assertEqual(self.client.post(reverse("support-payment-confirm", args=[self.payment.pk])).status_code, 404)
        self.client.force_authenticate(user=make_worker("+970599400004"))
        self.assertEqual(self.client.get(reverse("support-payment-list")).status_code, 403)

    def test_not_received_opens_an_admin_item(self):
        self.client.force_authenticate(user=self.biz_user)
        self.client.post(reverse("support-payment-not-received", args=[self.payment.pk]))
        self.client.force_authenticate(user=self.admin)
        items = self.client.get(reverse("admin-support-payments")).data
        self.assertEqual([i["id"] for i in items], [str(self.payment.pk)])
        r = self.client.post(reverse("admin-support-payment-resolve", args=[self.payment.pk]), {"notes": "تواصلنا"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="support_payment_issue_resolved").exists())
        self.client.force_authenticate(user=self.biz_user)
        self.assertEqual(self.client.get(reverse("admin-support-payments")).status_code, 403)

    def test_admin_item_fields_and_resolve_rules(self):
        """«مشاكل دفعات الدعم» on both apps reads these keys; closing needs notes, happens once, and leaves the
        payment itself as finance recorded it."""
        resolve = reverse("admin-support-payment-resolve", args=[self.payment.pk])
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(self.client.post(resolve, {"notes": "مبكر"}).status_code, 404)  # still PENDING
        self.client.force_authenticate(user=self.biz_user)
        self.client.post(reverse("support-payment-not-received", args=[self.payment.pk]))
        self.client.force_authenticate(user=self.admin)
        item = self.client.get(reverse("admin-support-payments")).data[0]
        self.assertEqual((item["business"], item["institution"], item["programme"], item["amount"],
                          item["amount_display"], item["status"], item["resolved_at"], item["resolution_notes"]),
                         (self.biz.legal_name, "جمعية الأمل", self.programme.name, 2500, "٢٥ ₪", "NOT_RECEIVED",
                          None, ""))
        self.assertIsNotNone(item["responded_at"])
        self.assertEqual(self.client.post(resolve, {"notes": "  "}).status_code, 400)
        r = self.client.post(resolve, {"notes": " تواصلنا مع الطرفين "})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["id"], str(self.payment.pk))
        self.assertEqual(self.client.post(resolve, {"notes": "مرة ثانية"}).status_code, 409)
        item = self.client.get(reverse("admin-support-payments")).data[0]
        self.assertEqual((item["resolved_at"], item["resolution_notes"]), (r.data["resolved_at"], "تواصلنا مع الطرفين"))
        self.payment.refresh_from_db()
        self.assertEqual((self.payment.amount, self.payment.reference, self.payment.business_status),
                         (2500, "TRX-9", "NOT_RECEIVED"))


    def test_open_items_come_before_resolved_ones(self):
        """Open first even when the closed one was recorded later: PostgreSQL would otherwise put nulls last."""
        start = self.programme.start_date
        second_user, second = make_business("+970599400005")
        services.add_business(self.programme, second, start)
        make_day(self.programme, second, make_worker("+970599400006"), start, "VERIFIED_PAID", "WORKER_ACK")
        finance = self.programme.institution.members.get().user
        later = L.record_payment(self.programme, start, second.pk, "TRX-10", finance)
        for user, payment in ((self.biz_user, self.payment), (second_user, later)):
            self.client.force_authenticate(user=user)
            self.client.post(reverse("support-payment-not-received", args=[payment.pk]))
        self.client.force_authenticate(user=self.admin)
        self.client.post(reverse("admin-support-payment-resolve", args=[later.pk]), {"notes": "حُلّت"})
        items = self.client.get(reverse("admin-support-payments")).data
        self.assertEqual([(i["id"], i["resolved_at"] is None) for i in items],
                         [(str(self.payment.pk), True), (str(later.pk), False)])

@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class CommandTests(APITestCase):

    def cmd(self, *args):
        out = StringIO()
        call_command(*args, stdout=out)
        return out.getvalue()

    def test_full_setup_is_audited_and_prints_no_password(self):
        self.cmd("create_institution", "--name", "جمعية", "--kind", "NGO")
        institution = Institution.objects.get()
        today = timezone.localdate()
        self.cmd("create_programme", "--institution", str(institution.pk), "--name", "برنامج", "--start", today.isoformat(),
                 "--end", (today + datetime.timedelta(days=27)).isoformat(), "--reference-wage", "5000",
                 "--support-per-day", "2500", "--support-cap", "3000", "--budget", "100000", "--weekly-cap", "5",
                 "--method", "تعويض أسبوعي")
        programme = Programme.objects.get()
        self.assertEqual((programme.support_rate, programme.weekly_days_cap_per_business), (2500, 5))
        out = self.cmd("create_institution_member", "--institution", str(institution.pk), "--name", "م",
                       "--email", "m@example.org", "--role", "MANAGER")
        self.assertIn("/org/set-password/", out)
        self.assertNotIn("password:", out.lower())
        self.assertFalse(InstitutionMember.objects.get().user.has_usable_password())
        _, business = make_business("+970599410001")
        self.cmd("add_programme_business", "--programme", str(programme.pk), "--business", str(business.pk))
        self.assertTrue(ProgrammeBusiness.objects.filter(programme=programme, business=business).exists())
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False) as f:
            f.write("phone,ref\n0599410002,R1\n0599 410 003,R2\n")
        out = self.cmd("import_eligible_workers", "--programme", str(programme.pk), "--csv", f.name)
        self.assertNotIn("0599410002", out)
        self.assertIn("numbers cleaned up (spaces, dashes, Arabic digits) 1.", out)
        self.assertEqual(EligibleWorker.objects.count(), 2)
        actions = set(AuditEvent.objects.values_list("action", flat=True))
        self.assertTrue({"institution_created", "programme_created", "institution_member_created",
                         "programme_business_added", "eligible_workers_imported"} <= actions)

    def test_bad_programme_refused(self):
        institution = Institution.objects.create(name="x")
        today = timezone.localdate()
        with self.assertRaises(CommandError):
            self.cmd("create_programme", "--institution", str(institution.pk), "--name", "ب", "--start", today.isoformat(),
                     "--end", (today - datetime.timedelta(days=1)).isoformat(), "--reference-wage", "1",
                     "--support-per-day", "1", "--support-cap", "1", "--budget", "1", "--method", "m")
