"""A circuit breaker around HotSMS, for every SMS this process sends (sms.outbox._attempt; sms.codes checks it first).

- Closed: every send calls HotSMS. A provider failure counts (the request did not reach it, its answer is unsure or
  unreadable, or it answered HTTP 401, 403, 429 or 5xx); any other answer resets the count.
- Open: after FAILURES_TO_OPEN consecutive provider failures, HotSMS is not called for OPEN_FOR. A phone code is then
  answered «busy» at once, without a code row (sms.codes.issue); a queued message waits until the breaker lets it.
- Half open: once OPEN_FOR has passed, one request is let through to test. Its success closes the breaker; its failure
  opens it for another OPEN_FOR. Other requests wait while that one is in flight.

In memory, under a lock: shared by every request and thread of this process, with no table and no setting. Each
gunicorn worker keeps its own, so a service with two workers can call HotSMS up to FAILURES_TO_OPEN times per worker
before both are open.
"""
import datetime
import threading

from django.utils import timezone

FAILURES_TO_OPEN = 3
OPEN_FOR = datetime.timedelta(minutes=3)
PROVIDER_FAILURE_STATUSES = (401, 403, 429)

_lock = threading.Lock()
_state = {"failures": 0, "opened_at": None, "probing": False}


def reset():
    """Closed, with no failures (tests; a fresh process starts so)."""
    with _lock:
        _state.update(failures=0, opened_at=None, probing=False)


def snapshot():
    with _lock:
        return dict(_state)


def _open_until(now):
    return _state["opened_at"] is not None and now < _state["opened_at"] + OPEN_FOR


def blocked(now=None):
    """True while HotSMS must not be called: open and its time not over, or the one test request is in flight.
    Takes nothing: sms.codes asks this before making a code."""
    now = now or timezone.now()
    with _lock:
        return _open_until(now) or (_state["opened_at"] is not None and _state["probing"])


def acquire(now=None):
    """Whether this request may call HotSMS now. In the half-open state the first one to ask becomes the test request;
    whoever gets True must then call success(), failure() or release()."""
    now = now or timezone.now()
    with _lock:
        if _state["opened_at"] is None:
            return True
        if _open_until(now) or _state["probing"]:
            return False
        _state["probing"] = True
        return True


def success():
    with _lock:
        _state.update(failures=0, opened_at=None, probing=False)


def failure(now=None):
    now = now or timezone.now()
    with _lock:
        _state["failures"] += 1
        if _state["probing"] or _state["failures"] >= FAILURES_TO_OPEN:
            _state.update(opened_at=now, probing=False)


def release():
    """The request let through did not reach HotSMS for a reason of ours (not configured): nothing learned."""
    with _lock:
        _state["probing"] = False


def reopens_at():
    with _lock:
        return _state["opened_at"] + OPEN_FOR if _state["opened_at"] else None


def provider_failed(answer):
    """An answer that says HotSMS is not working for us (as opposed to a refusal of this one message)."""
    return (answer.payload is None or answer.http_status >= 500
            or answer.http_status in PROVIDER_FAILURE_STATUSES)
