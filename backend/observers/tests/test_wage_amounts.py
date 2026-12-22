"""The observer dashboard shows a wage to the agora: 6250 agorot is «62.50 ₪», never «62 ₪»."""
from observers.tests.test_observers import ObserverTestBase
from wages.models import WageObligation


class WageAmountTests(ObserverTestBase):
    def test_the_dashboard_shows_62_50_for_6250_agorot(self):
        WageObligation.objects.update(amount=6250)
        status, body = self.dashboard(self.signed_in(self.make_observer()))
        self.assertEqual(status, 200)
        self.assertIn("<bdi>62.50 ₪</bdi>", body)
        self.assertNotIn("<bdi>62 ₪</bdi>", body)
