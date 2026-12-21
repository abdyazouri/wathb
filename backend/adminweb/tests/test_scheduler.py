"""The overview's scheduler line: whether the scheduler runs, from its heartbeat (a stopped one shows within about half
an hour: no beat for longer, a run that never finished, none yet, or failed steps), and the fund's weekly check (an
alarm when the check now due has not run past the grace). The panel never runs that work itself."""
import datetime
from unittest import mock

from django.utils import timezone

from adminweb.tests.helpers import PanelBase
from audit.models import SchedulerHeartbeat
from fund import weekly
from fund.models import CheckTrigger, WeeklyCheck

MIN = datetime.timedelta(minutes=1)


class SchedulerLineTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.moment, self.target = weekly.check_moment()
        WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.SCHEDULE)  # the check is not the topic

    def beat(self, ago, finished=True, failed=0):
        now = timezone.now()
        SchedulerHeartbeat.objects.update_or_create(name="run_cycle", defaults={
            "started_at": now - ago - MIN, "finished_at": now - ago if finished else None, "steps_failed": failed})

    def line(self):
        return self.client.get("/ops/").context["scheduler"]

    def test_a_fresh_beat_is_ok(self):
        self.beat(10 * MIN)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("آخر دورة للمُجدول", s["lines"][0])
        self.assertContains(self.client.get("/ops/"), "آخر دورة للمُجدول")

    def test_a_stopped_scheduler_shows_within_half_an_hour(self):
        self.beat(31 * MIN)
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("/internal/cycle/", s["lines"][0])
        self.assertIn("نصف ساعة", s["lines"][0])

    def test_no_beat_yet_a_stuck_run_and_failed_steps(self):
        self.assertEqual(self.line()["state"], "alarm")  # none yet
        self.beat(35 * MIN, finished=False)
        self.assertIn("ولم تنتهِ", self.line()["lines"][0])
        self.beat(5 * MIN, failed=2)
        s = self.line()
        self.assertEqual(s["state"], "warn")
        self.assertIn("٢", s["lines"][0])


class WeeklyCheckLineTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.moment, self.target = weekly.check_moment()

    def line(self, after=datetime.timedelta(hours=2)):
        now = self.moment + after
        SchedulerHeartbeat.objects.update_or_create(name="run_cycle", defaults={
            "started_at": now - 2 * MIN, "finished_at": now - MIN, "steps_failed": 0})
        with mock.patch("django.utils.timezone.now", return_value=now):
            return self.client.get("/ops/").context["scheduler"]

    def test_a_missed_check_alarms_even_while_the_scheduler_beats(self):
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("/internal/cycle/", s["lines"][1])
        self.assertEqual(s["last"], "لم يُجرِ فحصًا أسبوعيًا بعد.")
        self.assertEqual(self.line(10 * MIN)["state"], "ok")  # within the grace

    def test_run_by_the_scheduler_or_before_it(self):
        check = WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.SCHEDULE)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("آخر فحص أسبوعي أجراه", s["last"])
        check.delete()
        WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.LAZY)
        s = self.line()
        self.assertEqual(s["state"], "ok")  # the backup ran it first; the heartbeat says the scheduler lives
        self.assertIn("قبل المُجدول", s["lines"][1])
