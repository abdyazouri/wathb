"""POST /internal/cycle/ — the scheduler's way in: the Render cron job calls it every 15 minutes, with the shared secret
in the X-Cycle-Secret header, and it runs the cycle as a scheduled run (yawmiyati.cycle.run(scheduled=True)): the
heartbeat "run_cycle" is written, the fund's check is recorded as SCHEDULE, and the SMS go out inline, not on a thread
a finished request could cut off.

- Without the right secret, or with any other method, or while CYCLE_SECRET is unset or shorter than 32 characters,
  it answers 404 like any unknown address, so it is not discoverable. A plain Django view outside /api/v1/: not part
  of the API's documented surface.
- One run at a time (a PostgreSQL advisory lock): a call while one runs returns at once without running.
- Each call that runs (or finds one running) writes an audit event, which the admin web panel's audit log shows.
- app/config keeps its own on-demand backup (yawmiyati.cycle.run_throttled), unchanged.
"""
import hashlib
import hmac
import time

from django.conf import settings
from django.db import connection
from django.http import Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from yawmiyati.request_ip import client_ip

HEADER = "X-Cycle-Secret"
MIN_SECRET = 32
LOCK_KEY = int.from_bytes(hashlib.sha256(b"yawmiyati-scheduled-cycle").digest()[:8], "big", signed=True)


def _authorised(request):
    secret = str(getattr(settings, "CYCLE_SECRET", "") or "")
    given = str(request.headers.get(HEADER, "") or "")
    return (request.method == "POST" and len(secret) >= MIN_SECRET
            and hmac.compare_digest(given.encode(), secret.encode()))


def _try_lock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_KEY])
        return cursor.fetchone()[0]


def _unlock():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_KEY])


def _audit(request, action, **details):
    from audit.models import AuditEvent
    AuditEvent.objects.create(actor=None, action=action, model_name="Cycle", object_id="run_cycle", details=details,
                              ip_address=client_ip(request))


@csrf_exempt
def run_scheduled(request):
    if not _authorised(request):
        raise Http404
    from yawmiyati import cycle
    if not _try_lock():
        _audit(request, "cycle_run_skipped", reason="already_running")
        return JsonResponse({"ok": True, "ran": False, "reason": "already_running"})
    started = time.monotonic()
    try:
        cycle.run(scheduled=True)
    finally:
        _unlock()
    beat = cycle.heartbeat()
    failed = beat.steps_failed if beat else None
    _audit(request, "cycle_run_scheduled", steps_failed=failed, seconds=round(time.monotonic() - started, 1))
    return JsonResponse({"ok": True, "ran": True, "steps_failed": failed})
