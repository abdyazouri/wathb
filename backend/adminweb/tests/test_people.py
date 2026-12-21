"""«الناس» in the admin web panel: the lists (search, filters, pages), what is shown (no more than the app), every
action through the same functions as the app's API (the same audit event, with the same fields), and the confirmation
with the person's name before an action that cannot simply be undone (a refresh or a second press does nothing)."""
from django.test import override_settings
from rest_framework.test import APIClient

from accounts.models import BusinessProfile, Role, VerificationStatus, WorkerProfile
from adminweb.tests.helpers import PanelBase
from assignments.models import Assignment
from audit.models import AuditEvent
from notifications.models import Notification
from wages.models import WageObligationStatus
from wages.tests.test_wages import make_business, make_job_and_assignment, make_obligation, make_user

FIELDS = ("actor_id", "action", "model_name", "object_id", "details")


def worker(phone, name="سامي حسن", verified=False, city="غزة", **extra):
    user = make_user(phone, Role.WORKER, is_verified=verified)
    return WorkerProfile.objects.create(user=user, full_name=name, location_city=city, skills=["بناء"],
                                        experience_summary="سرّ لا يظهر", **extra)


def business(phone, name="مخبز الأمل", status=VerificationStatus.PENDING, **extra):
    user = make_user(phone, Role.BUSINESS, email=f"{phone[-4:]}@example.com")
    return BusinessProfile.objects.create(user=user, legal_name=name, contact_name="أم أحمد", contact_phone="0599000100",
                                          verification_status=status, location_city="خان يونس", **extra)


class PeopleBase(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def events(self, action):
        return list(AuditEvent.objects.filter(action=action).order_by("timestamp").values(*FIELDS, "ip_address"))

    def assertSameEvent(self, action):
        """The app's and the panel's events for one action: the same fields, an address on both or on neither."""
        app, web = self.events(action)
        self.assertEqual({k: app[k] for k in FIELDS}, {k: web[k] for k in FIELDS})
        self.assertEqual(app["ip_address"] is None, web["ip_address"] is None)

    def ask(self, url, **body):
        """The first press: the question, and its one-time token."""
        r = self.client.post(url, body)
        self.assertEqual(r.status_code, 200)
        return r, r.context["ask"]["token"]


class WorkerListTests(PeopleBase):
    URL = "/ops/people/workers/"

    def test_search_filter_and_pages(self):
        worker("+970599100001", "سامي حسن", verified=True)
        worker("+970599100002", "ليلى خالد")
        for n in range(30):
            worker(f"+97059920{n:04d}", f"عامل {n}")
        names = lambda q: [r["name"] for r in self.client.get(self.URL + q).context["rows"]]
        self.assertEqual(names("?q=ليلى"), ["ليلى خالد"])
        self.assertEqual(names("?q=0599100001"), ["سامي حسن"])  # the number as people type it
        self.assertEqual(names("?verified=yes"), ["سامي حسن"])
        self.assertNotIn("سامي حسن", names("?verified=no"))
        r = self.client.get(self.URL)
        self.assertEqual(len(r.context["rows"]), 25)
        self.assertEqual(r.context["next_url"], "?page=2")
        self.assertEqual(len(self.client.get(self.URL + "?page=2").context["rows"]), 7)
        from urllib.parse import parse_qs
        next_url = self.client.get(self.URL + "?verified=no&q=عامل").context["next_url"]
        self.assertEqual(parse_qs(next_url[1:]), {"q": ["عامل"], "verified": ["no"], "page": ["2"]})  # filters kept

    def test_no_more_than_the_app_shows(self):
        worker("+970599100001", "سامي حسن", wage_wallet="+970569000001")
        r = self.client.get(self.URL)
        for shown in ("سامي حسن", "0599100001", "غزة", "غير موثّق"):
            self.assertContains(r, shown)
        r = self.client.get(r.context["rows"][0]["url"])
        for hidden in ("سرّ لا يظهر", "بناء", "0569000001", "+970599100001"):
            self.assertNotContains(r, hidden)
        self.assertTrue(AuditEvent.objects.filter(action="admin_web_view", object_id="worker").exists())

    def test_the_nav_and_the_tabs(self):
        r = self.client.get("/ops/people/")
        self.assertEqual(r["Location"], "/ops/people/workers/")
        r = self.client.get(self.URL)
        self.assertContains(r, 'href="/ops/people/workers/" aria-current="page"')
        self.assertContains(self.client.get(self.URL + "?lang=en"), "Not verified")


class WorkerActionTests(PeopleBase):
    def setUp(self):
        super().setUp()
        self.profile = worker("+970599100001", "سامي حسن")
        self.url = f"/ops/people/workers/{self.profile.pk}/"

    def test_verify_as_the_app_does(self):
        r = self.client.post(self.url, {"action": "verify"})
        self.assertEqual(r["Location"], self.url)
        self.assertTrue(WorkerProfile.objects.get(pk=self.profile.pk).user.is_verified)
        self.assertContains(self.client.get(self.url), "تم توثيق سامي حسن.")
        self.assertNotContains(self.client.get(self.url), "تم توثيق سامي حسن.")  # said once
        other = worker("+970599100002", "ليلى")
        self.api.patch(f"/api/v1/admin/workers/{other.pk}/verify/", {"action": "verify"}, format="json")
        AuditEvent.objects.filter(action="worker_verified", object_id=str(other.pk)).update(object_id=str(self.profile.pk))
        self.assertSameEvent("worker_verified")
        r = self.client.post(self.url, {"action": "verify"})  # a stale page: already verified
        self.assertEqual(AuditEvent.objects.filter(action="worker_verified").count(), 2)
        self.assertContains(self.client.get(r["Location"]), "تغيّرت الحالة")

    def test_suspend_asks_with_the_name_then_once(self):
        self.profile.user.is_verified = True
        self.profile.user.save()
        r, token = self.ask(self.url, action="suspend")
        self.assertContains(r, "هل تريد إيقاف سامي حسن؟")
        self.assertTrue(WorkerProfile.objects.get(pk=self.profile.pk).user.is_verified)  # asked, nothing done
        r = self.client.post(self.url, {"action": "suspend", "confirm": "1", "token": token})
        self.assertEqual(r["Location"], self.url)
        self.assertFalse(WorkerProfile.objects.get(pk=self.profile.pk).user.is_verified)
        self.profile.user.is_verified = True
        self.profile.user.save()
        r = self.client.post(self.url, {"action": "suspend", "confirm": "1", "token": token})  # a refresh
        self.assertTrue(WorkerProfile.objects.get(pk=self.profile.pk).user.is_verified)
        self.assertContains(self.client.get(r["Location"]), "تم هذا الإجراء من قبل")
        r = self.client.post(self.url, {"action": "suspend", "confirm": "1", "token": "made-up"})
        self.assertTrue(WorkerProfile.objects.get(pk=self.profile.pk).user.is_verified)
        self.api.patch(f"/api/v1/admin/workers/{self.profile.pk}/verify/", {"action": "suspend"}, format="json")
        self.assertSameEvent("worker_suspended")

    def test_a_temporary_password_shown_once_and_never_kept(self):
        r, token = self.ask(self.url, action="reset")
        self.assertContains(r, "إعادة تعيين كلمة مرور سامي حسن؟")
        old = self.profile.user.password
        r = self.client.post(self.url, {"action": "reset", "confirm": "1", "token": token})
        self.assertEqual(r.status_code, 200)
        password = r.context["temporary_password"]
        self.assertContains(r, password)
        user = WorkerProfile.objects.get(pk=self.profile.pk).user
        self.assertTrue(user.check_password(password) and user.must_change_password and user.password != old)
        self.assertNotIn(password, str(dict(self.client.session)))
        self.assertNotContains(self.client.get(self.url), password)
        again = self.client.post(self.url, {"action": "reset", "confirm": "1", "token": token})  # a refresh
        self.assertEqual(again.status_code, 302)
        self.assertTrue(WorkerProfile.objects.get(pk=self.profile.pk).user.check_password(password))
        self.api.post(f"/api/v1/admin/workers/{self.profile.pk}/reset-password/")
        self.assertSameEvent("password_reset_by_admin")


@override_settings(WAGE_WALLET_CHOICE_ENABLED=True)
class WorkerWalletTests(PeopleBase):
    def setUp(self):
        super().setUp()
        self.biz_user, self.biz = make_business("+970599100090")
        self.profile = worker("+970599100001", "سامي حسن", verified=True)
        _, self.done = make_job_and_assignment(self.biz, self.profile.user, wage_amount=8000)
        make_obligation(self.done, wage_amount=8000, obligation_status=WageObligationStatus.DUE)
        self.url = f"/ops/people/workers/{self.profile.pk}/"

    def change(self, assignment, **body):
        return self.client.post(self.url, {"action": "wallet", "assignment": str(assignment.pk), **body})

    def test_the_payable_assignments_and_the_frozen_wallet(self):
        r = self.client.get(self.url)
        [row] = r.context["payable"]
        self.assertEqual((row["job_title"], row["business"], row["wallet_line"]), ("Laborer", "Wages Co", "Jawwal Pay 0599100001"))
        self.assertContains(r, "PalPay")  # the choice is on: every provider

    def test_the_change_asks_with_the_name_and_writes_what_the_app_writes(self):
        r = self.change(self.done, provider="PALPAY", wallet="0569123987", note="")
        self.assertContains(r, "اكتب سبب التغيير.", status_code=400)
        r = self.change(self.done, provider="PALPAY", wallet="12", note="x")
        self.assertEqual(r.status_code, 400)
        r = self.change(self.done, provider="PALPAY", wallet="0569123987", note="اتصل العامل")
        self.assertContains(r, "تغيير محفظة أجر سامي حسن لمهمة «Laborer» إلى PalPay 0569123987؟")
        self.assertEqual(Assignment.objects.get(pk=self.done.pk).payee_wallet, "")  # asked, nothing changed
        fields = r.context["ask"]["fields"]
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(self.url, {"action": "wallet", "confirm": "1", "token": r.context["ask"]["token"],
                                            **fields})
        self.assertEqual(r["Location"], self.url)
        self.assertEqual(Assignment.objects.get(pk=self.done.pk).payee_wallet, "+970569123987")
        self.assertContains(self.client.get(self.url), "صارت محفظة الأجر: PalPay 0569123987")
        self.assertTrue(Notification.objects.filter(recipient=self.biz_user, notification_type="PAYEE_WALLET_CHANGED"))
        with self.captureOnCommitCallbacks(execute=True):
            self.api.post(f"/api/v1/admin/assignments/{self.done.pk}/payee-wallet/",
                          {"provider": "PALPAY", "wallet": "0569123987", "note": "اتصل العامل"}, format="json")
        app, web = self.events("payee_wallet_changed_by_admin")[::-1]
        # The app's change came second, so its "before" is the panel's "after"; every other field is the same.
        web["details"]["provider_before"], web["details"]["wallet_last4_before"] = "PALPAY", "3987"
        self.assertEqual({k: app[k] for k in FIELDS}, {k: web[k] for k in FIELDS})
        self.assertTrue(app["ip_address"] and web["ip_address"])

    def test_a_confirmation_for_other_values_does_nothing(self):
        r = self.change(self.done, provider="PALPAY", wallet="0569123987", note="اتصل العامل")
        r = self.client.post(self.url, {"action": "wallet", "confirm": "1", "token": r.context["ask"]["token"],
                                        **{**r.context["ask"]["fields"], "wallet": "0569999999"}})
        self.assertEqual(Assignment.objects.get(pk=self.done.pk).payee_wallet, "")
        self.assertFalse(AuditEvent.objects.filter(action="payee_wallet_changed_by_admin").exists())

    def test_a_wage_declared_meanwhile_stops_it(self):
        r = self.change(self.done, provider="PALPAY", wallet="0569123987", note="اتصل العامل")
        self.done.wage_obligation.status = WageObligationStatus.AWAITING_ACK
        self.done.wage_obligation.save(update_fields=["status"])
        r = self.client.post(self.url, {"action": "wallet", "confirm": "1", "token": r.context["ask"]["token"],
                                        **r.context["ask"]["fields"]})
        self.assertContains(r, "أُعلن دفع هذا الأجر", status_code=400)
        self.assertEqual(Assignment.objects.get(pk=self.done.pk).payee_wallet, "")

    @override_settings(WAGE_WALLET_CHOICE_ENABLED=False)
    def test_only_jawwal_pay_while_the_choice_is_off(self):
        r = self.client.get(self.url)
        self.assertEqual(r.context["providers"], [("JAWWAL_PAY", "Jawwal Pay")])
        self.assertNotContains(r, "PalPay")


class BusinessListTests(PeopleBase):
    URL = "/ops/people/businesses/"

    def test_search_filter_and_what_is_shown(self):
        business("+970599300001", "مخبز الأمل", registration_number="REG-77")
        business("+970599300002", "ورشة النور", status=VerificationStatus.APPROVED)
        names = lambda q: [r["name"] for r in self.client.get(self.URL + q).context["rows"]]
        self.assertEqual(names("?status=APPROVED"), ["ورشة النور"])
        self.assertEqual(names("?q=الأمل"), ["مخبز الأمل"])
        self.assertEqual(names("?q=0599300002"), ["ورشة النور"])
        r = self.client.get(self.URL)
        for shown in ("مخبز الأمل", "معلق", "0001@example.com", "خان يونس"):
            self.assertContains(r, shown)
        for hidden in ("REG-77", "0599300001", "أم أحمد"):  # on the business's own page, as in the app
            self.assertNotContains(r, hidden)


class BusinessActionTests(PeopleBase):
    def setUp(self):
        super().setUp()
        self.bp = business("+970599300001", "مخبز الأمل", registration_number="REG-77", support_wallet="+970599777777")
        self.url = f"/ops/people/businesses/{self.bp.pk}/"

    def status(self):
        return BusinessProfile.objects.get(pk=self.bp.pk).verification_status

    def test_the_page_shows_what_the_app_shows(self):
        r = self.client.get(self.url)
        for shown in ("مخبز الأمل", "REG-77", "أم أحمد", "0599000100", "0001@example.com", "معلق"):
            self.assertContains(r, shown)
        for hidden in ("0599777777", "+970599300001"):
            self.assertNotContains(r, hidden)
        self.assertEqual([c["action"] for c in r.context["choices"]], ["approve", "reject"])

    def test_approve_then_suspend_with_a_reason_and_the_name(self):
        self.assertEqual(self.client.post(self.url, {"action": "approve"})["Location"], self.url)
        self.assertEqual(self.status(), "APPROVED")
        self.assertTrue(BusinessProfile.objects.get(pk=self.bp.pk).user.is_verified)
        self.assertEqual([c["action"] for c in self.client.get(self.url).context["choices"]], ["suspend"])
        self.assertContains(self.client.post(self.url, {"action": "suspend"}), "اكتب السبب.", status_code=400)
        r, token = self.ask(self.url, action="suspend", reason="شكوى متكررة")
        self.assertContains(r, "هل تريد إيقاف مخبز الأمل؟")
        self.assertEqual(self.status(), "APPROVED")
        self.client.post(self.url, {"action": "suspend", "confirm": "1", "token": token, "reason": "شكوى متكررة"})
        self.assertEqual(self.status(), "SUSPENDED")
        self.assertEqual(BusinessProfile.objects.get(pk=self.bp.pk).suspension_reason, "شكوى متكررة")
        self.assertEqual([c["label"] for c in self.client.get(self.url).context["choices"]], ["إعادة التفعيل"])
        other = business("+970599300002", "ورشة", status=VerificationStatus.APPROVED)
        self.api.patch(f"/api/v1/admin/businesses/{other.pk}/verify/", {"action": "suspend", "reason": "شكوى متكررة"},
                       format="json")
        AuditEvent.objects.filter(action="business_suspended", object_id=str(other.pk)).update(object_id=str(self.bp.pk))
        self.assertSameEvent("business_suspended")

    def test_reject_asks_and_a_stale_action_changes_nothing(self):
        r, token = self.ask(self.url, action="reject", reason="مستندات ناقصة")
        self.assertContains(r, "هل تريد رفض مخبز الأمل؟")
        self.client.post(self.url, {"action": "reject", "confirm": "1", "token": token, "reason": "مستندات ناقصة"})
        self.assertEqual(self.status(), "REJECTED")
        r = self.client.post(self.url, {"action": "suspend", "reason": "x"})  # not offered for a rejected business
        self.assertContains(self.client.get(r["Location"]), "تغيّرت الحالة")
        self.assertEqual(self.status(), "REJECTED")
        self.assertEqual(AuditEvent.objects.get(action="business_rejected").details, {"reason": "مستندات ناقصة"})

    def test_approve_writes_what_the_app_writes(self):
        self.client.post(self.url, {"action": "approve"})
        other = business("+970599300002", "ورشة")
        self.api.patch(f"/api/v1/admin/businesses/{other.pk}/verify/", {"action": "approve"}, format="json")
        AuditEvent.objects.filter(action="business_approved", object_id=str(other.pk)).update(object_id=str(self.bp.pk))
        self.assertSameEvent("business_approved")

    def test_reset_password(self):
        r, token = self.ask(self.url, action="reset")
        self.assertContains(r, "إعادة تعيين كلمة مرور مخبز الأمل؟")
        r = self.client.post(self.url, {"action": "reset", "confirm": "1", "token": token})
        self.assertTrue(BusinessProfile.objects.get(pk=self.bp.pk).user.check_password(r.context["temporary_password"]))
        self.api.post(f"/api/v1/admin/businesses/{self.bp.pk}/reset-password/")
        self.assertSameEvent("password_reset_by_admin")

    def test_signed_out_nothing_happens(self):
        self.client.post("/ops/logout/")
        r = self.client.post(self.url, {"action": "approve"})
        self.assertEqual(r["Location"], "/ops/login/")
        self.assertEqual(self.status(), "PENDING")
        self.assertEqual(self.client.get("/ops/people/businesses/999999/")["Location"], "/ops/login/")
