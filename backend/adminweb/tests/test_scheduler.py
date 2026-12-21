"""The overview's scheduler line: when the scheduler last ran the fund's weekly check, and a warning when the check now
due has not run past the grace, or ran but not by the scheduler. The panel never runs that work itself."""
import datetime
from unittest import mock

from adminweb.tests.helpers import PanelBase
from fund import weekly
from fund.models import CheckTrigger, WeeklyCheck


class SchedulerLineTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        self.moment, self.target = weekly.check_moment()

    def line(self, after=datetime.timedelta(hours=2)):
        with mock.patch("django.utils.timezone.now", return_value=self.moment + after):
            return self.client.get("/ops/").context["scheduler"]

    def test_a_missed_check_shows(self):
        s = self.line()
        self.assertEqual(s["state"], "alarm")
        self.assertIn("run_cycle", s["line"])
        self.assertEqual(s["last"], "لم يُجرِ فحصًا أسبوعيًا بعد.")
        self.assertEqual(self.line(datetime.timedelta(minutes=10))["state"], "ok")  # within the grace

    def test_run_by_the_scheduler_or_by_something_else(self):
        check = WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.SCHEDULE)
        s = self.line()
        self.assertEqual(s["state"], "ok")
        self.assertIn("آخر فحص أسبوعي أجراه", s["last"])
        check.delete()
        WeeklyCheck.objects.create(target_week=self.target, trigger=CheckTrigger.LAZY)
        self.assertEqual(self.line()["state"], "warn")
        self.assertFalse(WeeklyCheck.objects.filter(trigger=CheckTrigger.SCHEDULE).exists())
