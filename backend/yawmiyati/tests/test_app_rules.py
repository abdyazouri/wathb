"""GET /api/v1/app/rules/: the business rules the iPhone app shows come from the server (no app build to change
them): every status of the backend has its label, the sectors and wage bases follow the models, and the deadline
sentences follow the constants."""
from django.test import TestCase
from django.urls import reverse

from assignments.models import AssignmentStatus, AttendanceStatus, CompletionStatus
from jobs import categories
from jobs.models import ApplicationStatus, JobListingStatus, WageBasis
from wages.models import WageObligationStatus
from yawmiyati import app_rules


class AppRulesTests(TestCase):
    def setUp(self):
        self.data = self.client.get(reverse("app-rules")).json()

    def test_public_and_complete_for_every_status(self):
        labels = self.data["labels"]
        for kind, choices in (("job", JobListingStatus), ("application_worker", ApplicationStatus),
                              ("application_business", ApplicationStatus), ("assignment", AssignmentStatus),
                              ("wage_worker", WageObligationStatus), ("wage_business", WageObligationStatus),
                              ("completion", CompletionStatus), ("attendance", AttendanceStatus)):
            missing = set(choices.values) - set(labels[kind])
            self.assertFalse(missing, f"{kind}: {missing}")

    def test_lists_follow_the_models(self):
        self.assertEqual([o["value"] for o in self.data["lists"]["category"]], categories.codes(active_only=True))
        self.assertEqual({o["value"] for o in self.data["lists"]["wage_basis"]}, set(WageBasis.values))
        self.assertEqual(self.data["labels"]["category"]["FOOD"], "مطاعم ومطابخ")

    def test_deadline_sentences_follow_the_constants(self):
        self.assertIn("٢٤ ساعة", self.data["texts"]["completion_request_worker"])
        with self.settings():
            original = app_rules.AUTO_CONFIRM_HOURS
            app_rules.AUTO_CONFIRM_HOURS = 12
            try:
                self.assertIn("١٢ ساعة", app_rules.texts()["completion_request_worker"])
            finally:
                app_rules.AUTO_CONFIRM_HOURS = original
        self.assertEqual(self.data["limits"]["unpaid_alert_days"], 3)
