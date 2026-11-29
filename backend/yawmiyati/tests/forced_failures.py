"""Forced failures for the rollback tests: an audit entry or dispute record that cannot be saved.

Each failure is forced twice: as a real database error (the transaction is aborted) and as a
plain Python error (the database would happily commit, so only a helper that lets it raise keeps
the action from being saved).
"""
from unittest import mock

from django.db import connection

from audit.models import AuditEvent
from disputes.models import Dispute

SERVER_ERROR = "حدث خطأ في الخادم. الرجاء المحاولة لاحقاً."


def database_error(*args, **kwargs):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1/0")  # DataError: division by zero


FAILURES = {"database error": database_error, "python error": RuntimeError("forced failure")}


def audit_fails(failure):
    return mock.patch.object(AuditEvent.objects, "create", side_effect=failure)


def dispute_fails(failure):
    return mock.patch.object(Dispute.objects, "create", side_effect=failure)


def audit_fails_when(failure, matches):
    """Only the audit entries for which matches(**fields) is true fail; the others are saved."""
    real_create = AuditEvent.objects.create

    def create(**fields):
        if matches(**fields):
            if callable(failure):
                return failure()
            raise failure
        return real_create(**fields)

    return mock.patch.object(AuditEvent.objects, "create", side_effect=create)


class RollbackAssertions:
    """Mixin for APITransactionTestCase: the request fails with the Arabic server error and
    snapshot() is unchanged, for every forced failure."""

    def setUp(self):
        super().setUp()
        self.client.raise_request_exception = False

    def assert_rolls_back(self, patcher, request, snapshot):
        before = snapshot()
        for name, failure in FAILURES.items():
            with self.subTest(failure=name):
                with patcher(failure):
                    response = request()
                self.assertEqual(response.status_code, 500)
                self.assertEqual(response.json()["detail"], SERVER_ERROR)
                self.assertEqual(snapshot(), before)
        return before
