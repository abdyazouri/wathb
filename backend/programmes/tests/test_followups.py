"""Task 1 follow-up: pseudonyms in OPEN programmes, linking published opportunities, 24-hour institution refresh
tokens, reports opening on the latest month with days, and one valid set-password link per member."""
import datetime
from urllib.parse import urlparse

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from assignments.models import Assignment, AssignmentStatus
from audit.models import AuditEvent
from jobs.models import ApplicationStatus, JobApplication, JobListing
from programmes import services
from programmes.management.commands import seed_org_demo as demo
from programmes.models import EligibleWorker, Eligibility, MemberRole
from programmes.tests.helpers import (
    HASH_KEY, make_business, make_day, make_member, make_programme, make_worker,
)
from programmes.tokens import new_link

TODAY = timezone.localdate()
DAY = datetime.timedelta(days=1)


def bearer(user):
    return {"HTTP_AUTHORIZATION": f"Bearer {RefreshToken.for_user(user).access_token}"}


def published_job(business, work_date, title="فرصة"):
    return JobListing.objects.create(
        business=business, title=title, description="d", location_address="غزة", location_city="غزة",
        work_date=work_date, start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=4000,
        status="PUBLISHED", published_at=timezone.now())


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class OpenProgrammePseudonymTests(APITestCase):
    def setUp(self):
        self.programme = make_programme(start=TODAY - 7 * DAY, eligibility=Eligibility.OPEN)
        _, self.business = make_business("+970599720001")
        services.add_business(self.programme, self.business, self.programme.start_date)
        self.workers = [make_worker(f"+9705997201{i:02d}") for i in range(3)]

    def test_first_accepted_task_gives_a_fixed_pseudonym(self):
        worker = self.workers[0]
        job = published_job(self.business, TODAY + DAY)
        self.assertEqual(job.programme, None)  # created directly: link it like publishing would
        job.programme = self.programme
        job.save(update_fields=["programme"])
        app = JobApplication.objects.create(job=job, worker=worker, status=ApplicationStatus.OFFERED)
        task = Assignment.objects.create(job=job, worker=worker, application=app, status=AssignmentStatus.OFFERED,
                                         terms_snapshot={})
        self.assertFalse(EligibleWorker.objects.filter(programme=self.programme, worker=worker).exists())
        task.status = AssignmentStatus.ACCEPTED
        task.save(update_fields=["status"])
        row = EligibleWorker.objects.get(programme=self.programme, worker=worker)
        self.assertTrue(row.via_task)
        make_day(self.programme, self.business, worker, TODAY - DAY, "VERIFIED_PAID", "WORKER_ACK")
        self.assertEqual(EligibleWorker.objects.get(programme=self.programme, worker=worker).pseudonym, row.pseudonym)
        self.assertTrue(AuditEvent.objects.filter(action="programme_pseudonym_assigned").exists())

    def test_days_show_pseudonyms_never_a_dash(self):
        for i, worker in enumerate(self.workers):
            make_day(self.programme, self.business, worker, TODAY - (i + 1) * DAY, "VERIFIED_PAID", "WORKER_ACK")
        rows = EligibleWorker.objects.filter(programme=self.programme)
        self.assertEqual(len({r.pseudonym for r in rows}), 3)
        manager = make_member(self.programme)
        data = self.client.get(f"/api/v1/org/programmes/{self.programme.pk}/days/", **bearer(manager.user)).data
        labels = {d["worker"] for d in data["results"]}
        self.assertNotIn("—", labels)
        self.assertEqual(labels, {f"عامل {services_digits(r.pseudonym)}" for r in rows})
        self.client.post("/org/login/", {"email": manager.user.email, "password": "Strong-Pass-2026!"})
        page = self.client.get("/org/days/").content.decode()
        self.assertNotIn("<td>—</td>", page)
        for r in rows:
            self.assertIn(f"عامل {services_digits(r.pseudonym)}", page)

    def test_task_pseudonyms_are_not_the_list(self):
        worker = self.workers[0]
        make_day(self.programme, self.business, worker, TODAY - DAY, "VERIFIED_PAID", "WORKER_ACK")
        from programmes import ledger as L
        self.assertEqual(L.eligible_stats(self.programme, L.days(self.programme))["listed"], 0)
        self.assertFalse(services.is_eligible(worker, self.programme.pk))
        # The institution later lists the same worker: the same pseudonym, now on the list.
        before = EligibleWorker.objects.get(programme=self.programme, worker=worker).pseudonym
        result = services.import_workers(self.programme, "phone,ref\n0599720100,R-1\n")
        self.assertEqual(result.summary["matched"], 1)
        row = EligibleWorker.objects.get(programme=self.programme, worker=worker)
        self.assertEqual((row.via_task, row.pseudonym, row.reference), (False, before, "R-1"))
        self.assertTrue(services.is_eligible(worker, self.programme.pk))

    def test_list_programmes_unchanged(self):
        programme = make_programme(start=TODAY + 30 * DAY)  # LIST (helper default)
        _, business = make_business("+970599720002")
        services.add_business(programme, business, programme.start_date)
        make_day(programme, business, self.workers[1], programme.start_date, "VERIFIED_PAID", "WORKER_ACK")
        self.assertFalse(EligibleWorker.objects.filter(programme=programme).exists())


def services_digits(n):
    from yawmiyati.money import to_arabic_indic
    return to_arabic_indic(n)


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class LinkingTests(APITestCase):
    def setUp(self):
        from accounts.models import Role, User
        self.admin = User.objects.create_user("+970599730001", "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)
        self.programme = make_programme(start=TODAY + 10 * DAY, weeks=2)  # before its start
        _, self.business = make_business("+970599730002")

    def test_joining_links_published_opportunities_without_applicants(self):
        inside = published_job(self.business, self.programme.start_date + DAY)
        with_applicant = published_job(self.business, self.programme.start_date + 2 * DAY)
        JobApplication.objects.create(job=with_applicant, worker=make_worker("+970599730003"))
        outside = published_job(self.business, self.programme.end_date + 3 * DAY)
        self.client.post(f"/api/v1/admin/programmes/{self.programme.pk}/businesses/",
                         {"business_ids": [self.business.pk]}, format="json", **bearer(self.admin))
        for job, expected in ((inside, self.programme.pk), (with_applicant, None), (outside, None)):
            job.refresh_from_db()
            self.assertEqual(job.programme_id, expected, job.title)
        self.assertTrue(AuditEvent.objects.filter(action="job_programme_linked", object_id=str(inside.pk),
                                                  details__reason="business_joined").exists())

    def test_date_change_before_start_relinks(self):
        later = published_job(self.business, self.programme.end_date + 3 * DAY)
        first = published_job(self.business, self.programme.start_date)
        services.add_business(self.programme, self.business, self.programme.start_date)
        later.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((later.programme_id, first.programme_id), (None, self.programme.pk))
        url = f"/api/v1/admin/programmes/{self.programme.pk}/"
        r = self.client.patch(url, {"end_date": (self.programme.end_date + 7 * DAY).isoformat(),
                                    "start_date": (self.programme.start_date + DAY).isoformat()},
                              format="json", **bearer(self.admin))
        self.assertEqual(r.status_code, 200, r.data)
        later.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual(later.programme_id, self.programme.pk)
        self.assertIsNone(first.programme_id)  # now before the start: unlinked
        self.assertTrue(AuditEvent.objects.filter(action="job_programme_unlinked", object_id=str(first.pk)).exists())

    def test_leaving_unlinks_later_opportunities_without_an_accepted_worker(self):
        running = make_programme(start=TODAY - 7 * DAY, weeks=4)
        _, business = make_business("+970599730004")
        before = published_job(business, TODAY + DAY)
        after_open = published_job(business, TODAY + 5 * DAY)
        after_taken = published_job(business, TODAY + 6 * DAY)
        membership = services.add_business(running, business, running.start_date)
        for job in (before, after_open, after_taken):
            job.refresh_from_db()
            self.assertEqual(job.programme_id, running.pk)  # linked when the business joined
        worker = make_worker("+970599730005")
        app = JobApplication.objects.create(job=after_taken, worker=worker, status=ApplicationStatus.ACCEPTED)
        Assignment.objects.create(job=after_taken, worker=worker, application=app, status=AssignmentStatus.ACCEPTED,
                                  terms_snapshot=after_taken.material_terms_snapshot())
        r = self.client.post(f"/api/v1/admin/programmes/{running.pk}/businesses/{membership.pk}/leave/",
                             {"left_on": (TODAY + 2 * DAY).isoformat()}, format="json", **bearer(self.admin))
        self.assertEqual(r.status_code, 200, r.data)
        for job, expected in ((before, running.pk), (after_open, None), (after_taken, running.pk)):
            job.refresh_from_db()
            self.assertEqual(job.programme_id, expected, job.title)
        self.assertTrue(AuditEvent.objects.filter(action="job_programme_unlinked", object_id=str(after_open.pk),
                                                  details__reason="business_left").exists())


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class RefreshLifetimeTests(APITestCase):
    def setUp(self):
        self.programme = make_programme()
        self.member = make_member(self.programme)

    def lifetime(self, token):
        t = RefreshToken(token)
        return datetime.timedelta(seconds=t["exp"] - t["iat"])

    def test_institution_refresh_lives_24_hours_and_rotates(self):
        r = self.client.post("/api/v1/org/auth/login/", {"email": self.member.user.email,
                                                         "password": "Strong-Pass-2026!"}, format="json")
        self.assertEqual(self.lifetime(r.data["refresh"]), datetime.timedelta(hours=24))
        for url in ("/api/v1/org/auth/refresh/", "/api/v1/auth/token/refresh/"):
            with self.subTest(url=url):
                old = r.data["refresh"]
                r = self.client.post(url, {"refresh": old}, format="json")
                self.assertEqual(r.status_code, 200)
                self.assertEqual(self.lifetime(r.data["refresh"]), datetime.timedelta(hours=24))
                self.assertEqual(self.client.post(url, {"refresh": old}, format="json").status_code, 401)  # blacklisted

    def test_other_roles_unchanged(self):
        worker = make_worker("+970599740001")
        token = str(RefreshToken.for_user(worker))
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": token}, format="json")
        self.assertEqual(self.lifetime(r.data["refresh"]), datetime.timedelta(days=7))


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class ReportMonthTests(APITestCase):
    def test_reports_open_on_the_latest_month_with_days(self):
        programme = demo.build("جمعية", "m@wathb.invalid", "manager-password-x", demo.DEFAULT_PROGRAMME_NAME,
                               "f@wathb.invalid", "finance-password-x")
        self.client.post("/org/login/", {"email": "m@wathb.invalid", "password": "manager-password-x"})
        page = self.client.get("/org/reports/")
        self.assertEqual(page.context["month"], "2026-11-01")
        self.client.logout()
        manager = programme.institution.members.get(role=MemberRole.MANAGER).user
        data = self.client.get(f"/api/v1/org/programmes/{programme.pk}/reports/", **bearer(manager)).data
        self.assertEqual(data["month"], "2026-11-01")
        self.assertEqual(data["months"], ["2026-11-01", "2026-12-01"])
        self.assertEqual((data["report"]["days"]["total"], data["report"]["wages_paid"]["amount"],
                          data["report"]["support_due"]["amount"], data["report"]["support_paid"]["amount"]),
                         (113, 436000, 208000, 156000))
        self.assertEqual(data["final"]["days"]["total"], 113)
        december = self.client.get(f"/api/v1/org/programmes/{programme.pk}/reports/?month=2026-12-01",
                                   **bearer(manager)).data
        self.assertEqual(december["report"]["days"]["total"], 0)


class OneValidLinkTests(TestCase):
    def test_a_new_link_kills_the_previous_unused_one(self):
        programme = make_programme()
        member, first = services.create_member(institution=programme.institution, name="عضو", email="a@wathb.invalid",
                                               role=MemberRole.ME)
        self.assertEqual(self.client.get(urlparse(first).path).status_code, 200)
        second = new_link(member)
        self.assertEqual(self.client.get(urlparse(first).path).status_code, 400)
        path = urlparse(second).path
        self.assertEqual(self.client.get(path).status_code, 200)
        r = self.client.post(path, {"password": "A-Strong-Pass-2026", "password2": "A-Strong-Pass-2026"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get(path).status_code, 400)  # used: dead, as before
