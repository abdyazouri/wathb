"""The client's IP address: the one function for audit rows and per-IP limits.

On Render a request reaches the app through proxies, so REMOTE_ADDR is the nearest proxy, not the client.
X-Forwarded-For is a comma-separated list that the client can start with anything it likes; each proxy then appends
the address it received the request from, at the right. So only the entries our own proxies appended can be
believed, counted from the right: the TRUSTED_PROXY_HOPS-th entry from the right is the address the outermost trusted
proxy saw. Never the first entry (that one is the client's to write).

TRUSTED_PROXY_HOPS = 0 ignores the header (REMOTE_ADDR only: no proxy, e.g. runserver). A header with fewer entries
than the trusted hops did not come through them all, so it is ignored too, as is an entry that is not an address.
"""
import ipaddress

from django.conf import settings


def _address(value):
    try:
        return str(ipaddress.ip_address((value or "").strip()))
    except ValueError:
        return None


def forwarded_chain(request):
    return [part.strip() for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part.strip()]


def client_ip(request):
    remote = _address(request.META.get("REMOTE_ADDR"))
    hops = getattr(settings, "TRUSTED_PROXY_HOPS", 0)
    chain = forwarded_chain(request)
    if hops <= 0 or len(chain) < hops:
        return remote
    return _address(chain[-hops]) or remote
