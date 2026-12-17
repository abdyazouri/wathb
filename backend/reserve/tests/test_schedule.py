"""The cycle runs from the scheduler (manage.py run_cycle) and, at most once a minute, from app/config; the reserved
wage balance's steps are part of it."""
from unittest import mock

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase



class ScheduleTests(TestCase):
    def test_the_command_runs_every_step(self):
        with mock.patch("fund.weekly.lazy") as lazy, \
                mock.patch("assignments.supported_days.open_completions") as opens, \
                mock.patch("assignments.supported_days.auto_confirm_all") as confirms:
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        self.assertEqual((lazy.call_count, opens.call_count, confirms.call_count), (1, 1, 1))

    def test_app_config_runs_it_at_most_once_a_minute(self):
        cache.delete("yawmiyati-cycle")
        with mock.patch("yawmiyati.cycle.run") as run:
            for _ in range(3):
                self.assertEqual(self.client.get("/api/v1/app/config/").status_code, 200)
        self.assertEqual(run.call_count, 1)

    def test_the_reserved_cycle_is_part_of_it(self):
        with mock.patch("reserve.cycle.tick") as tick:
            from fund import weekly
            weekly.lazy()
        self.assertEqual(tick.call_count, 1)
