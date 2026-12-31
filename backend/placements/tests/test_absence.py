"""Phase 3 (docs/PLACEMENTS.md, section 9): absent days, excuses, termination requests, withdrawal, reopening.
A generated day with no attendance by the end of its hours is ABSENT once, gets no completion and no wage, and the
seat goes on; one excuse per absent day, seen by the host and the institution; the host asks to end a seat only at
the programme's threshold of consecutive unexcused absences and only a MANAGER of the institution decides; the
worker withdraws with a reason; an early end stops the days, keeps the recorded ones owed and frees the seat."""
import datetime
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from assignments import supported_days
from assignments.models import Assignment, AttendanceRecord, AttendanceStatus, CompletionRecord
from audit.models import AuditEvent
from fund.models import OutboxEmail
from jobs.models import JobListing
from notifications.models import Notification
from placements import absence, days, ending
from placements.models import PlacementAbsence, PlacementSeat, SeatStatus, TerminationRequest, TerminationRequestStatus
from placements.tests.helpers import MEMBER_PASSWORD, api, list_worker, make_admin, make_member, make_worker, sign_in_member
from placements.tests.test_days import DayBase, gaza
from programmes.models import MemberRole
from programmes.tests.helpers import make_business, make_day, make_programme
from wages.models import WageObligation, WageObligationStatus
from yawmiyati import cycle

SEATS = "/api/v1/placements/seats/"


def org_client(member):
    client = APIClient()
    login = client.post("/api/v1/org/auth/login/", {"email": member.user.email, "password": MEMBER_PASSWORD}, format="json")
    assert login.status_code == 200, login.content[:300]
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.json()['access']}")
    return client


class AbsenceBase(DayBase):
    """The seat accepted on the first working day after today (so the day the acceptance generates never ends its
    hours during the test run, whatever the time of day); past working days made on demand."""

    def setUp(self):
        super().setUp()
        self.first_day = self.working_day(1)
        self.accept(gaza(self.first_day, 9))
        self.manager = make_member(self.programme, MemberRole.MANAGER, email="manager@p3.org")
        self.me = make_member(self.programme, MemberRole.ME, email="me@p3.org")
        self.finance = make_member(self.programme, MemberRole.FINANCE, email="finance@p3.org")

    def past_working_days(self, n):
        """The last n working days of the placement before today, oldest first."""
        out, day = [], datetime.date.today() - datetime.timedelta(days=1)
        while len(out) < n:
            if self.placement.is_working_day(day):
                out.append(day)
            day -= datetime.timedelta(days=1)
        return list(reversed(out))

    def make_day(self, day):
        listing, _ = days.ensure_day(self.seat, day, gaza(day, 7))
        return Assignment.objects.get(job=listing)

    def absent(self, *dates):
        for day in dates:
            self.make_day(day)
        absence.mark_absences(gaza(max(dates), 16))
        return [PlacementAbsence.objects.get(seat=self.seat, work_date=d) for d in dates]

    def attend(self, day):
        task = self.make_day(day)
        AttendanceRecord.objects.create(assignment=task, submitted_by=self.worker, work_date=day, status=AttendanceStatus.SUBMITTED)
        return task

    def record(self, day):
        """A recorded day: attended, done, confirmed by the host; its wage PENDING until the period closes."""
        task = self.make_day(day)
        with mock.patch("django.utils.timezone.now", return_value=gaza(day, 9)):
            r = api(self.worker).post(f"/api/v1/assignments/{task.pk}/attendance/", {"work_date": day.isoformat()}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            r = api(self.worker).post(f"/api/v1/assignments/{task.pk}/completion/", {}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            r = api(self.host_user).patch(f"/api/v1/assignments/{task.pk}/completion/confirm/")
            self.assertEqual(r.status_code, 200, r.content[:300])
        return WageObligation.objects.get(assignment=task)

    def request(self, expect=201):
        r = api(self.host_user).post(f"{SEATS}{self.seat.pk}/termination-requests/", {"reason": "غياب متكرر"}, format="json")
        self.assertEqual(r.status_code, expect, r.content[:300])
        return r.json()


class AbsentDayTests(AbsenceBase):

    def test_a_day_turns_absent_once_creates_no_wage_or_completion_and_the_seat_goes_on(self):
        day = self.past_working_days(1)[0]
        task = self.make_day(day)
        self.assertEqual(absence.mark_absences(gaza(day, 14)), 0)  # the hours (08:00 to 15:00) are not over
        self.assertEqual(absence.mark_absences(gaza(day, 16)), 1)
        self.assertEqual(absence.mark_absences(gaza(day, 16)), 0)
        self.assertEqual(absence.mark_absences(gaza(day, 23)), 0)
        self.assertEqual(PlacementAbsence.objects.filter(seat=self.seat).count(), 1)
        self.assertEqual(AuditEvent.objects.filter(action="placement_day_absent").count(), 1)
        # the supported-day step opens no completion for it, so no wage can ever follow
        self.assertEqual(supported_days.open_completions(gaza(day, 16)), 0)
        cycle.run(gaza(day, 16))
        self.assertFalse(CompletionRecord.objects.filter(assignment=task).exists())
        self.assertFalse(WageObligation.objects.filter(assignment=task).exists())
        data = api(self.worker).get(f"{SEATS}{self.seat.pk}/days/").json()
        row = next(d for d in data["days"] if d["work_date"] == day.isoformat())
        self.assertEqual((row["state"], row["state_display"], row["absence"]["excused"]), ("ABSENT", "غائب", False))
        self.assertEqual(data["labels"]["ABSENT"], "غائب")
        # the seat goes on: still ACTIVE, the next day is generated as before
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        nxt = days.next_working_day(self.placement, self.first_day)
        self.assertTrue(days.ensure_day(self.seat, nxt, gaza(nxt, 7))[1])
        seat = api(self.host_user).get(f"{SEATS}{self.seat.pk}/").json()
        self.assertEqual((seat["days_absent"], seat["days_excused"], seat["end_reason"]), (1, 0, ""))
        # both sides are told; the worker is pointed to the excuse
        self.assertIn("أضفه من صفحة المقعد", Notification.objects.get(recipient=self.worker, notification_type="WORKER_ABSENCE").body)
        self.assertTrue(Notification.objects.filter(recipient=self.host_user, notification_type="WORKER_ABSENCE").exists())

    def test_an_attended_day_is_not_absent_and_an_ordinary_supported_day_opens_as_before(self):
        day = self.past_working_days(1)[0]
        task = self.attend(day)
        self.assertEqual(absence.mark_absences(gaza(day, 16)), 0)
        self.assertEqual(days.day_state(task), days.ATTENDED)
        # an ordinary supported day with no attendance still gets its completion opened at the end of the day
        daily = make_programme(start=datetime.date.today() - datetime.timedelta(days=30), weeks=10)
        other_user, other = make_business("+970599830001", name="مطعم")
        from programmes import services as programme_services
        programme_services.add_business(daily, other, joined_on=datetime.date.today() - datetime.timedelta(days=30))
        plain = make_day(daily, other, self.worker, day)
        self.assertEqual(supported_days.open_completions(gaza(day, 23)), 2)  # the ordinary day and the attended placement day
        self.assertTrue(CompletionRecord.objects.filter(assignment=plain).exists())
        self.assertTrue(CompletionRecord.objects.filter(assignment=task).exists())
        self.assertFalse(PlacementAbsence.objects.filter(assignment=plain).exists())


class ExcuseTests(AbsenceBase):

    def test_one_excuse_per_absent_day_seen_by_the_host_and_the_institution(self):
        a, = self.absent(self.past_working_days(1)[0])
        url = f"/api/v1/placements/absences/{a.pk}/excuse/"
        self.assertEqual(api(self.worker).post(url, {"kind": "LATE"}, format="json").status_code, 400)
        r = api(self.worker).post(url, {"kind": "ILLNESS", "note": "حمى"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["excused"], r.json()["excuse_kind_display"], r.json()["excuse_note"]), (True, "مرض", "حمى"))
        self.assertEqual(api(self.worker).post(url, {"kind": "OTHER"}, format="json").json()["error"], "already_excused")
        other = make_worker("+970599830002")
        self.assertEqual(api(other).post(url, {"kind": "OTHER"}, format="json").status_code, 404)
        self.assertEqual(api(self.host_user).post(url, {"kind": "OTHER"}, format="json").status_code, 403)
        self.assertTrue(AuditEvent.objects.filter(action="placement_day_excused").exists())
        # the host
        host_view = api(self.host_user).get(f"{SEATS}{self.seat.pk}/absences/").json()
        self.assertEqual(host_view["absences"][0]["excuse_note"], "حمى")
        self.assertEqual(host_view["unexcused_streak"], [])
        self.assertIn("حمى", Notification.objects.get(recipient=self.host_user, title__startswith="عذر عن غياب").body)
        day = api(self.host_user).get(f"{SEATS}{self.seat.pk}/days/").json()["days"][0]
        self.assertEqual((day["state"], day["state_display"]), ("EXCUSED", "غائب بعذر"))
        # the institution: the API and the page, under the pseudonym
        data = org_client(self.me).get(f"/api/v1/org/programmes/{self.programme.pk}/placements/").json()
        seat = data["placements"][0]["seat_rows"][0]
        self.assertEqual(seat["absences"][0]["excuse_kind"], "ILLNESS")
        self.assertNotIn("0599", str(data))
        sign_in_member(self.client, self.manager)
        html = self.client.get(reverse("programmes:placements")).content.decode()
        self.assertIn("مرض (حمى)", html)
        self.assertNotIn("0599", html)

    def test_an_excused_day_does_not_count_toward_the_threshold(self):
        d1, d2, d3, d4, d5 = self.past_working_days(5)
        absences = self.absent(d1, d2, d3, d4, d5)
        self.assertEqual(api(self.host_user).get(f"{SEATS}{self.seat.pk}/absences/").json()["unexcused_streak"],
                         [d.isoformat() for d in (d1, d2, d3, d4, d5)])
        api(self.worker).post(f"/api/v1/placements/absences/{absences[3].pk}/excuse/", {"kind": "SECURITY"}, format="json")
        view = api(self.host_user).get(f"{SEATS}{self.seat.pk}/absences/").json()
        self.assertEqual(view["unexcused_streak"], [d5.isoformat()])
        self.assertEqual((view["absence_threshold_days"], view["may_request_termination"]), (3, False))
        body = self.request(expect=400)
        self.assertEqual(body["error"], "below_threshold")
        self.assertIn("٣" if "٣" in body["detail"] else "3", body["detail"])


class TerminationRequestTests(AbsenceBase):

    def test_the_host_cannot_request_below_the_threshold_and_can_at_it(self):
        d1, d2, d3, d4 = self.past_working_days(4)
        self.attend(d1)
        self.absent(d2, d3)
        self.assertEqual(self.request(expect=400)["error"], "below_threshold")
        self.absent(d4)
        self.programme.absence_threshold_days = 4
        self.programme.save(update_fields=["absence_threshold_days"])
        self.assertEqual(self.request(expect=400)["error"], "below_threshold")  # the programme's own threshold
        self.programme.absence_threshold_days = 3
        self.programme.save(update_fields=["absence_threshold_days"])
        self.assertTrue(api(self.host_user).get(f"{SEATS}{self.seat.pk}/absences/").json()["may_request_termination"])
        body = self.request()
        self.assertEqual((body["status"], body["absent_days"]), ("PENDING", [d.isoformat() for d in (d2, d3, d4)]))
        self.assertEqual(self.request(expect=400)["error"], "request_pending")
        # the host ended nothing: the seat is still active and no endpoint of its own ends it
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        self.assertTrue(AuditEvent.objects.filter(action="termination_requested").exists())
        self.assertIn("يقرر فيه مدير البرنامج", Notification.objects.get(recipient=self.host_user, title=ending.HOST_REQUEST_SENT_TITLE).body)
        # the institution's MANAGER and ME members are emailed, under the pseudonym; FINANCE is not
        emails = OutboxEmail.objects.filter(kind="placements")
        self.assertEqual(sorted(emails.values_list("to_email", flat=True)), ["manager@p3.org", "me@p3.org"])
        self.assertIn("عامل", emails.first().body)
        self.assertNotIn("مهندسة", emails.first().body)
        self.assertNotIn("0599", emails.first().body)
        # the worker and the admin may see the request; another host may not
        self.assertEqual(api(self.worker).get(f"{SEATS}{self.seat.pk}/termination-requests/").json()[0]["status"], "PENDING")
        self.assertEqual(api(make_admin()).get(f"{SEATS}{self.seat.pk}/termination-requests/").status_code, 200)
        self.assertEqual(api(self.worker).post(f"{SEATS}{self.seat.pk}/termination-requests/", {}).status_code, 403)
        stranger_user, _ = make_business("+970599830003")
        self.assertEqual(api(stranger_user).get(f"{SEATS}{self.seat.pk}/termination-requests/").status_code, 404)

    def test_only_a_manager_of_the_right_institution_decides(self):
        self.absent(*self.past_working_days(3))
        req_id = self.request()["id"]
        approve = f"/api/v1/org/termination-requests/{req_id}/approve/"
        self.assertEqual(org_client(self.finance).post(approve, {}, format="json").status_code, 403)
        self.assertEqual(org_client(self.me).post(approve, {}, format="json").status_code, 403)
        other_programme = make_programme(name="برنامج آخر")
        stranger = make_member(other_programme, MemberRole.MANAGER, email="manager@other.org")
        self.assertEqual(org_client(stranger).post(approve, {}, format="json").status_code, 404)
        self.assertEqual(api(self.host_user).post(approve, {}, format="json").status_code, 403)
        self.assertEqual(api(self.worker).post(approve, {}, format="json").status_code, 403)
        self.assertEqual(api(make_admin()).post(approve, {}, format="json").status_code, 403)
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        # the list: ME reads it (no decision), the manager decides
        listed = org_client(self.me).get(f"/api/v1/org/programmes/{self.programme.pk}/termination-requests/").json()
        self.assertEqual((listed["requests"][0]["status"], listed["requests"][0]["can_decide"]), ("PENDING", False))
        self.assertEqual(len(listed["requests"][0]["absences"]), 3)
        self.assertNotIn("0599", str(listed))
        r = org_client(self.manager).post(approve, {"note": "تكرر الغياب"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["status"], "APPROVED")
        self.assertEqual(org_client(self.manager).post(approve, {}, format="json").json()["error"], "not_pending")

    def test_approval_ends_the_seat_stops_generation_and_keeps_the_recorded_days(self):
        d0, d1, d2, d3 = self.past_working_days(4)
        wage = self.record(d0)
        self.absent(d1, d2, d3)
        tomorrow = days.next_working_day(self.placement, self.first_day)
        self.assertTrue(days.ensure_day(self.seat, tomorrow, gaza(tomorrow, 7))[1])  # an untouched day ahead
        req_id = self.request()["id"]
        r = org_client(self.manager).post(f"/api/v1/org/termination-requests/{req_id}/approve/", {}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.seat.refresh_from_db()
        self.assertEqual((self.seat.status, self.seat.end_reason), (SeatStatus.TERMINATED, ending.TERMINATION_REASON))
        self.assertIsNotNone(self.seat.ended_at)
        self.assertTrue(AuditEvent.objects.filter(action="termination_approved").exists())
        self.assertTrue(AuditEvent.objects.filter(action="seat_terminated").exists())
        # generation stops, the untouched future day is gone, the recorded day stays owed as it was
        self.assertFalse(JobListing.objects.filter(placement_seat=self.seat, work_date=tomorrow).exists())
        self.assertTrue(AuditEvent.objects.filter(action="placement_day_dropped", details__work_date=tomorrow.isoformat()).exists())
        self.assertEqual(days.generate(gaza(tomorrow, 20)), 0)
        self.assertEqual(days.ensure_day(self.seat, tomorrow, gaza(tomorrow, 7)), (None, False))
        wage.refresh_from_db()
        self.assertEqual(wage.status, WageObligationStatus.PENDING)
        # today's untouched day went with it: nothing had happened on it either
        self.assertEqual(sorted(JobListing.objects.filter(placement_seat=self.seat).values_list("work_date", flat=True)),
                         [d0, d1, d2, d3])
        self.assertIn("أُنهي مقعدك", Notification.objects.filter(recipient=self.worker, notification_type="ASSIGNMENT_CANCELLED").latest("created_at").title)
        self.assertIn("وافقت المؤسسة", Notification.objects.filter(recipient=self.host_user, notification_type="ASSIGNMENT_CANCELLED").latest("created_at").title)

    def test_the_portal_lists_requests_and_only_the_manager_decides_there(self):
        self.absent(*self.past_working_days(3))
        req_id = self.request()["id"]
        url = reverse("programmes:termination-requests")
        sign_in_member(self.client, self.me)
        html = self.client.get(url).content.decode()
        self.assertIn("غياب متكرر", html)
        self.assertIn("طلبات الإنهاء", html)
        self.assertNotIn('value="approve"', html)
        self.assertEqual(self.client.post(url, {"action": "refuse", "request": req_id}).status_code, 403)
        self.client.logout()
        sign_in_member(self.client, self.finance)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()
        sign_in_member(self.client, self.manager)
        html = self.client.get(url).content.decode()
        self.assertIn('value="approve"', html)
        r = self.client.post(url, {"action": "refuse", "request": req_id, "note": "فرصة أخيرة"})
        self.assertEqual(r.status_code, 302)
        self.assertIn("رُفض الطلب", self.client.get(url).content.decode())
        req = TerminationRequest.objects.get(pk=req_id)
        self.assertEqual((req.status, req.decision_note, req.decided_by), (TerminationRequestStatus.REFUSED, "فرصة أخيرة", self.manager.user))
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        self.assertTrue(AuditEvent.objects.filter(action="termination_refused").exists())
        self.assertIn("فرصة أخيرة", Notification.objects.get(recipient=self.host_user, title=ending.HOST_REFUSED_TITLE).body)
        self.request()  # the run goes on unexcused: the host may ask again


class WithdrawalTests(AbsenceBase):

    def test_the_worker_withdraws_with_a_reason_generation_stops_and_recorded_days_stay_owed(self):
        d0, d1, d2, d3 = self.past_working_days(4)
        wage = self.record(d0)
        self.absent(d1, d2, d3)
        req_id = self.request()["id"]
        tomorrow = days.next_working_day(self.placement, self.first_day)
        days.ensure_day(self.seat, tomorrow, gaza(tomorrow, 7))
        url = f"{SEATS}{self.seat.pk}/withdraw/"
        self.assertEqual(api(self.host_user).post(url, {"reason": "x"}, format="json").status_code, 403)
        self.assertEqual(api(self.worker).post(url, {"reason": "  "}, format="json").json()["error"], "reason_required")
        r = api(self.worker).post(url, {"reason": "وجدت عملًا دائمًا"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["status"], r.json()["end_reason"]), ("WITHDRAWN", "وجدت عملًا دائمًا"))
        self.assertEqual(api(self.worker).post(url, {"reason": "مرة ثانية"}, format="json").json()["error"], "not_held")
        self.assertTrue(AuditEvent.objects.filter(action="seat_withdrawn").exists())
        self.assertFalse(JobListing.objects.filter(placement_seat=self.seat, work_date=tomorrow).exists())
        self.assertEqual(days.generate(gaza(tomorrow, 20)), 0)
        wage.refresh_from_db()
        self.assertEqual(wage.status, WageObligationStatus.PENDING)
        self.assertEqual(TerminationRequest.objects.get(pk=req_id).status, TerminationRequestStatus.CLOSED)
        self.assertIn("انسحب العامل", Notification.objects.filter(recipient=self.host_user, notification_type="ASSIGNMENT_CANCELLED").latest("created_at").title)
        emails = OutboxEmail.objects.filter(kind="placements", subject__contains="انسحاب")
        self.assertEqual(sorted(emails.values_list("to_email", flat=True)), ["manager@p3.org", "me@p3.org"])
        self.assertIn("وجدت عملًا دائمًا", emails.first().body)
        self.assertNotIn("مهندسة", emails.first().body)
        # the institution sees the withdrawal and its reason
        data = org_client(self.manager).get(f"/api/v1/org/programmes/{self.programme.pk}/placements/").json()
        seat = data["placements"][0]["seat_rows"][0]
        self.assertEqual((seat["status"], seat["end_reason"]), ("WITHDRAWN", "وجدت عملًا دائمًا"))
        sign_in_member(self.client, self.manager)
        self.assertIn("وجدت عملًا دائمًا", self.client.get(reverse("programmes:placements")).content.decode())
        self.assertIn("أُغلق: انتهى المقعد", self.client.get(reverse("programmes:termination-requests")).content.decode())

    def test_a_new_seat_can_be_taken_after_an_early_end_within_the_count(self):
        self.placement.seat_count = 1
        self.placement.save(update_fields=["seat_count"])
        second = make_worker("+970599830004", name="مهندس ثانٍ")
        list_worker(self.programme, second)
        url = f"/api/v1/placements/placements/{self.placement.pk}/"
        app = api(second).post(f"{url}apply/").json()
        self.assertEqual(api(self.host_user).post(f"{url}applications/{app['id']}/offer/").json()["error"], "no_seats")
        api(self.worker).post(f"{SEATS}{self.seat.pk}/withdraw/", {"reason": "سفر"}, format="json")
        r = api(self.host_user).post(f"{url}applications/{app['id']}/offer/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        new_seat = PlacementSeat.objects.get(worker=second)
        with mock.patch("django.utils.timezone.now", return_value=gaza(self.first_day, 9)):
            r = api(second).post(f"{SEATS}{new_seat.pk}/accept/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["status"], "ACTIVE")
        self.assertEqual(api(self.host_user).get(url).json()["seats_held"], 1)
        # the worker who withdrew keeps the history and cannot take the same placement again
        self.assertEqual(api(self.worker).post(f"{url}apply/").status_code, 409)


class SettingOffTests(AbsenceBase):

    def test_nothing_answers_while_off(self):
        a, = self.absent(self.past_working_days(1)[0])
        self.absent(*self.past_working_days(3))
        req_id = self.request()["id"]
        with override_settings(PLACEMENTS_ENABLED=False):
            for url, users in ((f"{SEATS}{self.seat.pk}/absences/", (self.worker, self.host_user)),
                               (f"{SEATS}{self.seat.pk}/withdraw/", (self.worker,)),
                               (f"{SEATS}{self.seat.pk}/termination-requests/", (self.worker, self.host_user)),
                               (f"/api/v1/placements/absences/{a.pk}/excuse/", (self.worker,))):
                for user in users:
                    self.assertEqual(api(user).get(url).status_code, 404, url)
                    self.assertEqual(api(user).post(url, {"reason": "x", "kind": "OTHER"}, format="json").status_code, 404, url)
            manager = org_client(self.manager)
            self.assertEqual(manager.get(f"/api/v1/org/programmes/{self.programme.pk}/termination-requests/").status_code, 404)
            self.assertEqual(manager.post(f"/api/v1/org/termination-requests/{req_id}/approve/", {}, format="json").status_code, 404)
            sign_in_member(self.client, self.manager)
            self.assertEqual(self.client.get(reverse("programmes:termination-requests")).status_code, 404)
            self.assertNotIn("طلبات الإنهاء", self.client.get(reverse("programmes:dashboard")).content.decode())
            self.assertEqual(absence.mark_absences(gaza(self.first_day, 23)), 0)
            self.assertNotIn("excuse_kind", str(APIClient().get("/api/v1/app/rules/").json()))
        self.seat.refresh_from_db()
        self.assertEqual(self.seat.status, SeatStatus.ACTIVE)
        self.assertEqual(TerminationRequest.objects.get(pk=req_id).status, TerminationRequestStatus.PENDING)
