"""run_cycle does everything run_fund_check does, so the existing Cron Job (wathb-fund-check) can run it instead: the
category fallbacks, the Wednesday check (recorded as SCHEDULE), the settlement when no check is due, the evening
reminders, the fund emails, the SMS sent synchronously (the command ends when it returns) and the HotSMS account
check; plus the reserved wage balance, supported days' completions and the 24-hour auto-confirm."""
import datetime
from unittest import mock

from django.core.management import call_command
from django.test import TestCase

from fund.models import CheckTrigger

STEPS = {
    "fallbacks": "fund.services.apply_fallbacks",
    "reminders": "fund.daily.send_reminders",
    "emails": "fund.mailer.send_due",
    "sms_now": "sms.outbox.run_due",
    "sms_thread": "sms.outbox.send_due",
    "hotsms_check": "sms.monitor.check_due",
    "settle": "fund.weekly.settle_due",
    "check": "fund.weekly.run_check",
    "due": "fund.weekly.due_check",
    "reserve": "reserve.cycle.tick",
    "completions": "assignments.supported_days.open_completions",
    "auto_confirm": "assignments.supported_days.auto_confirm_all",
}


class RunCycleTests(TestCase):
    def run_command(self, due=None):
        mocks = {}
        patches = [mock.patch(target, return_value=0) for target in STEPS.values()]
        for name, p in zip(STEPS, patches):
            mocks[name] = p.start()
        mocks["due"].return_value = due
        try:
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        finally:
            for p in patches:
                p.stop()
        return mocks

    def test_everything_run_fund_check_does_and_more(self):
        m = self.run_command(due=None)
        for name in ("fallbacks", "reminders", "emails", "sms_now", "hotsms_check", "settle", "reserve",
                     "completions", "auto_confirm"):
            self.assertEqual(m[name].call_count, 1, name)
        self.assertEqual(m["sms_thread"].call_count, 0)  # never a background thread from the command
        self.assertEqual(m["check"].call_count, 0)

    def test_the_wednesday_check_is_recorded_as_scheduled(self):
        saturday = datetime.date(2026, 12, 19)
        m = self.run_command(due=saturday)
        m["check"].assert_called_once_with(saturday, CheckTrigger.SCHEDULE)
        self.assertEqual(m["settle"].call_count, 0)

    def test_from_app_config_the_sms_go_on_a_thread_and_the_check_is_lazy(self):
        from fund import weekly
        with mock.patch("sms.outbox.send_due") as thread, mock.patch("sms.outbox.run_due") as now, \
                mock.patch("fund.weekly.due_check", return_value=datetime.date(2026, 12, 19)), \
                mock.patch("fund.weekly.run_check") as check:
            weekly.lazy()
        self.assertEqual((thread.call_count, now.call_count), (1, 0))
        check.assert_called_once_with(datetime.date(2026, 12, 19), CheckTrigger.LAZY)


class HeartbeatTests(TestCase):
    """Every run of the cycle writes the heartbeat of its trigger at its start and its end, whether or not it did
    anything: "run_cycle" (manage.py run_cycle) or "app_config" (on demand); a failing step is counted and the run
    goes on; a heartbeat that cannot be written breaks nothing."""

    STEPS = ("fund.weekly.lazy", "assignments.supported_days.open_completions",
             "assignments.supported_days.auto_confirm_all", "audit.client_errors.purge")

    def quiet(self, **side_effects):
        patches = [mock.patch(target, side_effect=side_effects.get(target)) for target in self.STEPS]
        mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        return dict(zip(self.STEPS, mocks))

    def test_a_scheduled_run_beats_on_its_own_row(self):
        from audit.models import SchedulerHeartbeat
        self.quiet()
        call_command("run_cycle", stdout=open("/dev/null", "w"))
        first = SchedulerHeartbeat.objects.get()
        self.assertEqual((first.name, first.steps_failed), ("run_cycle", 0))
        self.assertGreaterEqual(first.finished_at, first.started_at)
        call_command("run_cycle", stdout=open("/dev/null", "w"))  # nothing to do: it still beats
        self.assertGreater(SchedulerHeartbeat.objects.get().started_at, first.started_at)

    def test_an_on_demand_run_beats_too_and_stays_apart(self):
        from audit.models import SchedulerHeartbeat
        from django.core.cache import cache
        from yawmiyati import cycle
        self.quiet()
        cache.delete(cycle.LOCK)
        self.client.get("/api/v1/app/config/")  # the path the Render scheduler takes today
        on_demand = SchedulerHeartbeat.objects.get(name="app_config")
        self.assertIsNotNone(on_demand.finished_at)
        self.assertFalse(SchedulerHeartbeat.objects.filter(name="run_cycle").exists())
        call_command("run_cycle", stdout=open("/dev/null", "w"))
        self.assertEqual(set(SchedulerHeartbeat.objects.values_list("name", flat=True)), {"run_cycle", "app_config"})
        self.assertEqual(cycle.latest_heartbeat().name, "run_cycle")

    def test_a_failing_step_is_counted_and_the_rest_still_runs(self):
        from audit.models import SchedulerHeartbeat
        mocks = self.quiet(**{"assignments.supported_days.open_completions": RuntimeError("boom")})
        with self.assertLogs("yawmiyati.cycle", "ERROR"):
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        mocks["assignments.supported_days.auto_confirm_all"].assert_called_once()
        self.assertEqual(SchedulerHeartbeat.objects.get().steps_failed, 1)

    def test_a_heartbeat_that_cannot_be_written_breaks_nothing(self):
        mocks = self.quiet()
        with mock.patch("audit.models.SchedulerHeartbeat.objects.update_or_create", side_effect=RuntimeError("db")), \
                self.assertLogs("yawmiyati.cycle", "ERROR"):
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        mocks["fund.weekly.lazy"].assert_called_once()
