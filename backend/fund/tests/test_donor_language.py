"""«بوابة المتبرع» on the home page keeps the home page's language through the redirect to the donor sign-in."""
import re

from django.test import TestCase


class DonorLanguageFromHomeTests(TestCase):
    def follow_donor_button(self, home_url):
        home = self.client.get(home_url).content.decode()
        href = re.search(r'<a class="btn ghost" href="([^"]+)"', home).group(1)
        return self.client.get(href, follow=True)

    def test_arabic_home_opens_the_arabic_sign_in(self):
        page = self.follow_donor_button("/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.request["PATH_INFO"], "/donor/login/")
        self.assertContains(page, '<html lang="ar" dir="rtl">')

    def test_english_home_opens_the_english_sign_in(self):
        page = self.follow_donor_button("/?lang=en")
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, '<html lang="en" dir="ltr">')

    def test_without_a_language_the_sign_in_keeps_its_default(self):
        self.assertRedirects(self.client.get("/donor/"), "/donor/login/", fetch_redirect_response=False)
