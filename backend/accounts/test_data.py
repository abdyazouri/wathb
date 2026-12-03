"""Test data: businesses and workers flagged is_test (the Google Play review accounts and the
pre-trial test businesses).

They never count: the pilot summary and the observer (T4P) dashboard leave them and their records out.
They are also kept apart from real users: a test worker sees and applies only to test businesses' work
opportunities, and a real worker never sees those. Admins see everything.
"""
from django.db.models import Q


def test_business(path=""):
    """Q for records whose business profile (at `path`, e.g. "job__business__") is test data."""
    return Q(**{f"{path}is_test": True})


def test_worker(path=""):
    """Q for records whose worker user (at `path`, e.g. "worker__") is test data."""
    return Q(**{f"{path}worker_profile__is_test": True})


def test_work(job="job__", worker="worker__"):
    """Q for an application or assignment (or a record reached through one, with longer paths) whose
    job's business or whose worker is test data."""
    return test_business(f"{job}business__") | test_worker(worker)


def is_test_worker(user):
    profile = getattr(user, "worker_profile", None)
    return bool(profile and profile.is_test)


def is_test_user(user):
    """A test worker or a test business (their reports and blocks are test data too)."""
    if is_test_worker(user):
        return True
    business = getattr(user, "business_profile", None)
    return bool(business and business.is_test)


def jobs_for_worker(qs, user):
    """A worker only sees work opportunities from businesses on the same side (test or real)."""
    return qs.filter(business__is_test=is_test_worker(user))
