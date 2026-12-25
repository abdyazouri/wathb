"""Every admin web panel page, loaded in English, carries no Arabic of its own. The data here is all Latin (names,
cities, titles, references), so any Arabic letter left on a page is a label or a value the panel failed to put in
English. Arabic is allowed only where the page says so: inside an element marked lang="ar" (the switch back to
Arabic, «العربية») or data-verbatim (text shown as it was stored or sent: a donor email, an error HotSMS or the mail
server gave). Each page is read as a person reads it: its text, and the attributes shown (placeholder, title,
aria-label, alt)."""
import datetime
import os
import re
from html.parser import HTMLParser
from unittest import mock

from django.utils import timezone

from accounts.models import BusinessProfile, WorkerProfile
from adminweb.tests.helpers import PanelBase
from fund import chuffed, services as fund_services
from fund.models import Campaign, DailyPayment, EntryKind, ProgrammeWeek
from jobs.models import JobListing
from observers.services import create_observer
from programmes import ledger as L
from programmes import services
from programmes.models import Institution
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker, saturday_on_or_before
from sms.models import SmsMessage

ARABIC = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]+(?:[\s؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿«»،؟٫٬]*[؀-ۿ]+)*")
SHOWN_ATTRIBUTES = ("placeholder", "title", "aria-label", "alt")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
DAY = datetime.timedelta(days=1)


class Reader(HTMLParser):
    """The text a person reads: text nodes and the shown attributes, outside <script>/<style> and outside elements
    marked lang="ar" or data-verbatim."""

    def __init__(self):
        super().__init__()
        self.parts, self.open = [], []  # open: (tag, skipped) for each element not closed yet

    def skipping(self):
        return any(skipped for _, skipped in self.open)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        skipped = tag in ("script", "style") or attrs.get("lang") == "ar" or "data-verbatim" in attrs
        if not (skipped or self.skipping()):
            self.parts += [attrs[name] for name in SHOWN_ATTRIBUTES if attrs.get(name)]
        if tag not in VOID:
            self.open.append((tag, skipped))

    def handle_startendtag(self, tag, attrs):
        if not self.skipping():
            self.parts += [value for name, value in attrs if name in SHOWN_ATTRIBUTES and value]

    def handle_endtag(self, tag):
        if any(open_tag == tag for open_tag, _ in self.open):  # a stray end tag closes nothing
            while self.open.pop()[0] != tag:  # elements HTML lets close without an end tag
                pass

    def handle_data(self, data):
        if not self.skipping() and data.strip():
            self.parts.append(data.strip())


def arabic_in(html):
    reader = Reader()
    reader.feed(html)
    found = []
    for part in reader.parts:
        for match in ARABIC.finditer(part):
            found.append((match.group(0), part[:160]))
    return found


class EnglishPagesTests(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()
        today = timezone.localdate()
        institution = Institution.objects.create(name="Hope Association", kind="ASSOCIATION", notes="Partner")
        self.member, _ = services.create_member(institution=institution, name="Huda Khalil",
                                                email="huda@example.org", role="MANAGER", language="en")
        create_observer(name="Sara Ali", organisation="Tech for Palestine", email="sara@example.org",
                        level="named", language="en", expires_at=today + 60 * DAY)
        _, self.business = make_business("+970599700001", name="Sunrise Bakery")
        self.worker = make_worker("+970599700002", name="Sami Haddad")
        make_business("+970599700003", name="Olive Press", approved=False)  # a pending business in the list
        latin = dict(donor="Gulf Donor", region="Gaza", share_payment_method="Weekly transfer")
        start = saturday_on_or_before(today) - 21 * DAY
        self.statements = make_programme(name="Bakers Support", institution=institution, start=start, weeks=6,
                                         category="", **latin)
        services.add_business(self.statements, self.business, start)
        make_day(self.statements, self.business, self.worker, start + DAY, wage_status="VERIFIED_PAID",
                 proof="WORKER_ACK", title="Morning shift")
        make_day(self.statements, self.business, make_worker("+970599700004", name="Rami Saleh"), start + 2 * DAY,
                 wage_status="AWAITING_ACK", title="Evening shift")
        L.record_payment(self.statements, start, self.business.pk, "INST-REF-1", self.admin)
        wathb_pays = make_programme(name="Wathb Pays Pilot", institution=institution, start=start, weeks=6,
                                    payer="WATHB", **latin)
        _, shop = make_business("+970599700006", name="Corner Shop")
        services.add_business(wathb_pays, shop, start)
        fund = Institution.objects.create(name="Wathb Fund", kind="WATHB_FUND")
        self.fund_programme = make_programme(name="Fund Construction", institution=fund, start=start, weeks=6,
                                             funding_path="FUND", category="CONSTRUCTION", **latin)
        _, builder = make_business("+970599700007", name="Build Co")
        services.add_business(self.fund_programme, builder, start)
        week = ProgrammeWeek.objects.create(programme=self.fund_programme, week_start=start, reserved=12_000)
        fund_services.append_entry("CONSTRUCTION", EntryKind.CREDIT, 50_000, note="test")
        fund_services.append_entry("CONSTRUCTION", EntryKind.RESERVE, -12_000, programme=self.fund_programme,
                                   programme_week=week, note="week")
        make_day(self.fund_programme, builder, make_worker("+970599700005", name="Omar Nasser"), start + DAY,
                 wage_status="VERIFIED_PAID", proof="WORKER_ACK", title="Site work")
        DailyPayment.objects.create(programme=self.fund_programme, business=builder, work_date=start + DAY,
                                    confirmed_workers=1, rate=self.fund_programme.support_rate,
                                    amount=self.fund_programme.support_rate, reference="JP-DAY-1",
                                    recorded_by=self.admin)
        JobListing.objects.update(location_city="Gaza", location_address="Gaza", description="Work")
        WorkerProfile.objects.update(location_city="Gaza")
        BusinessProfile.objects.update(location_city="Gaza", location_address="Omar Mukhtar Street")
        campaign = self.campaign = Campaign.objects.create(fund=fund, title_ar="Spring", title_en="Spring")
        self.donation = chuffed.record(chuffed.Parsed(
            donation_id="d-1", campaign_id="", amount=2500, currency="USD", converted_amount=2500,
            donated_at=timezone.now(), email="donor@example.org", first_name="Dana", category=""), campaign, "CSV")[0]
        SmsMessage.objects.create(phone="+970599700002", purpose="WAGE_REMINDER_WORKER", body="x", dedupe_key="s1",
                                  state="SENT", delivery_status="DELIVERED", attempts=1, total_cost="1")
        SmsMessage.objects.create(phone="+970599700001", purpose="TEST", body="x", dedupe_key="s2", state="FAILED",
                                  attempts=5, provider_http_status=422, provider_code=1500)

    def pages(self):
        p, f = self.statements.pk, self.fund_programme.pk
        w, b = self.worker.worker_profile.pk, self.business.pk
        week = saturday_on_or_before(timezone.localdate()) - 21 * DAY
        return [
            "/ops/", "/ops/security/", "/ops/people/workers/", "/ops/people/workers/new/",
            f"/ops/people/workers/{w}/", f"/ops/people/workers/{w}/edit/", "/ops/people/businesses/",
            "/ops/people/businesses/new/", f"/ops/people/businesses/{b}/", f"/ops/people/businesses/{b}/edit/",
            "/ops/people/welcome/",
            "/ops/fund/campaigns/", "/ops/fund/campaigns/new/", f"/ops/fund/campaigns/{self.campaign.pk}/edit/",
            "/ops/fund/donations/", "/ops/fund/donations/direct/",
            f"/ops/fund/donations/{self.donation.pk}/", "/ops/fund/transfers/", "/ops/fund/pools/", "/ops/fund/check/",
            "/ops/fund/outbox/", "/ops/fund/settings/", "/ops/fund/donations/import/",
            "/ops/programmes/", "/ops/programmes/new/", f"/ops/programmes/{p}/", f"/ops/programmes/{p}/edit/",
            f"/ops/programmes/{p}/businesses/", f"/ops/programmes/{p}/eligible/", f"/ops/programmes/{f}/",
            f"/ops/programmes/{f}/edit/", "/ops/programmes/daily/?from=" + week.isoformat(),
            f"/ops/programmes/reconciliation/?programme={p}&week={week.isoformat()}",
            f"/ops/programmes/reconciliation/?programme={f}&week={week.isoformat()}",
            "/ops/sms/", "/ops/institutions/", f"/ops/institutions/{self.member.institution_id}/", "/ops/observers/",
            "/ops/reports/pilot-summary/", "/ops/audit-log/",
        ]

    def test_no_arabic_on_any_page_in_english(self):
        found = {}
        with mock.patch("sms.hotsms.configured", return_value=False):
            for url in self.pages():
                response = self.client.get(url + ("&" if "?" in url else "?") + "lang=en")
                self.assertEqual(response.status_code, 200, url)
                leaks = arabic_in(response.content.decode())
                if leaks:
                    found[url] = leaks
        self.client.logout()
        for url in ("/ops/login/",):
            leaks = arabic_in(self.client.get(url + "?lang=en").content.decode())
            if leaks:
                found[url] = leaks
        if os.environ.get("SHOW_ARABIC"):
            for url, leaks in found.items():
                print(f"\n== {url}")
                for text, context in dict.fromkeys(leaks):
                    print(f"   «{text}»   in: {context}")
        self.assertEqual(found, {}, "Arabic left on English pages")


class EveryChoiceInEnglishTests(PanelBase):
    """Every value of every choice the panel shows has an English label without Arabic, including states the page
    test's data never reaches."""

    def test_every_value_has_an_english_label(self):
        from accounts.models import Role, VerificationStatus, WalletProvider
        from adminweb.i18n import choice, provider, text
        from fund import daily
        from fund.models import (
            CampaignKind, CampaignStatus, CheckTrigger, DonationSource, EntryKind, OutboxStatus, WeekStatus,
        )
        from observers.models import ObserverLanguage, ObserverLevel
        from programmes.models import (
            BusinessConfirmation, Eligibility, FundingPath, InstitutionKind, MemberRole, Payer, Stage,
        )
        from reserve.models import SeatStatus
        from sms.models import DeliveryStatus, SmsPurpose, SmsState
        t = text("en")
        shown = {}
        for enum in (FundingPath, Payer, Eligibility, ObserverLevel, ObserverLanguage, InstitutionKind, MemberRole,
                     BusinessConfirmation, CampaignKind, CampaignStatus, DonationSource, EntryKind, CheckTrigger,
                     OutboxStatus, WeekStatus, Role):
            for value in enum.values:
                shown[f"{enum.__name__}.{value}"] = choice(t, enum, value)
        for value in (*WalletProvider.values, "OTHER"):
            shown[f"provider.{value}"] = provider(t, value)
        tables = {"stages": Stage.values, "campaign_status": CampaignStatus.values,
                  "business_status": VerificationStatus.values, "seat_statuses": SeatStatus.values,
                  "sms_states": SmsState.values, "sms_purposes": SmsPurpose.values,
                  "sms_deliveries": DeliveryStatus.values,
                  "day_state": (daily.READY, daily.WAITING, daily.HELD, daily.PAID, daily.CLOSED),
                  "worker_status": (daily.CONFIRMED, daily.ABSENT, daily.DISPUTED, daily.AWAITING_WORKER,
                                    daily.NOT_DECLARED)}
        for name, values in tables.items():
            for value in values:
                shown[f"{name}.{value}"] = t[name].get(value)
        missing = {k: v for k, v in shown.items() if not v or ARABIC.search(v)}
        self.assertEqual(missing, {})

    def test_no_english_text_holds_arabic(self):
        from adminweb.i18n import TEXT

        def walk(value, path):
            if isinstance(value, dict):
                for key, inner in value.items():
                    yield from walk(inner, f"{path}.{key}")
            elif isinstance(value, str) and ARABIC.search(value):
                yield path
        self.assertEqual(list(walk(TEXT["en"], "en")), [])
