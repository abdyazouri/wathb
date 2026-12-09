"""Worker counts with Arabic number agreement (the programme activation notification)."""
from django.test import SimpleTestCase

from yawmiyati.money import workers_count


class WorkersCountTests(SimpleTestCase):
    def test_agreement(self):
        self.assertEqual(workers_count(1), "عامل واحد")
        self.assertEqual(workers_count(2), "عاملَين")
        self.assertEqual(workers_count(3), "٣ عمال")
        self.assertEqual(workers_count(10), "١٠ عمال")
        self.assertEqual(workers_count(11), "١١ عاملًا")
        self.assertEqual(workers_count(100), "١٠٠ عاملًا")
