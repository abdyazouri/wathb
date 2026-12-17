"""The demo service only (settings.DEMO_MODE): one clock for the whole server, the demo clock.

When the admin moves a programme's demo clock (reserve/demo.py), the server's time moves with it: install() makes
django.utils.timezone.now() return real time + the demo offset, so every date and time check in the flow (opening and
confirming completions, the business's and the worker's buttons, wages, payouts, disputes, refunds, the scheduled cycle)
sees the same moment as the walk. Installed by ReserveConfig.ready() only when DEMO_MODE is on: production never
installs it, and its time is untouched. The offset is read from the database at most every two seconds (every worker
process follows a move within that), and set at once in the process that made the move.
"""
import datetime
import threading

from django.utils import timezone as tz

_real_now = tz.now
_local = threading.local()
_cache = {"offset": datetime.timedelta(0), "read_at": None}
REFRESH = datetime.timedelta(seconds=2)


def real_now():
    return _real_now()


def offset():
    now = _real_now()
    if _cache["read_at"] is not None and now - _cache["read_at"] < REFRESH:
        return _cache["offset"]
    if getattr(_local, "reading", False):  # a query made while reading must not read again
        return _cache["offset"]
    _local.reading = True
    try:
        from reserve.models import DemoClock
        seconds = DemoClock.objects.order_by("-offset_seconds").values_list("offset_seconds", flat=True).first()
        _cache["offset"] = datetime.timedelta(seconds=max(0, seconds or 0))
    except Exception:  # noqa: BLE001: before the table exists (migrate), the real time
        pass
    finally:
        _local.reading = False
        _cache["read_at"] = now
    return _cache["offset"]


def shifted_now():
    return _real_now() + offset()


def installed():
    return tz.now is shifted_now


def _bound_defaults():
    """Model fields declared with default=timezone.now hold the function itself, not the name."""
    from django.apps import apps
    return [f for model in apps.get_models() for f in model._meta.concrete_fields
            if f.default in (_real_now, shifted_now)]


def _point_defaults(fn):
    for field in _bound_defaults():
        field.default = fn
        field.__dict__.pop("_get_default", None)  # Field caches the default's callable


def install():
    _cache["read_at"] = None  # read the offset from the database on first use
    tz.now = shifted_now
    _point_defaults(shifted_now)


def uninstall():
    tz.now = _real_now
    _point_defaults(_real_now)
    set_offset(datetime.timedelta(0))


def set_offset(value):
    _cache["offset"], _cache["read_at"] = value, _real_now()
