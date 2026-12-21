"""POST /internal/cycle/, the scheduler's call: with the shared secret it runs the cycle as a scheduled run (the
heartbeat "run_cycle", the fund's check as SCHEDULE, the SMS inline) and writes an audit event; a wrong or missing
secret, another method, or an unset secret is a 404 that runs nothing; it is not in the API schema; app/config keeps
its on-demand backup unchanged."""
from unittest import mock

from django.core.cache import cache
from django.test import TestCase, override_settings

from audit.models import AuditEvent, SchedulerHeartbeat

SECRET = "s" * 40
URL = "/internal/cycle/"
STEPS = ("assignments.supported_days.open_completions", "assignments.supported_days.auto_confirm_all",
         "audit.client_errors.purge")


@override_settings(CYCLE_SECRET=SECRET)
class CycleEndpointTests(TestCase):
    def setUp(self):
        self.lazy = mock.patch("fund.weekly.lazy").start()
        self.steps = [mock.patch(target).start() for target in STEPS]
        self.addCleanup(mock.patch.stopall)

    def call(self, secret=SECRET, method="post"):
        headers = {"HTTP_X_CYCLE_SECRET": secret} if secret is not None else {}
        return getattr(self.client, method)(URL, **headers)

    def test_the_right_secret_runs_a_scheduled_cycle(self):
        r = self.call()
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"ok": True, "ran": True, "steps_failed": 0})
        self.lazy.assert_called_once()
        self.assertEqual(self.lazy.call_args.kwargs, {"scheduled": True})  # the check as SCHEDULE, the SMS inline
        for step in self.steps:
            step.assert_called_once()
        beat = SchedulerHeartbeat.objects.get()
        self.assertEqual((beat.name, beat.steps_failed), ("run_cycle", 0))
        self.assertIsNotNone(beat.finished_at)
        event = AuditEvent.objects.get(action="cycle_run_scheduled")
        self.assertEqual((event.actor, event.model_name, event.details["steps_failed"]), (None, "Cycle", 0))
        self.assertIsNotNone(event.ip_address)

    def test_a_wrong_or_missing_secret_is_a_404_that_runs_nothing(self):
        for secret in (None, "", "wrong", SECRET[:-1], SECRET + "x"):
            r = self.call(secret)
            self.assertEqual(r.status_code, 404, secret)
        self.assertEqual(self.call(method="get").status_code, 404)  # only POST, even with the secret
        self.lazy.assert_not_called()
        for step in self.steps:
            step.assert_not_called()
        self.assertFalse(SchedulerHeartbeat.objects.exists())
        self.assertFalse(AuditEvent.objects.filter(model_name="Cycle").exists())

    def test_the_404_looks_like_any_unknown_address(self):
        unknown = self.client.post("/internal/nothing-here/")
        r = self.call("wrong")
        self.assertEqual((r.status_code, r["Content-Type"]), (unknown.status_code, unknown["Content-Type"]))
        self.assertEqual(r.content, unknown.content)

    @override_settings(CYCLE_SECRET="")
    def test_unset_it_is_closed_to_everyone(self):
        self.assertEqual(self.call("").status_code, 404)
        self.assertEqual(self.call(SECRET).status_code, 404)
        self.lazy.assert_not_called()

    @override_settings(CYCLE_SECRET="short-secret")
    def test_a_short_secret_keeps_it_closed(self):
        self.assertEqual(self.call("short-secret").status_code, 404)
        self.lazy.assert_not_called()

    def test_one_run_at_a_time(self):
        with mock.patch("yawmiyati.cycle_view._try_lock", return_value=False):  # another process is running it
            r = self.call()
        self.assertEqual(r.json(), {"ok": True, "ran": False, "reason": "already_running"})
        self.lazy.assert_not_called()
        self.assertTrue(AuditEvent.objects.filter(action="cycle_run_skipped").exists())

    def test_the_lock_is_released_even_when_the_run_fails(self):
        with mock.patch("yawmiyati.cycle.run", side_effect=RuntimeError("boom")), \
                mock.patch("yawmiyati.cycle_view._unlock") as unlock, self.assertRaises(RuntimeError):
            self.call()
        unlock.assert_called_once()

    def test_not_in_the_api_schema(self):
        from drf_spectacular.generators import SchemaGenerator
        paths = SchemaGenerator().get_schema(request=None, public=True)["paths"]
        self.assertFalse([p for p in paths if "internal" in p or "cycle" in p])

    def test_app_config_keeps_its_on_demand_backup(self):
        from yawmiyati import cycle
        cache.delete(cycle.LOCK)
        self.client.get("/api/v1/app/config/")
        self.lazy.assert_called_once()
        self.assertEqual(self.lazy.call_args.kwargs, {"scheduled": False})
        self.assertFalse(SchedulerHeartbeat.objects.exists())  # unchanged: only scheduled runs beat
        self.assertFalse(AuditEvent.objects.filter(model_name="Cycle").exists())
