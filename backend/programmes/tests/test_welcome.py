"""«البداية» (/org/welcome/): the first page after sign-in while the institution has no programme that has started,
with the sample (only when ORG_SAMPLE_URL is set) and the account, what each page of this role shows, how a programme
starts, and the contact line (only when set). Without a programme the sidebar has no dead links."""
from html import unescape

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import Role, User
from programmes import ledger as L
from programmes import wathb
from programmes.models import Institution, MemberRole, Payer
from programmes.tests.helpers import make_member, make_programme
from programmes.views import Fmt

PASSWORD = "Strong-Pass-2026!"
AR = Fmt("ar")
DAY = timezone.timedelta(days=1)
TODAY = timezone.localdate()
SAMPLE = "https://demo.example.org/org/sample/"
SAMPLE_TRACES = ("البيانات التجريبية", "بيانات تجريبية", "شاهدوا المثال", "demo.example.org")


class WelcomeBase(TestCase):
    def setUp(self):
        self.institution = Institution.objects.create(name="جمعية الأمل")

    def member(self, role=MemberRole.MANAGER, lang="ar"):
        programme = make_programme(institution=self.institution, name="مؤقت")
        member = make_member(programme, role, email=f"{role.lower()}-{lang}@example.org", password=PASSWORD)
        programme.delete()  # the institution keeps its member, and has no programme
        member.language = lang
        member.save(update_fields=["language"])
        return member

    def sign_in(self, member):
        self.client.logout()
        return self.client.post(reverse("programmes:login"), {"email": member.user.email, "password": PASSWORD})

    def page(self, path="/org/welcome/"):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return unescape(response.content.decode())


class NoProgrammeTests(WelcomeBase):
    def test_sign_in_opens_the_welcome_page(self):
        member = self.member()
        self.assertRedirects(self.sign_in(member), "/org/welcome/", fetch_redirect_response=False)
        page = self.page()
        for words in ('<h1>أهلًا بكم في حساب <span class="who">جمعية الأمل</span></h1>',
                      '<section class="hello">\n  <img src="/org/assets/wathb-mark-on-dark.svg"',
                      "من هنا تتابعون برنامجكم يومًا بيوم: من عمل، وأين، وهل استلم أجره كاملًا، وأين ذهب كل شيكل من دعمكم.",
                      "حسابكم جاهز. يظهر برنامجكم هنا حين نتفق على المبلغ وموعد البداية.", "افتحوا حسابكم",
                      "ماذا تجدون في الحساب", "كيف يبدأ برنامجكم", "نوقّع معًا مذكرة تفاهم.",
                      "نفتح برنامجكم في التطبيق، وتبدأ أيام العمل.",
                      "لا تظهر في هذا الحساب أرقام الهواتف ولا المحافظ ولا أرقام العمليات، ويظهر العمال بأسماء مستعارة."):
            self.assertIn(words, page)
        for words in SAMPLE_TRACES + ("للتواصل",):
            self.assertNotIn(words, page)
        self.assertIn('<div class="pick one">', page)  # one card, no empty column
        self.assertIn('<div class="pair">', page)  # the steps beside the pages

    def test_the_sidebar_has_only_start_and_dashboard(self):
        self.sign_in(self.member())
        page = self.page()
        nav = page[page.index('<nav class="side"'):page.index("</nav>")]
        self.assertIn('href="/org/welcome/"', nav)
        self.assertIn('href="/org/"', nav)
        self.assertEqual(nav.count("<a "), 2)

    def test_every_role_and_no_dead_link(self):
        for role in (MemberRole.MANAGER, MemberRole.ME, MemberRole.FINANCE):
            with self.subTest(role=role):
                self.sign_in(self.member(role))
                self.assertEqual(self.client.get("/org/welcome/").status_code, 200)
                landed = self.client.get("/org/", follow=True)  # FINANCE lands on its statements
                self.assertEqual(landed.status_code, 200)
                self.assertContains(landed, "حسابكم جاهز")

    def test_what_each_role_finds(self):
        lines = {"الكشوف الأسبوعية": "ملخص كل أسبوع لكل منشأة.", "رصيد البرنامج": "ما حوّلتم، وما دُفع، وما بقي.",
                 "لوحة البرنامج": "أيام العمل والأجور والعمال والمنشآت، وما يحتاج انتباهكم.",
                 "العمال": "أيام كل عامل، باسم مستعار يحمي خصوصيته."}
        expected = {MemberRole.MANAGER: set(lines), MemberRole.ME: {"لوحة البرنامج", "العمال"},
                    MemberRole.FINANCE: {"الكشوف الأسبوعية", "رصيد البرنامج"}}
        for role, shown in expected.items():
            with self.subTest(role=role):
                self.sign_in(self.member(role))
                page = self.page()
                section = page[page.index("ماذا تجدون في الحساب"):]
                for label, about in lines.items():
                    self.assertEqual(f"<b>{label}</b><span>{about}</span>" in section, label in shown, label)

    def test_the_no_programme_page(self):
        self.sign_in(self.member())
        page = self.page("/org/businesses/")
        for words in ("حسابكم جاهز", "لا يوجد برنامج بعد. حين يُفتح برنامجكم، تظهر هنا أيام العمل والأجور والعمال والمنشآت.",
                      "تختارون العمال والمنشآت ومجال العمل، أو تتركون ذلك لوَثْب."):
            self.assertIn(words, page)
        self.assertNotIn("شاهدوا المثال", page)

    def test_in_english(self):
        self.sign_in(self.member(lang="en"))
        page = self.page()
        for words in ('Welcome to the <span class="who">جمعية الأمل</span> account', "Your account is ready.", "How your programme starts",
                      "What you find in the account", ">Start<"):
            self.assertIn(words, page)


@override_settings(ORG_SAMPLE_URL=SAMPLE, ORG_CONTACT_NAME="فريق وَثْب", ORG_CONTACT_PHONE="+970 599 000 000")
class SampleAndContactTests(WelcomeBase):
    def test_the_sample_first_then_the_account(self):
        self.sign_in(self.member())
        page = self.page()
        self.assertLess(page.index("البيانات التجريبية"), page.index("حسابكم</h2>"))
        self.assertIn('<div class="pick">', page)
        self.assertIn(f"برنامج كامل لأربعة أسابيع، كما سيظهر برنامجكم: ١٠٬٠٠٠ شيكل دعم صارت {AR.n(480)} يوم عمل.", page)
        self.assertIn(f'<a class="btn" href="{SAMPLE}?lang=ar">شاهدوا المثال</a>', page)
        nav = page[page.index('<nav class="side"'):page.index("</nav>")]
        self.assertTrue(nav.rstrip().endswith(f'<span>بيانات تجريبية</span></a>'), nav[-200:])
        self.assertIn(f'href="{SAMPLE}?lang=ar"', nav)

    def test_the_sample_in_english_and_on_the_no_programme_page(self):
        self.sign_in(self.member(lang="en"))
        self.assertIn(f'href="{SAMPLE}?lang=en"', self.page())
        self.assertIn("See the sample", self.page("/org/days/"))

    def test_the_contact_line(self):
        self.sign_in(self.member())
        page = self.page()
        self.assertIn('<h2 id="contact-h">للتواصل</h2>', page)
        self.assertIn("<p>فريق وَثْب</p>", page)
        self.assertIn('<a class="btn ghost" href="tel:+970599000000" dir="ltr">+970 599 000 000</a>', page)
        self.assertLess(page.index("كيف يبدأ برنامجكم"), page.index("للتواصل"))  # under the steps
        self.assertGreater(page.index("لا تظهر في هذا الحساب"), page.index("+970 599 000 000"))  # privacy last


class WithProgrammeTests(WelcomeBase):
    def manager_of(self, **programme):
        p = make_programme(institution=self.institution, name="برنامج الأمل", **programme)
        member = make_member(p, MemberRole.MANAGER, email="m@example.org", password=PASSWORD)
        return p, member

    def test_a_started_programme_keeps_the_dashboard(self):
        p, member = self.manager_of()
        self.assertRedirects(self.sign_in(member), "/org/", fetch_redirect_response=False)
        page = self.page()
        n = L.week_number(p, L.current_week(p, TODAY))
        self.assertIn(f"برنامجكم «برنامج الأمل»: الأسبوع {AR.n(n)} من {AR.n(len(L.programme_weeks(p)))}.", page)
        self.assertNotIn("كيف يبدأ برنامجكم", page)
        self.assertIn('<div class="pair one">', page)  # no steps and no contact: no empty column
        nav = page[page.index('<nav class="side"'):page.index("</nav>")]
        self.assertIn('href="/org/welcome/"', nav.split("<a ")[1])  # first in the sidebar
        self.assertIn('href="/org/businesses/"', nav)

    def test_not_started_and_not_funded(self):
        p, member = self.manager_of(start=TODAY + 10 * DAY, payer=Payer.WATHB, support_budget=20_000)
        admin = User.objects.create_user("+970599450009", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        wathb.record_incoming(p, 5_000, TODAY, "BANK-1", admin)
        self.assertRedirects(self.sign_in(member), "/org/welcome/", fetch_redirect_response=False)
        page = self.page()
        self.assertIn(f"برنامجكم «برنامج الأمل» يبدأ في {AR.date(p.start_date)}.", page)
        self.assertIn(f"وصل من تحويلكم {AR.money(5_000)} من {AR.money(20_000)}.", page)
        self.assertIn("كيف يبدأ برنامجكم", page)
        self.assertIn("رصيد البرنامج", page)

    def test_ended(self):
        p, member = self.manager_of(start=TODAY - 40 * DAY)
        self.sign_in(member)
        self.assertIn(f"انتهى برنامجكم «برنامج الأمل» في {AR.date(p.end_date)}.", self.page())

    def test_an_institution_paid_programme_lists_no_balance(self):
        p, member = self.manager_of()
        self.sign_in(member)
        self.assertNotIn("ما حوّلتم، وما دُفع، وما بقي.", self.page())
