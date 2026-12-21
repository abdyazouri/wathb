"""The overview's cycle line: the newest run of any kind, when and how (scheduled by run_cycle, or on demand from
app/config), red only when nothing of any kind has run for more than half an hour (or a run never finished, or none
yet), amber when steps failed; the last scheduled run kept apart; and the fund's weekly check, with its alarm when the
check now due has not run past the grace. The panel never runs that work itself."""
import datetime
from unittest import mock

from django.utils import timezone

from adminweb.tests.helpers import PanelBase
from audit.models import SchedulerHeartbeat
from fund import weekly
from fund.models import CheckTrigger, WeeklyCheck

MIN = datetime.timedelta(minutes=1)


def beat(name, ago, finished=True, failed=0, now=None):
    now = now or timezone.now()
    SchedulerHeartbeat.objects.update_or_create(name=name, defaults={
        "started_at": now - ago - MIN, "finished_at": now - ago if finished else None, "steps_failed": failed})


class CycleLineTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        WeeklyCheck.objects.create(target_week=weekly.check_moment()[1], trigger=CheckTrigger.LAZY)  # not the topic

    def line(self):
        return self.client.get("/ops/").context["scheduler"]

    def test_on_demand_runs_every_15_minutes_are_green(self):
        beat("app_config", 10 * MIN)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("عند الطلب: app/config", s["lines"][0])
        self.assertEqual(s["lines"][2], "لم تجرِ دورة مجدولة (run_cycle) بعد؛ الدورات كلها عند الطلب.")
        self.assertContains(self.client.get("/ops/"), "آخر دورة:")

    def test_a_scheduled_run_shows_how_and_stays_apart(self):
        beat("app_config", 40 * MIN)
        beat("run_cycle", 5 * MIN)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("مجدولة: run_cycle", s["lines"][0])
        self.assertIn("آخر دورة مجدولة (run_cycle)", s["lines"][2])

    def test_red_only_when_nothing_of_any_kind_ran_for_half_an_hour(self):
        beat("run_cycle", 3 * 60 * MIN)  # the scheduled path is long silent
        beat("app_config", 20 * MIN)  # but the cycle runs
        self.assertEqual(self.line()["state"], "ok")
        beat("app_config", 31 * MIN)
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("ولم تجرِ دورة من أي نوع منذ ذلك", s["lines"][0])

    def test_none_yet_is_red(self):
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("لم تجرِ دورة بعد", s["lines"][0])

    def test_a_run_that_never_finished_is_red(self):
        beat("app_config", 35 * MIN, finished=False)
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("ولم تنتهِ", s["lines"][0])
        beat("app_config", 5 * MIN, finished=False)  # still under way: not yet
        self.assertEqual(self.line()["state"], "ok")

    def test_failed_steps_are_amber(self):
        beat("app_config", 5 * MIN, failed=2)
        s = self.line()
        self.assertEqual(s["state"], "warn")
        self.assertIn("٢", s["lines"][0])

    def test_english(self):
        beat("app_config", 5 * MIN)
        self.assertIn("on demand: app/config", self.client.get("/ops/?lang=en").context["scheduler"]["lines"][0])


class WeeklyCheckLineTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.moment, self.target = weekly.check_moment()

    def line(self, after=datetime.timedelta(hours=2)):
        now = self.moment + after
        beat("app_config", MIN, now=now)
        with mock.patch("django.utils.timezone.now", return_value=now):
            return self.client.get("/ops/").context["scheduler"]

    def test_a_missed_check_alarms_even_while_the_cycle_runs(self):
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("ولم يجرِ", s["lines"][1])
        self.assertEqual(s["last"], "لم يجرِ فحص أسبوعي للصندوق بعد.")
        self.assertEqual(self.line(10 * MIN)["state"], "ok")  # within the grace

    def test_a_check_that_ran_on_demand_is_fine(self):
        WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.LAZY)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("جرى فحص الصندوق لهذا الأسبوع", s["lines"][1])
        self.assertIn("آخر فحص أسبوعي للصندوق", s["last"])
