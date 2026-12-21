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
    """Every scheduled run writes the heartbeat at its start and its end, whether or not it did anything; a failing
    step is counted and the run goes on; the app/config backup run writes none; a failed heartbeat breaks nothing."""

    def test_every_scheduled_run_beats(self):
        from audit.models import SchedulerHeartbeat
        from yawmiyati import cycle
        with mock.patch("fund.weekly.lazy"), mock.patch("assignments.supported_days.open_completions"), \
                mock.patch("assignments.supported_days.auto_confirm_all"), mock.patch("audit.client_errors.purge"):
            call_command("run_cycle", stdout=open("/dev/null", "w"))
            first = SchedulerHeartbeat.objects.get()
            self.assertIsNotNone(first.finished_at)
            self.assertEqual((first.name, first.steps_failed), ("run_cycle", 0))
            self.assertGreaterEqual(first.finished_at, first.started_at)
            call_command("run_cycle", stdout=open("/dev/null", "w"))  # nothing to do: it still beats
        second = SchedulerHeartbeat.objects.get()
        self.assertGreater(second.started_at, first.started_at)
        cycle.run()  # the app/config backup: no heartbeat
        self.assertEqual(SchedulerHeartbeat.objects.get().started_at, second.started_at)

    def test_a_failing_step_is_counted_and_the_rest_still_runs(self):
        from audit.models import SchedulerHeartbeat
        with mock.patch("fund.weekly.lazy"), \
                mock.patch("assignments.supported_days.open_completions", side_effect=RuntimeError("boom")), \
                mock.patch("assignments.supported_days.auto_confirm_all") as auto_confirm, \
                mock.patch("audit.client_errors.purge"), self.assertLogs("yawmiyati.cycle", "ERROR"):
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        auto_confirm.assert_called_once()
        self.assertEqual(SchedulerHeartbeat.objects.get().steps_failed, 1)

    def test_a_heartbeat_that_cannot_be_written_breaks_nothing(self):
        with mock.patch("fund.weekly.lazy") as lazy, mock.patch("assignments.supported_days.open_completions"), \
                mock.patch("assignments.supported_days.auto_confirm_all"), mock.patch("audit.client_errors.purge"), \
                mock.patch("audit.models.SchedulerHeartbeat.objects.update_or_create", side_effect=RuntimeError("db")), \
                self.assertLogs("yawmiyati.cycle", "ERROR"):
            call_command("run_cycle", stdout=open("/dev/null", "w"))
        lazy.assert_called_once()
