"""The Django admin exists only outside production: in production /django-admin/ is not routed."""
import importlib

from django.test import SimpleTestCase, override_settings
from django.urls import NoReverseMatch, clear_url_caches, resolve, Resolver404, reverse

import yawmiyati.urls


def reload_urls():
    clear_url_caches()
    importlib.reload(yawmiyati.urls)


class DjangoAdminOffInProductionTests(SimpleTestCase):

    def tearDown(self):
        reload_urls()  # back to the test settings' URLs for the other tests

    @override_settings(IS_PRODUCTION=True)
    def test_not_routed_in_production(self):
        reload_urls()
        with self.assertRaises(Resolver404):
            resolve("/django-admin/")
        with self.assertRaises(Resolver404):
            resolve("/django-admin/login/")
        with self.assertRaises(NoReverseMatch):
            reverse("admin:index")
        self.assertEqual(self.client.get("/django-admin/").status_code, 404)
        self.assertEqual(self.client.get("/django-admin/login/").status_code, 404)
        # The audited admin app's API is still routed.
        resolve("/api/v1/admin/audit-log/")

    @override_settings(IS_PRODUCTION=False)
    def test_available_for_local_development(self):
        reload_urls()
        self.assertEqual(reverse("admin:index"), "/django-admin/")

    def test_production_settings_say_production(self):
        source = open(importlib.util.find_spec("yawmiyati.settings.production").origin, encoding="utf-8").read()
        self.assertIn("\nIS_PRODUCTION = True\n", source)
