"""Every text key a donor-portal template uses exists in both languages (a missing key renders as nothing)."""
import re
from pathlib import Path

from django.test import SimpleTestCase

from fund.i18n import TEXT

TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "fund"
KEY = re.compile(r"\bt\.([A-Za-z_][A-Za-z0-9_]*)")


class TemplateKeyTests(SimpleTestCase):
    def test_every_key_a_template_uses_exists_in_both_languages(self):
        used = {}
        for path in sorted(TEMPLATES.glob("*.html")):
            for key in KEY.findall(path.read_text(encoding="utf-8")):
                used.setdefault(key, path.name)
        self.assertTrue(used)
        for lang in ("en", "ar"):
            missing = sorted(f"{key} ({name})" for key, name in used.items() if key not in TEXT[lang])
            self.assertEqual(missing, [], f"keys missing from fund/i18n.py [{lang}]")

    def test_both_languages_have_the_same_keys(self):
        self.assertEqual(sorted(set(TEXT["en"]) ^ set(TEXT["ar"])), [])
