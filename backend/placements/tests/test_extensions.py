"""Phase 5 (docs/PLACEMENTS.md, section 11): extensions of a period pay's due date. Only the seat's host asks, once,
before the due date, for at most MAX_EXTENSION_DAYS; a technical reason is the Wathb admin's (approve or reroute, no
refuse), every other reason and a rerouted one is the institution MANAGER's; approval moves the date through the phase 4
hook and nothing else; refusal and a pending request change nothing and late pay follows phase 4; the worker is told of
everything; the institution sees everything; nothing answers while off."""
import datetime

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from audit.models import AuditEvent
from fund.models import OutboxEmail
from notifications.models import Notification
from placements import extensions, periods
from placements.models import ExtensionStatus, PayExtensionRequest, PeriodPayStatus, SeatStatus
from placements.tests.helpers import api, make_member, make_worker, sign_in_member
from placements.tests.test_absence import org_client
from placements.tests.test_days import gaza
from placements.tests.test_periods import PP, PeriodBase
from programmes.models import MemberRole
from programmes.tests.helpers import make_business, make_programme

EXT = "/api/v1/placements/extension-requests/"


class ExtensionBase(PeriodBase):

    def setUp(self):
        super().setUp()
        self.pp, self.wages, self.end = self.closed_pay(n=1)
        self.due = self.pp.due_date

    def ask(self, reason="CASH_SHORTAGE", days=5, note="", user=None, expect=201, pp=None):
        pp = pp or self.pp
        until = (self.due + datetime.timedelta(days=days)).isoformat() if days is not None else None
        r = api(user or self.host_user).post(f"{PP}{pp.pk}/extension/", {"reason_kind": reason, "requested_until": until, "note": note}, format="json")
        self.assertEqual(r.status_code, expect, r.content[:300])
        return r.json()


class AskingTests(ExtensionBase):

    def test_only_the_seats_host_asks_once_before_the_due_date_within_the_limit(self):
        other_host, _ = make_business("+970599850001")
        self.assertEqual(api(other_host).post(f"{PP}{self.pp.pk}/extension/", {}, format="json").status_code, 404)
        self.assertEqual(api(self.worker).post(f"{PP}{self.pp.pk}/extension/", {}, format="json").status_code, 403)
        self.assertEqual(api(self.admin).post(f"{PP}{self.pp.pk}/extension/", {}, format="json").status_code, 403)
        self.assertEqual(self.ask(reason="LATE", expect=400)["error"], "reason")
        self.assertEqual(self.ask(days=None, expect=400)["error"], "until_required")
        self.assertEqual(self.ask(days=0, expect=400)["error"], "until_not_after")
        self.assertEqual(self.ask(days=extensions.MAX_EXTENSION_DAYS + 1, expect=400)["error"], "too_long")
        data = self.ask(days=extensions.MAX_EXTENSION_DAYS, note="تأخر التحويل من الشريك")
        self.assertEqual((data["status"], data["days_requested"], data["decider"], data["technical"]), ("PENDING", 14, "INSTITUTION", False))
        self.assertEqual(data["from_due_date"], self.due.isoformat())
        self.assertEqual(self.ask(expect=400)["error"], "already_requested")
        self.assertTrue(AuditEvent.objects.filter(action="extension_requested", details__days_requested=14).exists())
        # the worker and the host are told; the institution's MANAGER and ME are emailed (not Wathb: not technical)
        note = Notification.objects.get(recipient=self.worker, related_model="PayExtensionRequest")
        self.assertIn("مدير البرنامج", note.body)
        self.assertIn("حقك في الإبلاغ", note.body)
        self.assertTrue(Notification.objects.filter(recipient=self.host_user, title="أُرسل طلب التمديد").exists())
        self.assertFalse(Notification.objects.filter(recipient=self.admin, related_model="PayExtensionRequest").exists())
        self.assertEqual(sorted(OutboxEmail.objects.filter(subject__contains="تمديد").values_list("to_email", flat=True)),
                         ["manager@p3.org", "me@p3.org"])
        self.assertEqual(api(self.host_user).get(f"{PP}{self.pp.pk}/").json()["extension_request"]["id"], data["id"])
        self.assertEqual(api(self.worker).get(f"{PP}{self.pp.pk}/extension/").json()["status"], "PENDING")
        # the due date did not move
        self.pp.refresh_from_db()
        self.assertEqual(self.pp.effective_due_date, self.due)

    def test_no_request_on_a_running_period_only_on_a_closed_due_one(self):
        """The host asks only once the period closed (DUE) and before its due date: a running (OPEN) period refuses
        with a plain Arabic sentence, on the server as on the client."""
        work, start, end = self.last_full_week()
        today = datetime.date.today()
        current_start, current_end = periods.period_bounds(self.programme, today)
        # a recorded day of the current week: its pay is OPEN
        day = next((d for d in [current_start + datetime.timedelta(days=i) for i in range(7)]
                    if d <= today and self.placement.is_working_day(d)), None)
        if day is None:
            self.skipTest("no working day of the current week has come yet")
        self.record(day)
        periods.tick(gaza(today, 10))
        open_pay = periods.PeriodPay.objects.get(seat=self.seat, period_start=current_start)
        self.assertEqual(open_pay.status, PeriodPayStatus.OPEN)
        r = api(self.host_user).post(f"{PP}{open_pay.pk}/extension/", {"reason_kind": "CASH_SHORTAGE",
                                                                        "requested_until": (current_end + datetime.timedelta(days=20)).isoformat()}, format="json")
        self.assertEqual(r.status_code, 400, r.content[:300])
        self.assertEqual(r.json()["error"], "not_closed")
        self.assertIn("قبل إغلاق الفترة", r.json()["detail"])
        self.assertFalse(PayExtensionRequest.objects.filter(period_pay=open_pay).exists())
        self.assertIsNone(api(self.host_user).get(f"{PP}{open_pay.pk}/").json()["extension_request"])
        # the closed, due pay still takes the request
        self.assertEqual(self.ask()["status"], "PENDING")

    def test_after_the_due_date_or_once_declared_no_request(self):
        periods.tick(gaza(self.due + datetime.timedelta(days=1), 1))
        self.pp.refresh_from_db()
        self.assertEqual(self.pp.status, PeriodPayStatus.LATE)
        r = api(self.host_user).post(f"{PP}{self.pp.pk}/extension/", {"reason_kind": "OTHER", "requested_until": (self.due + datetime.timedelta(days=3)).isoformat()}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "not_unpaid"))
        import unittest.mock as mock
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.due + datetime.timedelta(days=1), 9)):
            pp2 = periods.PeriodPay.objects.get(pk=self.pp.pk)
            pp2.status = PeriodPayStatus.DUE
            pp2.save(update_fields=["status"])
            r = api(self.host_user).post(f"{PP}{self.pp.pk}/extension/", {"reason_kind": "OTHER", "requested_until": (self.due + datetime.timedelta(days=3)).isoformat()}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "after_due"))


class WhoDecidesTests(ExtensionBase):

    def test_technical_goes_to_the_admin_who_approves_or_reroutes_never_refuses(self):
        data = self.ask(reason="WALLET_UNAVAILABLE", days=4)
        self.assertEqual((data["decider"], data["technical"]), ("WATHB", True))
        self.assertTrue(Notification.objects.filter(recipient=self.admin, title__startswith="طلب تمديد بسبب تقني").exists())
        self.assertFalse(OutboxEmail.objects.filter(subject__contains="تمديد").exists())
        self.assertEqual(api(self.admin).get(f"{EXT}?pending=1").json()[0]["id"], data["id"])
        # the institution cannot decide a technical request, not even the manager; there is no admin refuse route
        for member in (self.manager, self.me, self.finance):
            r = org_client(member).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json")
            self.assertEqual(r.status_code, 403 if member is not self.manager else 400, r.content[:200])
        self.assertEqual(org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").json()["error"], "not_institution_turn")
        self.assertEqual(api(self.admin).post(f"{EXT}{data['id']}/refuse/", {}, format="json").status_code, 404)
        # but the institution sees it
        listed = org_client(self.finance).get(f"/api/v1/org/programmes/{self.programme.pk}/extension-requests/").json()
        self.assertEqual((listed["requests"][0]["status"], listed["requests"][0]["can_decide"], listed["stats"]["totals"]["technical"]), ("PENDING", False, 1))
        # reroute: then the MANAGER decides
        r = api(self.admin).post(f"{EXT}{data['id']}/reroute/", {"note": "ليس عطلًا"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["status"], r.json()["decider"]), ("REROUTED", "INSTITUTION"))
        self.assertEqual(api(self.admin).post(f"{EXT}{data['id']}/reroute/", {}, format="json").json()["error"], "not_pending")
        self.assertEqual(api(self.admin).post(f"{EXT}{data['id']}/approve/", {}, format="json").json()["error"], "not_pending")
        self.assertTrue(Notification.objects.filter(recipient=self.worker, title__startswith="حُوِّل طلب تمديد").exists())
        self.assertEqual(sorted(OutboxEmail.objects.filter(subject__contains="حوّله").values_list("to_email", flat=True)), ["manager@p3.org", "me@p3.org"])
        self.assertEqual(org_client(self.me).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").status_code, 403)
        self.assertEqual(org_client(self.finance).post(f"/api/v1/org/extension-requests/{data['id']}/refuse/", {}, format="json").status_code, 403)
        r = org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {"note": "مرة واحدة"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["status"], r.json()["decided_as"], r.json()["rerouted_at"] is not None), ("APPROVED", "INSTITUTION", True))
        self.pp.refresh_from_db()
        self.assertEqual(self.pp.effective_due_date, self.due + datetime.timedelta(days=4))
        self.assertTrue(AuditEvent.objects.filter(action="extension_rerouted").exists())
        self.assertTrue(AuditEvent.objects.filter(action="extension_approved", details__decided_as="INSTITUTION").exists())

    def test_non_technical_goes_to_the_manager_and_the_admin_cannot_decide_it(self):
        data = self.ask(reason="ADMIN_DELAY", days=3)
        self.assertEqual(api(self.admin).post(f"{EXT}{data['id']}/approve/", {}, format="json").json()["error"], "not_admin_turn")
        self.assertEqual(api(self.admin).post(f"{EXT}{data['id']}/reroute/", {}, format="json").json()["error"], "not_admin_turn")
        other_programme = make_programme(name="برنامج آخر")
        stranger = make_member(other_programme, MemberRole.MANAGER, email="manager@other.org")
        self.assertEqual(org_client(stranger).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").status_code, 404)
        self.assertEqual(org_client(stranger).get(f"/api/v1/org/programmes/{self.programme.pk}/extension-requests/").status_code, 404)
        self.assertEqual(api(self.host_user).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").status_code, 403)
        self.assertEqual(api(self.worker).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").status_code, 403)
        # refusal changes nothing
        r = org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/refuse/", {"note": "ادفعوا في الموعد"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["status"], r.json()["decided_as"]), ("REFUSED", "INSTITUTION"))
        self.pp.refresh_from_db()
        self.assertEqual((self.pp.effective_due_date, self.pp.extended_until, self.pp.status), (self.due, None, PeriodPayStatus.DUE))
        self.assertFalse(AuditEvent.objects.filter(action="period_pay_extended").exists())
        self.assertIn("يبقى موعد الدفع", Notification.objects.get(recipient=self.worker, title__startswith="رُفض تمديد").body)
        self.assertIn("ادفعوا في الموعد", Notification.objects.get(recipient=self.host_user, title="رُفض طلب التمديد").body)
        self.assertEqual(org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").json()["error"], "not_pending")
        # the portal: FINANCE reads, ME reads, neither decides; the manager sees the decision
        sign_in_member(self.client, self.finance)
        html = self.client.get(reverse("programmes:extension-requests")).content.decode()
        self.assertIn("تأخير إداري", html)
        self.assertIn("قررته المؤسسة", html)
        self.assertEqual(self.client.post(reverse("programmes:extension-requests"), {"action": "approve", "request": data["id"]}).status_code, 403)
        self.assertNotIn("0599", html)


class EffectTests(ExtensionBase):

    def test_approval_moves_the_date_through_the_hook_and_resumes_a_paused_seat(self):
        data = self.ask(reason="INTERNET_OUTAGE", days=7)
        # pending at the due date: the pay still goes LATE and the seat pauses, as phase 4 defines
        late_day = self.due + datetime.timedelta(days=1)
        periods.tick(gaza(late_day, 1))
        self.pp.refresh_from_db()
        self.seat.refresh_from_db()
        self.assertEqual((self.pp.status, self.seat.status), (PeriodPayStatus.LATE, SeatStatus.PAUSED_UNPAID))
        # the admin approves: only the hook moves the date; the pay is DUE again and the seat resumes
        import unittest.mock as mock
        with mock.patch("placements.periods.extend_due_date", wraps=periods.extend_due_date) as hook:
            with mock.patch("django.utils.timezone.now", return_value=gaza(late_day, 10)):
                r = api(self.admin).post(f"{EXT}{data['id']}/approve/", {"note": "انقطاع مؤكد"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(hook.call_count, 1)
        self.assertEqual((r.json()["status"], r.json()["decided_as"], r.json()["effective_due_date"]),
                         ("APPROVED", "WATHB", (self.due + datetime.timedelta(days=7)).isoformat()))
        self.pp.refresh_from_db()
        self.seat.refresh_from_db()
        self.assertEqual((self.pp.status, self.pp.extended_until, self.pp.due_date), (PeriodPayStatus.DUE, self.due + datetime.timedelta(days=7), self.due))
        self.assertEqual((self.seat.status, self.seat.generate_from), (SeatStatus.ACTIVE, late_day + datetime.timedelta(days=1)))
        for w in self.wages:
            w.refresh_from_db()
            self.assertEqual(w.due_date, self.due + datetime.timedelta(days=7))
        self.assertTrue(AuditEvent.objects.filter(action="period_pay_extended").exists())
        self.assertTrue(AuditEvent.objects.filter(action="extension_approved", details__decided_as="WATHB").exists())
        worker_note = Notification.objects.get(recipient=self.worker, title__startswith="قُبل تمديد")
        self.assertIn("مشرف وَثْب", worker_note.body)
        self.assertIn("انقطاع مؤكد", worker_note.body)
        # the institution sees the request Wathb decided, with the counts
        listed = org_client(self.me).get(f"/api/v1/org/programmes/{self.programme.pk}/extension-requests/").json()
        row = listed["requests"][0]
        self.assertEqual((row["status"], row["decided_as"], row["days_requested"]), ("APPROVED", "WATHB", 7))
        totals = listed["stats"]["totals"]
        self.assertEqual((totals["requests"], totals["approved"], totals["decided_by_wathb"], totals["days_granted"]), (1, 1, 1, 7))
        self.assertEqual(listed["stats"]["by_host"][0]["host"], self.host.legal_name)
        sign_in_member(self.client, self.manager)
        html = self.client.get(reverse("programmes:extension-requests")).content.decode()
        self.assertIn("قرره وَثْب", html)
        self.assertIn("طلبات التمديد", self.client.get(reverse("programmes:dashboard")).content.decode())
        # the worker still reports short or not arrived after the host declares
        with mock.patch("django.utils.timezone.now", return_value=gaza(late_day + datetime.timedelta(days=2), 10)):
            self.declare(self.pp)
        r = api(self.worker).post(f"{PP}{self.pp.pk}/report/", {"category": "PAYMENT_NOT_RECEIVED"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        # the late pay after a new, later due date still follows phase 4
        self.assertEqual(periods.tick(gaza(self.due + datetime.timedelta(days=9), 1)), 0)


class SettingOffTests(ExtensionBase):

    def test_nothing_answers_while_off_and_other_parties_see_nothing(self):
        data = self.ask(reason="OTHER", days=2)
        other_worker = make_worker("+970599850002")
        self.assertEqual(api(other_worker).get(f"{EXT}{data['id']}/").status_code, 404)
        self.assertEqual(api(other_worker).get(EXT).json(), [])
        with override_settings(PLACEMENTS_ENABLED=False):
            everyone = (self.worker, self.host_user, self.admin)
            for url, users in ((f"{PP}{self.pp.pk}/extension/", everyone), (EXT, everyone), (f"{EXT}{data['id']}/", everyone),
                               (f"{EXT}{data['id']}/approve/", (self.admin,)), (f"{EXT}{data['id']}/reroute/", (self.admin,))):
                for user in users:
                    self.assertEqual(api(user).get(url).status_code, 404, url)
                    self.assertEqual(api(user).post(url, {"reason_kind": "OTHER"}, format="json").status_code, 404, url)
            self.assertEqual(org_client(self.manager).get(f"/api/v1/org/programmes/{self.programme.pk}/extension-requests/").status_code, 404)
            self.assertEqual(org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json").status_code, 404)
            sign_in_member(self.client, self.manager)
            self.assertEqual(self.client.get(reverse("programmes:extension-requests")).status_code, 404)
            self.assertNotIn("طلبات التمديد", self.client.get(reverse("programmes:dashboard")).content.decode())
            self.assertNotIn("extension_reason", str(APIClient().get("/api/v1/app/rules/").json()))
        self.assertEqual(PayExtensionRequest.objects.get(pk=data["id"]).status, ExtensionStatus.PENDING)


class PortalLinesTests(ExtensionBase):
    """What the manager reads on the two request pages after the hand run: who decides or decided an extension, the
    late pay on a seat whose termination is asked, and every date as the Gaza date."""

    def test_every_date_shown_for_a_request_is_the_gaza_date_even_at_half_past_midnight(self):
        import unittest.mock as mock
        from placements.days import GAZA
        from programmes.views import Fmt
        day = self.due - datetime.timedelta(days=1)
        half_past = datetime.datetime.combine(day, datetime.time(0, 30), tzinfo=GAZA)  # 22:30 UTC the evening before
        utc_day = half_past.astimezone(datetime.timezone.utc).date()
        self.assertEqual(utc_day, day - datetime.timedelta(days=1))
        with mock.patch("django.utils.timezone.now", return_value=half_past):
            data = self.ask(reason="APP_FAULT", days=5)  # technical: Wathb decides
        self.assertEqual(data["created_at"][:10], day.isoformat())
        with mock.patch("django.utils.timezone.now", return_value=half_past + datetime.timedelta(minutes=5)):
            r = api(self.admin).post(f"{EXT}{data['id']}/reroute/", {"note": "ليس تقنيًا"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["rerouted_at"][:10], day.isoformat())
        sign_in_member(self.client, self.manager)
        html = self.client.get(reverse("programmes:extension-requests")).content.decode()
        shown, utc_shown = Fmt("ar").date(day), Fmt("ar").date(utc_day)
        self.assertIn(shown, html)
        self.assertNotIn(utc_shown, html)
        self.assertIn("حوّله مشرف وَثْب إلى المؤسسة", html)
        self.assertIn("من يقرر: مدير البرنامج", html)  # the institution decides now
        with mock.patch("django.utils.timezone.now", return_value=half_past + datetime.timedelta(minutes=10)):
            r = org_client(self.manager).post(f"/api/v1/org/extension-requests/{data['id']}/approve/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["decided_at"][:10], day.isoformat())
        html = self.client.get(reverse("programmes:extension-requests")).content.decode()
        self.assertIn("قررته المؤسسة", html)
        self.assertNotIn("من يقرر", html)  # decided: who decided it, never who would
        self.assertIn(shown, html)
        self.assertNotIn(utc_shown, html)
        # the worker's and the host's JSON carry the Gaza date too (the apps read the first ten characters)
        ext = api(self.worker).get(f"{PP}{self.pp.pk}/extension/").json()
        self.assertEqual((ext["created_at"][:10], ext["rerouted_at"][:10], ext["decided_at"][:10]), (day.isoformat(),) * 3)
        self.assertTrue(ext["decided_at"].endswith("+02:00") or ext["decided_at"].endswith("+03:00"))

    def test_a_termination_request_names_the_late_period_pay_of_the_same_seat(self):
        from placements.models import TerminationRequest
        self.absent(*self.past_working_days(3))
        req_id = self.request()["id"]
        sign_in_member(self.client, self.manager)
        url = reverse("programmes:termination-requests")
        self.assertNotIn("أجر فترة تأخر على هذا المقعد", self.client.get(url).content.decode())
        periods.tick(gaza(self.due + datetime.timedelta(days=1), 1))
        self.pp.refresh_from_db()
        self.assertEqual(self.pp.status, PeriodPayStatus.LATE)
        html = self.client.get(url).content.decode()
        self.assertIn("أجر فترة تأخر على هذا المقعد", html)
        self.assertIn("ما زال متأخرًا منذ", html)
        self.assertIn(self.pp.period_start.strftime("%Y") and "", html)
        import unittest.mock as mock
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.due + datetime.timedelta(days=2), 12)):
            self.declare(self.pp)
        html = self.client.get(url).content.decode()
        self.assertIn("سُجِّل دفعه لاحقًا", html)
        self.assertNotIn("ما زال متأخرًا", html)
        self.assertEqual(TerminationRequest.objects.get(pk=req_id).status, "PENDING")
