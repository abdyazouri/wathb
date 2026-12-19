"""«إلغاء البرنامج قبل بدايته» for every programme (POST /api/v1/admin/programmes/<id>/cancel/): a fund programme, an
institution programme and a «وَثْب يدفع عنكم» one; only before the start and once; its memberships end that day, it is
never linked again, it leaves the donors' choices, the fund's weekly check and the business suggestions; open
opportunities are relinked; audited with who and why; a WATHB balance keeps its own refund rule; can_cancel."""
import datetime

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Role, User
from audit.models import AuditEvent
from fund import donor, services as fund_services, weekly
from fund.models import ProgrammeWeek
from jobs.models import JobListing, JobListingStatus
from programmes import services
from programmes.admin_api import programme_json, suggested_businesses
from programmes.models import FundingPath, Institution, InstitutionKind, Payer, Programme
from programmes.summary import summary
from programmes.tests.helpers import make_business, make_member, make_programme, saturday_on_or_before
from programmes.views import Fmt

DAY = datetime.timedelta(days=1)
TODAY = timezone.localdate()
START = saturday_on_or_before(TODAY) + 14 * DAY  # a Saturday two to three weeks away
URL = "/api/v1/admin/programmes/{}/"


class CancelBase(TestCase):
    phone = 0

    def setUp(self):
        self.admin = User.objects.create_user("+970599630001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def business(self, category="CONSTRUCTION"):
        CancelBase.phone += 1
        _, b = make_business(f"+97059964{CancelBase.phone:04d}", name=f"ورشة {CancelBase.phone}")
        b.capacity, b.category = 2, category
        b.save(update_fields=["capacity", "category"])
        return b

    def fund_programme(self, start=START, category="CONSTRUCTION", businesses=2):
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        p = Programme.objects.create(
            institution=fund, name="برنامج الصندوق", start_date=start, end_date=start + 27 * DAY,
            reference_daily_wage=4000, support_per_day=2000, support_cap_per_day=2000, support_budget=1_000_000,
            category=category, funding_path=FundingPath.FUND, share_payment_method="x")
        for _ in range(businesses):
            services.add_business(p, self.business(category), start)
        return p

    def job(self, business, day):
        return JobListing.objects.create(
            business=business, title="فرصة", description="d", location_address="غزة", location_city="غزة",
            work_date=day, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=4000,
            num_workers_needed=1, status=JobListingStatus.PUBLISHED, published_at=timezone.now())

    def cancel(self, programme, note="ألغت الجهة البرنامج"):
        return self.api.post(URL.format(programme.pk) + "cancel/", {"note": note}, format="json")


class FundProgrammeCancelTests(CancelBase):
    def setUp(self):
        super().setUp()
        self.programme = self.fund_programme()
        self.members = list(self.programme.memberships.select_related("business"))
        ProgrammeWeek.objects.create(programme=self.programme, week_start=START, reserved=0)  # activated already
        self.open_job = self.job(self.members[0].business, START)
        services.relink_open_jobs(self.members[0].business)
        self.open_job.refresh_from_db()

    def test_cancelled_supports_nothing(self):
        self.assertEqual(self.open_job.programme_id, self.programme.pk)  # linked before
        self.assertIn("CONSTRUCTION", donor.choosable_categories())
        self.assertEqual([w["programme"].pk for w in weekly.waiting(START + 7 * DAY)], [self.programme.pk])
        self.assertEqual(fund_services.neediest_category(), "CONSTRUCTION")
        self.assertNotIn(self.members[0].business.pk,
                         [r["id"] for r in suggested_businesses("CONSTRUCTION", START, START + 6 * DAY)])

        r = self.cancel(self.programme)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["cancelled_on"], r.data["stage"], r.data["stage_display"], r.data["can_cancel"]),
                         (TODAY.isoformat(), "CANCELLED", "أُلغي", False))
        self.assertEqual({b["left_on"] for b in r.data["businesses"]}, {TODAY.isoformat()})  # memberships ended

        self.open_job.refresh_from_db()
        self.assertIsNone(self.open_job.programme_id)  # relinked
        for m in self.members:
            self.assertIsNone(services.programme_for(m.business, START))
            self.assertIsNone(services.programme_for(m.business, START + 7 * DAY))
        self.assertNotIn("CONSTRUCTION", donor.choosable_categories())
        self.assertEqual(weekly.waiting(START + 7 * DAY), [])
        self.assertIsNone(fund_services.neediest_category())
        self.assertIsNone(fund_services.daily_support("CONSTRUCTION"))
        suggested = [r["id"] for r in suggested_businesses("CONSTRUCTION", START, START + 6 * DAY)]
        self.assertTrue(all(m.business.pk in suggested for m in self.members))  # free for another programme

        event = AuditEvent.objects.get(action="programme_cancelled")
        self.assertEqual((event.actor, event.object_id, event.details["note"], event.details["memberships_ended"]),
                         (self.admin, str(self.programme.pk), "ألغت الجهة البرنامج", 2))
        self.assertEqual(AuditEvent.objects.filter(action="programme_business_left").count(), 2)
        self.assertTrue(AuditEvent.objects.filter(action="job_programme_unlinked", object_id=str(self.open_job.pk),
                                                  details__reason="business_left").exists())

    def test_a_business_can_join_another_programme_then(self):
        self.cancel(self.programme)
        other = self.fund_programme(businesses=0)
        services.add_business(other, self.members[0].business, START)
        self.assertEqual(services.programme_for(self.members[0].business, START), None)  # no activated week yet
        ProgrammeWeek.objects.create(programme=other, week_start=START, reserved=0)
        self.assertEqual(services.programme_for(self.members[0].business, START), other)

    def test_nothing_more_to_change_after(self):
        self.cancel(self.programme)
        url = URL.format(self.programme.pk)
        r = self.api.patch(url, {"name": "اسم آخر"}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "cancelled"))
        r = self.api.post(url + "businesses/", {"business_ids": [self.business().pk]}, format="json")
        self.assertEqual((r.status_code, r.data["error"]), (400, "cancelled"))
        self.assertEqual(self.api.get(url + "suggested-businesses/").data, [])
        with self.assertRaises(ValueError):
            services.add_business(self.programme, self.business(), START)

    def test_shown_as_cancelled_in_the_lists(self):
        self.cancel(self.programme)
        row = next(p for p in self.api.get("/api/v1/admin/programmes/").data if p["id"] == self.programme.pk)
        self.assertEqual((row["stage"], row["stage_display"], row["can_cancel"]), ("CANCELLED", "أُلغي", False))
        institution = self.api.get(f"/api/v1/admin/institutions/{self.programme.institution_id}/").data
        self.assertEqual(institution["programmes"][0]["stage"], "CANCELLED")


class InstitutionProgrammeCancelTests(CancelBase):
    def test_cancel_an_institution_programme(self):
        programme = make_programme(start=START, weeks=4, eligibility="OPEN")
        business = self.business()
        services.add_business(programme, business, START)
        job = self.job(business, START + DAY)
        services.relink_open_jobs(business)
        job.refresh_from_db()
        self.assertEqual(job.programme_id, programme.pk)
        r = self.cancel(programme, note="")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["businesses"][0]["left_on"], TODAY.isoformat())
        job.refresh_from_db()
        self.assertIsNone(job.programme_id)
        self.assertIsNone(services.programme_for(business, START + DAY))
        self.assertEqual(AuditEvent.objects.get(action="programme_cancelled").details["note"], "")

    def test_refused_on_or_after_the_start_and_twice(self):
        started = make_programme(start=TODAY, weeks=2)
        r = self.cancel(started)
        self.assertEqual((r.status_code, r.data["error"]), (400, "started"))
        self.assertIn("بدأ البرنامج", r.data["detail"])
        self.assertIsNone(Programme.objects.get(pk=started.pk).cancelled_on)
        later = make_programme(start=START, weeks=2, institution=started.institution)
        self.assertEqual(self.cancel(later).status_code, 200)
        r = self.cancel(later)
        self.assertEqual((r.status_code, r.data["error"], r.data["detail"]),
                         (400, "already_cancelled", "أُلغي البرنامج من قبل."))
        self.assertEqual(AuditEvent.objects.filter(action="programme_cancelled").count(), 1)
        self.assertEqual(self.api.post(URL.format(999999) + "cancel/", {}, format="json").status_code, 404)

    def test_only_admins(self):
        programme = make_programme(start=START, weeks=2)
        _, b = make_business("+970599649999")
        api = APIClient()
        api.force_authenticate(b.user)
        self.assertEqual(api.post(URL.format(programme.pk) + "cancel/", {}, format="json").status_code, 403)
        self.assertIsNone(Programme.objects.get(pk=programme.pk).cancelled_on)

    def test_can_cancel(self):
        later = make_programme(start=START, weeks=2)
        started = make_programme(start=TODAY, weeks=2, institution=later.institution)
        ended = make_programme(start=TODAY - 40 * DAY, weeks=2, institution=later.institution)
        rows = {p["id"]: p["can_cancel"] for p in self.api.get("/api/v1/admin/programmes/").data}
        self.assertEqual((rows[later.pk], rows[started.pk], rows[ended.pk]), (True, False, False))
        self.assertTrue(self.api.get(URL.format(later.pk)).data["can_cancel"])
        self.assertFalse(programme_json(later)["can_cancel"])  # no viewer: never
        _, b = make_business("+970599649998")
        self.assertFalse(programme_json(later, user=b.user)["can_cancel"])  # not an admin
        self.cancel(later)
        self.assertFalse(self.api.get(URL.format(later.pk)).data["can_cancel"])

    def test_one_wording_for_the_stage(self):
        """The admin API says what the apps say (app_rules programme_stage): «قبل البدء», «جارٍ», «منتهٍ», «أُلغي»."""
        later = make_programme(start=START, weeks=2)
        running = make_programme(start=TODAY, weeks=2, institution=later.institution)
        ended = make_programme(start=TODAY - 40 * DAY, weeks=2, institution=later.institution)
        cancelled = make_programme(start=START, weeks=2, institution=later.institution)
        self.cancel(cancelled)
        rows = {p["id"]: (p["stage"], p["stage_display"]) for p in self.api.get("/api/v1/admin/programmes/").data}
        expected = {later.pk: ("BEFORE_START", "قبل البدء"), running.pk: ("RUNNING", "جارٍ"),
                    ended.pk: ("ENDED", "منتهٍ"), cancelled.pk: ("CANCELLED", "أُلغي")}
        self.assertEqual({pk: rows[pk] for pk in expected}, expected)
        labels = self.api.get("/api/v1/app/rules/").data["labels"]["programme_stage"]
        self.assertEqual(labels, {code: text for code, text in expected.values()})


class InstitutionSeesCancelledTests(CancelBase):
    """The institution's own portal (/org/ and its API) and the summary say «أُلغي», never the date stage."""

    def setUp(self):
        super().setUp()
        self.programme = make_programme(start=START, weeks=4)
        self.other = make_programme(start=START + 28 * DAY, weeks=2, institution=self.programme.institution,
                                    name="برنامج آخر")
        self.member = make_member(self.programme, email="cancelled-view@example.org")
        self.org = APIClient()
        self.org.force_authenticate(self.member.user)
        # The portal's own sign-in (its session expiry needs it), as test_pages does.
        r = self.client.post(reverse("programmes:login"), {"email": "cancelled-view@example.org",
                                                          "password": "Strong-Pass-2026!"})
        self.assertEqual(r.status_code, 302)

    def org_stages(self):
        return {p["id"]: p["stage"] for p in self.org.get("/api/v1/org/me/").data["programmes"]}

    def test_org_api_and_summary(self):
        self.assertEqual(self.org_stages()[self.programme.pk], "BEFORE_START")
        self.assertEqual(self.org.get(f"/api/v1/org/programmes/{self.programme.pk}/summary/").data["stage"],
                         "BEFORE_START")
        self.assertEqual(self.cancel(self.programme).status_code, 200)
        self.assertEqual(self.org_stages(), {self.programme.pk: "CANCELLED", self.other.pk: "BEFORE_START"})
        self.assertEqual(self.org.get(f"/api/v1/org/programmes/{self.programme.pk}/summary/").data["stage"],
                         "CANCELLED")
        self.assertEqual(self.api.get(f"/api/v1/admin/programmes/{self.programme.pk}/summary/").data["stage"],
                         "CANCELLED")
        self.assertEqual(summary(self.other)["stage"], "BEFORE_START")

    def test_portal_pages(self):
        url = reverse("programmes:dashboard") + f"?programme={self.programme.pk}"
        before = self.client.get(url).content.decode()
        self.assertNotIn("أُلغي", before)
        self.assertIn("الأسبوع", before)
        self.assertEqual(self.cancel(self.programme).status_code, 200)
        html = self.client.get(url).content.decode()
        self.assertIn('<em class="cancelled">أُلغي</em>', html)  # the header, next to the period
        self.assertIn(f"أُلغي البرنامج في {Fmt('ar').date(TODAY)}", html)  # instead of «الأسبوع ١ من ٤»
        self.assertNotIn("الأسبوع ١ من", html)
        self.assertIn(f"{self.programme.name} · أُلغي</option>", html)  # the programme picker
        self.assertIn(f">{self.other.name}</option>", html)
        for name in ("programmes:businesses", "programmes:reports", "programmes:report-print"):
            with self.subTest(page=name):
                self.assertIn("أُلغي", self.client.get(reverse(name)).content.decode())
        # The other programme, not cancelled, shows its week as before.
        other = self.client.get(reverse("programmes:dashboard") + f"?programme={self.other.pk}").content.decode()
        self.assertNotIn('class="cancelled"', other)
        self.assertIn("الأسبوع", other)

    def test_english(self):
        self.member.language = "en"
        self.member.save(update_fields=["language"])
        self.cancel(self.programme)
        html = self.client.get(reverse("programmes:dashboard") + f"?programme={self.programme.pk}").content.decode()
        self.assertIn('<em class="cancelled">Cancelled</em>', html)
        self.assertIn("The programme was cancelled on", html)


class WathbProgrammeCancelTests(CancelBase):
    """The general endpoint cancels a «وَثْب يدفع عنكم» programme with the same money rule as money/cancel/."""

    def wathb_programme(self, name):
        programme = make_programme(start=START, weeks=4, payer=Payer.WATHB, support_budget=5_000, name=name,
                                   support_per_day=2500, support_cap_per_day=2500)
        business = self.business()
        services.add_business(programme, business, START)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api.post(URL.format(programme.pk) + "money/incoming/", {"amount": 5_000, "reference": f"I-{name}"},
                              format="json")
        self.assertEqual(r.status_code, 200, r.data)
        return programme, business

    def test_same_money_through_either_endpoint(self):
        general, b1 = self.wathb_programme("عام")
        old, b2 = self.wathb_programme("قديم")
        job = self.job(b1, START + DAY)
        services.relink_open_jobs(b1)
        job.refresh_from_db()
        self.assertEqual(job.programme_id, general.pk)  # funded: supported
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.cancel(general).status_code, 200)
            r = self.api.post(URL.format(old.pk) + "money/cancel/", {"note": "x"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        balances = [self.api.get(URL.format(p.pk) + "money/").data["balance"] for p in (general, old)]
        for b in balances:
            self.assertEqual((b["cancelled_on"], b["return_deadline"], b["returnable"]["amount"], b["return_due"]),
                             (TODAY.isoformat(), (TODAY + 14 * DAY).isoformat(), 5_000, True))
        self.assertEqual({k: v for k, v in balances[0].items() if k != "keep_for_next"},
                         {k: v for k, v in balances[1].items() if k != "keep_for_next"})
        job.refresh_from_db()
        self.assertIsNone(job.programme_id)
        self.assertIsNone(services.programme_for(b2, START + DAY))
        self.assertEqual(AuditEvent.objects.filter(action="programme_cancelled").count(), 2)  # one implementation
        for p in (general, old):
            self.assertEqual(set(p.memberships.values_list("left_on", flat=True)), {TODAY})

    def test_old_endpoint_keeps_its_errors(self):
        programme, _ = self.wathb_programme("قديم")
        url = URL.format(programme.pk) + "money/cancel/"
        self.assertEqual(self.api.post(url, {}, format="json").status_code, 200)
        r = self.api.post(url, {}, format="json")
        self.assertEqual((r.status_code, r.data["error"], r.data["detail"]),
                         (400, "already_cancelled", "أُلغي البرنامج من قبل."))
        other = make_programme(start=START, weeks=2)
        self.assertEqual(self.api.post(URL.format(other.pk) + "money/cancel/", {}, format="json").status_code, 404)
