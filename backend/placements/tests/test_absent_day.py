"""Section 9, the second half: a placement day is never recorded by the host alone, and an absent or excused day takes
no attendance, completion or wage from anyone. The host's record of a worked day (the «المهام» button with no record of
the worker) is a request; only the worker's confirmation records the day; the clock never confirms it; a silent worker
leaves no day and no wage, and the day turns absent with the request dropped."""
import datetime
from unittest import mock

from assignments import supported_days
from assignments.models import AssignmentStatus, AttendanceRecord, AttendanceStatus, CompletionRecord, CompletionStatus
from assignments.views import _auto_confirm_pending
from audit.models import AuditEvent
from notifications.models import Notification
from placements import absence, days, reporting
from placements.client import HEADER
from placements.models import ExcuseKind, PlacementAbsence
from placements.tests.helpers import api, make_admin
from placements.tests.test_absence import AbsenceBase, gaza
from wages.models import WageObligation
from yawmiyati import cycle

A = "/api/v1/assignments/"
AWARE = {f"HTTP_{HEADER.upper().replace('-', '_')}": "1"}  # a client that knows placements sees the generated days


def at(day, hour):
    return mock.patch("django.utils.timezone.now", return_value=gaza(day, hour))


class AbsentDayRefusalTests(AbsenceBase):
    """Yesterday's working day, marked absent: nothing records it any more."""

    def setUp(self):
        super().setUp()
        self.admin = make_admin()
        self.day = self.past_working_days(1)[0]
        self.task = self.make_day(self.day)
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 1)
        self.before = reporting.dashboard_numbers(self.programme)

    def refused(self, r, role):
        self.assertEqual(r.status_code, 400, r.content[:300])
        self.assertEqual((r.json().get("error"), r.json()["detail"]), ("placement_absent", absence.ABSENT_REFUSED[role]))

    def untouched(self):
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, AssignmentStatus.ACCEPTED)
        self.assertFalse(CompletionRecord.objects.filter(assignment=self.task).exists())
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
        self.assertEqual(days.day_state(self.task), days.ABSENT)
        self.assertEqual(reporting.day_states(self.programme)[self.task.pk], reporting.ABSENT)
        self.assertEqual(reporting.dashboard_numbers(self.programme), self.before)
        self.assertEqual(absence.unexcused_streak(self.seat, gaza(self.day, 17)), [self.day])
        self.assertEqual(absence.inconsistent_days(), [])

    def test_the_hosts_button_is_refused_on_an_absent_day_and_points_to_the_excuse(self):
        with at(self.day, 17):
            r = api(self.host_user).post(f"{A}{self.task.pk}/business-complete/")
        self.refused(r, "BUSINESS")
        self.assertIn("للعامل أن يضيف عذرًا من صفحة مقعده", r.json()["detail"])
        self.untouched()
        r = api(self.host_user).post(f"{A}{self.task.pk}/completion/", {}, format="json")
        self.refused(r, "BUSINESS")
        self.untouched()
        # the host's card reads the seat calendar's state
        data = api(self.host_user).get(A, **AWARE).json()
        row = next(t for t in (data["results"] if isinstance(data, dict) else data) if t["id"] == str(self.task.pk))
        self.assertEqual(row["placements"], {"state": "ABSENT", "state_display": "غائب"})

    def test_attendance_and_completion_are_refused_for_everyone_on_an_absent_day(self):
        for user, role in ((self.worker, "WORKER"), (self.host_user, "BUSINESS"), (self.admin, "ADMIN")):
            r = api(user).post(f"{A}{self.task.pk}/attendance/", {"work_date": self.day.isoformat()}, format="json")
            self.refused(r, role)
        for user, role in ((self.worker, "WORKER"), (self.host_user, "BUSINESS")):
            r = api(user).post(f"{A}{self.task.pk}/completion/", {}, format="json")
            self.refused(r, role)
        self.assertFalse(AttendanceRecord.objects.filter(assignment=self.task).exists())
        self.untouched()

    def test_an_excused_day_is_refused_too(self):
        absence.excuse(PlacementAbsence.objects.get(assignment=self.task), self.worker, ExcuseKind.ILLNESS, "")
        self.assertEqual(days.day_state(self.task), days.EXCUSED)
        with at(self.day, 17):
            self.refused(api(self.host_user).post(f"{A}{self.task.pk}/business-complete/"), "BUSINESS")
        self.refused(api(self.worker).post(f"{A}{self.task.pk}/completion/", {}, format="json"), "WORKER")
        self.assertFalse(CompletionRecord.objects.filter(assignment=self.task).exists())
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
        self.assertEqual(reporting.day_states(self.programme)[self.task.pk], reporting.EXCUSED)
        self.assertEqual(absence.inconsistent_days(), [])

    def test_the_cycle_attaches_no_wage_of_an_absent_day(self):
        """Defence in depth: a wage that should never exist on an absent day is never attached to a period pay."""
        from placements.periods import _loose_wages
        WageObligation.objects.create(assignment=self.task, amount=8000, currency="ILS", due_date=self.day, status="PENDING")
        self.assertEqual([w.pk for w in _loose_wages() if w.assignment_id == self.task.pk], [])
        self.assertEqual(absence.inconsistent_days(), [self.task.pk])  # and the repair check sees it
        WageObligation.objects.filter(assignment=self.task).delete()


class HostRecordTests(AbsenceBase):
    """Yesterday's working day, not yet marked: the host's record of it is a request the worker confirms."""

    def setUp(self):
        super().setUp()
        self.day = self.past_working_days(1)[0]
        self.task = self.make_day(self.day)

    def host_records(self, hour=14):
        with at(self.day, hour):
            return api(self.host_user).post(f"{A}{self.task.pk}/business-complete/")

    def test_the_host_records_the_worker_confirms_and_the_day_is_recorded(self):
        r = self.host_records()
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual((r.json()["completion_status"], r.json()["completion_requested_by_worker"],
                          r.json()["placements"]["state"], r.json()["wage_obligation_id"]), ("SUBMITTED", False, "DONE", None))
        record = CompletionRecord.objects.get(assignment=self.task)
        self.assertEqual((record.status, record.submitted_by), (CompletionStatus.SUBMITTED, self.host_user))
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
        note = Notification.objects.get(recipient=self.worker, notification_type="COMPLETION_SUBMITTED")
        self.assertIn("سجّلت الجهة المستضيفة إتمام اليوم. هل هذا صحيح؟", note.body)
        # a second press changes nothing: it waits for the worker
        r = self.host_records(15)
        self.assertEqual((r.status_code, r.json()["detail"]), (400, absence.HOST_RECORD_WAITING))
        self.assertEqual(CompletionRecord.objects.filter(assignment=self.task).count(), 1)
        # the worker confirms: recorded, its wage pending until the period closes, and the day never turns absent
        with at(self.day, 15):
            r = api(self.worker).patch(f"{A}{self.task.pk}/completion/confirm/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        record.refresh_from_db()
        self.assertEqual((record.status, record.confirmed_by), (CompletionStatus.CONFIRMED, self.worker))
        self.assertEqual(WageObligation.objects.get(assignment=self.task).status, "PENDING")
        self.assertEqual(days.day_state(self.task), days.RECORDED)
        self.assertTrue(absence.attended(self.task))
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 0)
        self.assertEqual(absence.inconsistent_days(), [])

    def test_a_silent_worker_leaves_no_day_and_no_wage_and_the_day_turns_absent(self):
        self.host_records()
        # the clock never confirms the host's record, on a screen load or from the cycle
        later = gaza(self.day, 14) + datetime.timedelta(hours=25)
        _auto_confirm_pending(self.task, now=later)
        supported_days.auto_confirm_all(later)
        self.assertEqual(CompletionRecord.objects.get(assignment=self.task).status, CompletionStatus.SUBMITTED)
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
        self.assertFalse(absence.attended(self.task))
        # the hours end: absent, the pending request dropped, the host told why
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 1)
        self.assertFalse(CompletionRecord.objects.filter(assignment=self.task).exists())
        self.assertTrue(AuditEvent.objects.filter(action="placement_host_record_dropped").exists())
        self.assertIn("لم يؤكد العامل تسجيلك", Notification.objects.get(recipient=self.host_user,
                                                                      notification_type="WORKER_ABSENCE").body)
        self.assertEqual(days.day_state(self.task), days.ABSENT)
        # too late: the worker's confirmation finds no request, a new record is refused, the cycle opens nothing
        with at(self.day, 18):
            self.assertEqual(api(self.worker).patch(f"{A}{self.task.pk}/completion/confirm/").status_code, 404)
            r = api(self.worker).post(f"{A}{self.task.pk}/completion/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["error"]), (400, "placement_absent"))
        cycle.run(gaza(self.day, 18))
        self.assertFalse(CompletionRecord.objects.filter(assignment=self.task).exists())
        self.assertFalse(WageObligation.objects.filter(assignment=self.task).exists())
        self.assertEqual(absence.inconsistent_days(), [])

    def test_the_host_records_on_the_work_day_only(self):
        nxt = self.day + datetime.timedelta(days=1)
        with at(nxt, 10):
            r = api(self.host_user).post(f"{A}{self.task.pk}/business-complete/")
        self.assertEqual((r.status_code, r.json()["detail"]), (400, absence.HOST_RECORD_ON_THE_DAY))
        with at(nxt, 10):
            r = api(self.host_user).post(f"{A}{self.task.pk}/completion/", {}, format="json")
        self.assertEqual((r.status_code, r.json()["detail"]), (400, absence.HOST_RECORD_ON_THE_DAY))
        with at(self.day - datetime.timedelta(days=1), 10):
            r = api(self.host_user).post(f"{A}{self.task.pk}/business-complete/")
        self.assertEqual(r.status_code, 400)
        self.assertIn("قبل يوم العمل", r.json()["detail"])
        self.assertFalse(CompletionRecord.objects.filter(assignment=self.task).exists())

    def test_a_host_submitted_attendance_never_auto_confirms_nor_keeps_the_day_from_absence(self):
        with at(self.day, 9):
            r = api(self.host_user).post(f"{A}{self.task.pk}/attendance/", {"work_date": self.day.isoformat()}, format="json")
        self.assertEqual(r.status_code, 201, r.content[:300])
        _auto_confirm_pending(self.task, now=gaza(self.day, 9) + datetime.timedelta(hours=25))
        record = AttendanceRecord.objects.get(assignment=self.task)
        self.assertEqual(record.status, AttendanceStatus.SUBMITTED)
        self.assertFalse(absence.attended(self.task))
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 1)
        record.refresh_from_db()
        self.assertEqual(record.status, AttendanceStatus.CANCELLED)
        with at(self.day, 17):
            r = api(self.worker).patch(f"{A}{self.task.pk}/attendance/{record.pk}/confirm/")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(days.day_state(self.task), days.ABSENT)

    def test_a_host_attendance_the_worker_confirms_is_the_workers_act(self):
        with at(self.day, 9):
            r = api(self.host_user).post(f"{A}{self.task.pk}/attendance/", {"work_date": self.day.isoformat()}, format="json")
            r = api(self.worker).patch(f"{A}{self.task.pk}/attendance/{r.json()['id']}/confirm/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertTrue(absence.attended(self.task))
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 0)
        self.assertEqual(days.day_state(self.task), days.ATTENDED)

    def test_the_workers_own_record_keeps_its_24_hour_confirmation_and_the_hosts_button_confirms_it(self):
        with at(self.day, 14):
            r = api(self.worker).post(f"{A}{self.task.pk}/completion/", {}, format="json")
            self.assertEqual(r.status_code, 201, r.content[:300])
            r = api(self.host_user).post(f"{A}{self.task.pk}/business-complete/")
        self.assertEqual(r.status_code, 200, r.content[:300])
        self.assertEqual(r.json()["placements"]["state"], "RECORDED")
        record = CompletionRecord.objects.get(assignment=self.task)
        self.assertEqual((record.submitted_by, record.confirmed_by, record.status), (self.worker, self.host_user, CompletionStatus.CONFIRMED))
        self.assertEqual(WageObligation.objects.get(assignment=self.task).status, "PENDING")
        # the clock still confirms what the worker submitted
        other = self.make_day(self.past_working_days(2)[0])
        with at(other.job.work_date, 14):
            api(self.worker).post(f"{A}{other.pk}/completion/", {}, format="json")
        _auto_confirm_pending(other, now=gaza(other.job.work_date, 14) + datetime.timedelta(hours=25))
        self.assertEqual(CompletionRecord.objects.get(assignment=other).status, CompletionStatus.CONFIRMED)
        self.assertEqual(absence.inconsistent_days(), [])

    def test_a_worker_who_checked_in_but_did_not_finish_has_the_day_opened_on_their_attendance(self):
        self.attend(self.day)
        self.assertEqual(absence.mark_absences(gaza(self.day, 16)), 0)
        with at(self.day, 16):
            self.assertEqual(supported_days.open_completions(gaza(self.day, 16)), 1)
        record = CompletionRecord.objects.get(assignment=self.task)
        self.assertEqual((record.submitted_by, record.status), (self.worker, CompletionStatus.SUBMITTED))
        _auto_confirm_pending(self.task, now=gaza(self.day, 16) + datetime.timedelta(hours=25))
        self.assertEqual(CompletionRecord.objects.get(assignment=self.task).status, CompletionStatus.CONFIRMED)
        self.assertEqual(days.day_state(self.task), days.RECORDED)
