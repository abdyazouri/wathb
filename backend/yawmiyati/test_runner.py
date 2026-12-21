"""The test runner (settings.test): Django's, with in-memory state reset before every test, so no test inherits
another's (sms.breaker: the HotSMS circuit breaker, kept in memory per process)."""
import unittest

from django.test.runner import DiscoverRunner


class _Result(unittest.TextTestResult):
    def startTest(self, test):
        from sms import breaker
        breaker.reset()
        super().startTest(test)


class Runner(DiscoverRunner):
    def get_resultclass(self):
        base = super().get_resultclass()
        if base is None:
            return _Result
        return type("ResettingResult", (base,), {"startTest": _Result.startTest})
