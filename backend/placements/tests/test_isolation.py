"""Phase 7 (docs/PLACEMENTS.md, section 12, the isolation list): placement data cannot leak into anything that exists
today. One test class per rule, named after the rule; FiguresWalk walks every figure site outside the institution's own
pages. The fixtures (placements.tests.fixtures) build a full placement programme next to ordinary data through the same
API calls the apps make. docs/PLACEMENTS_ISOLATION.md lists each rule, its test and the leaks these tests caught."""
import datetime
import json
import re

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from placements.client import HEADER, PLACEMENT_MODELS
from placements.tests import fixtures as F
from placements.tests.helpers import api, sign_in_member
from placements.tests.released_endpoints import RELEASED_ENDPOINTS
from programmes.tests.helpers import HASH_KEY

ON = dict(PLACEMENTS_ENABLED=True, ELIGIBILITY_HASH_KEY=HASH_KEY)
OFF = dict(PLACEMENTS_ENABLED=False, ELIGIBILITY_HASH_KEY=HASH_KEY)
AWARE = {f"HTTP_{HEADER.upper().replace('-', '_')}": "1"}


def rows_of(response):
    data = response.json()
    return data["results"] if isinstance(data, dict) and "results" in data else data


def flat_strings(value, out=None):
    """Every string and every number, as strings, anywhere in a JSON value."""
    out = [] if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            out.append(str(k))
            flat_strings(v, out)
    elif isinstance(value, list):
        for v in value:
            flat_strings(v, out)
    elif value is not None:
        out.append(str(value))
    return out


def mentions(text, ids):
    return sorted(i for i in ids if i in text)


class IsolationBase(TestCase):
    """The ordinary data and the people (build_base) in setUp; the placement activity built by each test as it needs."""

    def setUp(self):
        with override_settings(**ON):
            self.b = F.build_base()

    def activity(self):
        with override_settings(**ON):
            self.a = F.build_activity(self.b)
        return self.a

    def org(self, member):
        client = APIClient()
        r = client.post("/api/v1/org/auth/login/", {"email": member.user.email, "password": "Strong-Pass-2026!"}, format="json")
        self.assertEqual(r.status_code, 200, r.content[:200])
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
        return client


# ── 1 ─────────────────────────────────────────────────────────────────────────────

@override_settings(**ON)
class UnlistedWorkerCannotSeeAPlacement(IsolationBase):
    """Not in any list, not by direct id, not through applications, seats, period pays or notifications; and a
    listed worker sees only their own seat, pays and requests."""

    def test_not_in_any_list_nor_by_direct_id(self):
        a = self.activity()
        u = api(self.b.unlisted)
        self.assertEqual(u.get(F.PLACEMENTS).json(), [])
        self.assertEqual(u.get(f"{F.PLACEMENTS}{a.placement.pk}/").status_code, 404)
        self.assertEqual(u.post(f"{F.PLACEMENTS}{a.placement.pk}/apply/").status_code, 404)
        self.assertEqual(u.get(f"{F.PLACEMENTS}{a.placement.pk}/applications/").status_code, 403)
        self.assertEqual(u.get(f"{F.PLACEMENTS}{a.placement.pk}/seats/").status_code, 404)
        self.assertEqual(u.get(F.SEATS).json(), [])
        for seat in (a.seat_a, a.seat_b):
            for tail in ("", "days/", "absences/", "termination-requests/"):
                self.assertEqual(u.get(f"{F.SEATS}{seat.pk}/{tail}").status_code, 404, tail)
            self.assertEqual(u.post(f"{F.SEATS}{seat.pk}/withdraw/", {"reason": "x"}, format="json").status_code, 404)
        self.assertEqual(u.get(F.PP).json(), [])
        for pay in (a.pay_verified, a.pay_recorded, a.pay_late):
            self.assertEqual(u.get(f"{F.PP}{pay.pk}/").status_code, 404)
            self.assertEqual(u.post(f"{F.PP}{pay.pk}/confirm/", {}, format="json").status_code, 404)
            self.assertEqual(u.get(f"{F.PP}{pay.pk}/extension/").status_code, 404)
        self.assertEqual(u.get("/api/v1/placements/extension-requests/").json(), [])
        self.assertEqual(u.get(f"/api/v1/placements/extension-requests/{a.extension.pk}/").status_code, 404)
        self.assertEqual(u.post(f"/api/v1/placements/absences/{a.absences[0].pk}/excuse/", {"kind": "OTHER"}, format="json").status_code, 404)
        # the worker's own feeds and lists carry nothing of it
        for url in ("/api/v1/jobs/", "/api/v1/workers/applications/", "/api/v1/assignments/", "/api/v1/wages/", "/api/v1/disputes/", "/api/v1/notifications/"):
            text = json.dumps(u.get(url).json(), ensure_ascii=False)
            self.assertEqual(mentions(text, a.all_ids), [], url)
            self.assertFalse(any(m in text for m in PLACEMENT_MODELS), url)
        # a listed worker sees their own seat only: B cannot open A's seat, pays or requests
        w = api(self.b.worker_b)
        self.assertEqual(w.get(f"{F.SEATS}{a.seat_a.pk}/").status_code, 404)
        self.assertEqual(w.get(f"{F.PP}{a.pay_verified.pk}/").status_code, 404)
        self.assertEqual(w.get(f"/api/v1/placements/extension-requests/{a.extension.pk}/").status_code, 404)
        self.assertEqual(w.get(f"{F.SEATS}{a.seat_a.pk}/absences/").status_code, 404)
        self.assertEqual({s["id"] for s in w.get(F.SEATS).json()}, {a.seat_b.pk})


# ── 2 ─────────────────────────────────────────────────────────────────────────────

@override_settings(**ON)
class GeneratedDaysAppearInNoBrowseList(IsolationBase):
    """Worker feed, business lists, the admin lists meant for ordinary opportunities, observer pages, exports."""

    def test_every_browse_and_search_list_for_every_role(self):
        from observers import metrics
        a = self.activity()
        ids = {str(i) for i in a.listing_ids}
        admin, host, worker = api(self.b.admin), api(self.b.host_user), api(self.b.worker_a)
        self.assertEqual(mentions(json.dumps(rows_of(worker.get("/api/v1/jobs/"))), ids), [])
        self.assertEqual(mentions(json.dumps(rows_of(worker.get("/api/v1/jobs/?search=مهندس"))), ids), [])
        self.assertEqual(mentions(json.dumps(rows_of(worker.get("/api/v1/workers/applications/"))), ids), [])
        self.assertEqual(mentions(json.dumps(rows_of(host.get("/api/v1/jobs/"))), ids), [])
        self.assertEqual(mentions(json.dumps(rows_of(host.get("/api/v1/jobs/?status=FILLED"))), ids), [])
        for status in ("", "?status=FILLED", "?status=OPEN", "?search=مهندس"):
            self.assertEqual(mentions(json.dumps(rows_of(admin.get(f"/api/v1/jobs/{status}"))), ids), [], status)
        self.assertEqual(mentions(json.dumps(rows_of(admin.get(f"/api/v1/admin/businesses/{self.b.host.pk}/jobs/"))), ids), [])
        self.assertEqual(mentions(json.dumps(admin.get("/api/v1/admin/reports/pilot-summary/").json()), ids), [])
        # observer records and pages
        records = metrics.Records(self.b.observer.scope, metrics.filters_for(self.b.observer.scope))
        self.assertFalse(records.jobs().filter(pk__in=a.listing_ids).exists())
        self.assertFalse(records.tasks().filter(pk__in=a.assignment_ids).exists())
        self.assertFalse(records.wages().filter(pk__in=a.wage_ids).exists())
        self.assertFalse(records.declarations().filter(pk__in=a.declaration_ids).exists())
        self.assertFalse(records.disputes().filter(pk__in=a.dispute_ids).exists())
        # an observer scoped to the host: nobody comes into its scope through a generated day
        from observers.models import ObserverLevel
        from observers.services import create_observer
        scoped, _ = create_observer(name="مراقب المكتب", organisation="T4P", email="scoped@example.org", level=ObserverLevel.NAMED,
                                    language="ar", expires_at=self.b.today + datetime.timedelta(days=30), business_ids=[self.b.host.pk],
                                    created_by=self.b.admin)
        scoped_records = metrics.Records(scoped.scope, metrics.filters_for(scoped.scope))
        self.assertEqual(list(scoped_records.workers()), [])
        self.assertEqual(list(scoped_records.tasks()), [])
        self.client.post(reverse("observers:login"), {"email": "observer@example.org", "password": "Observer-Pass-2026!"})
        page = self.client.get(reverse("observers:dashboard")).content.decode()
        self.assertEqual(mentions(page, a.all_ids), [])
        # exports meant for ordinary opportunities
        export = admin.get("/api/v1/admin/reports/pilot-summary/export/").content.decode("utf-8-sig")
        self.assertEqual(mentions(export, a.all_ids), [])
        week = (self.b.today - datetime.timedelta(days=7)).isoformat()
        for url in (f"/api/v1/admin/reconciliation/?week={week}", f"/api/v1/admin/reconciliation/export/?week={week}",
                    "/api/v1/admin/disputes/stale-wages/", "/api/v1/admin/disputes/unpaid-wages/"):
            self.assertEqual(mentions(admin.get(url).content.decode("utf-8-sig"), a.all_ids), [], url)


# ── 3 ─────────────────────────────────────────────────────────────────────────────

@override_settings(**ON)
class FundAndProgrammeBalancesNeverMix(IsolationBase):
    """A placement programme cannot be on the Fund path (model, API, admin form), nor paid daily by Wathb; no Fund
    money row references a placement day; the Fund's weekly notice ignores generated applications."""

    def test_the_fund_path_is_refused_by_model_api_and_admin_form(self):
        from programmes.models import FundingPath, Institution, InstitutionKind, Payer, Programme, ProgrammeKind
        p = self.b.programme
        p.funding_path = FundingPath.FUND
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("kind", ctx.exception.message_dict)
        p.funding_path = FundingPath.INSTITUTION_INDIRECT
        p.payer = Payer.WATHB
        with self.assertRaises(ValidationError) as ctx:
            p.full_clean()
        self.assertIn("payer", ctx.exception.message_dict)
        p.refresh_from_db()
        fund = Institution.objects.create(name="صندوق وَثْب", kind=InstitutionKind.WATHB_FUND)
        admin = api(self.b.admin)
        body = {"name": "تشغيل", "institution": fund.pk, "category": "OTHER", "start_date": "2027-03-01", "end_date": "2027-05-31",
                "reference_daily_wage": 5000, "support_per_day": 2500, "support_budget": 500000, "eligibility": "LIST",
                "kind": "PLACEMENT", "funding_path": "FUND"}
        self.assertEqual(admin.post("/api/v1/admin/programmes/", body, format="json").status_code, 400)
        body.update(institution=p.institution_id, funding_path="INSTITUTION_INDIRECT", payer="WATHB")
        self.assertEqual(admin.post("/api/v1/admin/programmes/", body, format="json").status_code, 400)
        r = admin.patch(f"/api/v1/admin/programmes/{p.pk}/", {"funding_path": "FUND"}, format="json")
        self.assertEqual(r.status_code, 400, r.content[:200])
        r = admin.patch(f"/api/v1/admin/programmes/{p.pk}/", {"payer": "WATHB"}, format="json")
        self.assertEqual(r.status_code, 400, r.content[:200])
        p.refresh_from_db()
        self.assertEqual((p.funding_path, p.payer, p.kind), (FundingPath.INSTITUTION_INDIRECT, Payer.INSTITUTION, ProgrammeKind.PLACEMENT))
        self.assertFalse(Programme.objects.filter(kind=ProgrammeKind.PLACEMENT, funding_path=FundingPath.FUND).exists())
        # the admin web form saves through programmes.editing, which runs the model's validation
        from programmes import editing
        with self.assertRaises(editing.EditError):
            editing.update_programme(p, {"payer": Payer.WATHB}, actor=self.b.admin)
        with self.assertRaises(editing.EditError):
            editing.update_programme(p, {"funding_path": FundingPath.FUND}, actor=self.b.admin)
        with self.assertRaises(editing.EditError):
            editing.create_programme({"name": "تشغيل", "institution": fund, "category": "OTHER", "start_date": datetime.date(2027, 3, 1),
                                      "end_date": datetime.date(2027, 5, 31), "reference_daily_wage": 5000, "support_per_day": 2500,
                                      "support_budget": 500000, "eligibility": "LIST", "kind": ProgrammeKind.PLACEMENT,
                                      "funding_path": FundingPath.FUND}, actor=self.b.admin)
        p.refresh_from_db()
        self.assertEqual(p.payer, Payer.INSTITUTION)

    def test_no_fund_money_row_references_a_placement_day(self):
        from fund import weekly
        from fund.models import DailyPayment, DailyReminder, ProgrammeWeek, WorkerAbsence
        from notifications.models import Notification
        from reserve.models import WagePayout
        from yawmiyati import cycle
        a = self.activity()
        cycle.run()
        self.assertFalse(ProgrammeWeek.objects.filter(programme=self.b.programme).exists())
        self.assertFalse(DailyPayment.objects.filter(programme=self.b.programme).exists())
        self.assertFalse(WorkerAbsence.objects.filter(assignment__in=a.assignment_ids).exists())
        self.assertFalse(DailyReminder.objects.filter(assignment__in=a.assignment_ids).exists())
        self.assertFalse(WagePayout.objects.filter(obligation__in=a.wage_ids).exists())
        # the Fund's category notice looks at ordinary applications only: B applied to nothing but the seat
        from types import SimpleNamespace
        before = Notification.objects.filter(recipient=self.b.worker_b).count()
        weekly._notify_workers("CONSTRUCTION", SimpleNamespace(pk=0))
        self.assertEqual(Notification.objects.filter(recipient=self.b.worker_b).count(), before)


# ── 4 and 7 ────────────────────────────────────────────────────────────────────────

VIEW_ACTIONS = ("org_view", "org_download", "observer_view", "observer_login", "org_login", "admin_login")


def figure_sites(b):
    """Every place a count of days, wages or workers is shown outside the institution's own pages, as callables that
    return a JSON-able value. A placement row must change none of them."""
    from observers import metrics
    from programmes import summary as programme_summary
    from reporting.views import _compute_pilot_summary
    from yawmiyati import app_rules
    admin = api(b.admin)

    def observer_summary():
        f = metrics.filters_for(b.observer.scope)
        return metrics.summary(metrics.Records(b.observer.scope, f))

    def observer_lists():
        f = metrics.filters_for(b.observer.scope)
        r = metrics.Records(b.observer.scope, f)
        return {"workers": sorted(str(x) for x in r.workers().values_list("pk", flat=True)),
                "jobs": sorted(str(x) for x in r.jobs().values_list("pk", flat=True)),
                "tasks": sorted(str(x) for x in r.tasks().values_list("pk", flat=True)),
                "wages": sorted(str(x) for x in r.wages().values_list("pk", flat=True)),
                "declarations": sorted(str(x) for x in r.declarations().values_list("pk", flat=True)),
                "disputes": sorted(str(x) for x in r.disputes().values_list("pk", flat=True))}

    sites = [
        ("pilot summary (admin API, ops page, export)", _compute_pilot_summary),
        ("observer summary (observer dashboard)", observer_summary),
        ("observer lists (observer dashboard)", observer_lists),
        ("app rules", lambda: app_rules.rules()),
        ("fund pools (admin fund API)", lambda: admin.get("/api/v1/admin/fund/pools/").json()),
        ("fund campaigns (admin fund API)", lambda: admin.get("/api/v1/admin/fund/campaigns/").json()),
        ("fund check preview (admin fund API)", lambda: admin.get("/api/v1/admin/fund/check/preview/").json()),
        ("daily programme summary (its own institution, admin API)", lambda: admin.get(f"/api/v1/admin/programmes/{b.daily.pk}/summary/").json()),
        ("daily programme summary (programmes.summary)", lambda: programme_summary.summary(b.daily)),
        ("business profile numbers (business API)", lambda: api(b.business2_user).get("/api/v1/businesses/profile/").json()),
    ]
    return sites


def snapshot(sites):
    return {name: json.dumps(fn(), ensure_ascii=False, sort_keys=True, default=str) for name, fn in sites}


@override_settings(**ON)
class PublicFiguresUnchangedByPlacementData(IsolationBase):
    """Every public number is identical with and without a full placement programme next to the same people."""

    def test_every_public_number_is_identical_with_and_without_the_placement_activity(self):
        sites = figure_sites(self.b)
        before = snapshot(sites)
        a = self.activity()
        after = snapshot(sites)
        for name in before:
            self.assertEqual(before[name], after[name], name)
        # and the same with the setting off, for the sites that exist then
        with override_settings(**OFF):
            off = snapshot([s for s in sites if "app rules" not in s[0]])
        for name in off:
            self.assertEqual(off[name], before[name], f"{name} (setting off)")
        self.assertTrue(a.wage_ids)  # the activity was real


@override_settings(**ON)
class FiguresWalk(IsolationBase):
    """Rule 7: every query site in the backend that can count days, wages or workers outside the institution's own
    pages is either in figure_sites (and proven unchanged) or excluded here with a reason. A new site fails this."""

    # module: (reason it is not a public figure) for the query sites grep finds outside the institution pages
    EXCLUDED = {
        "fund/daily.py": "daily payments of programmes Wathb pays day by day; a placement programme cannot be one (rule 3)",
        "fund/admin_api.py": "the admin's one-task lookup for a daily payment, by id",
        "reporting/reconciliation.py": "the admin's weekly work list; placement wages shown only to a client that knows placements (rule 6)",
        "fund/weekly.py": "the Fund's category notice; generated applications excluded (rule 3)",
        "adminweb/programmes.py": "the admin's one-task lookup, by id",
        "moderation/views.py": "a report about one job or application, by id",
        "moderation/blocking.py": "hiding blocked businesses' jobs; generated days are never in a feed (rule 2)",
        "notifications/views.py": "per-day reminders; placement days excluded, reminded per period (phase 4)",
        "accounts/admin_people.py": "deletion and merge guards: whether any row exists, never a count shown",
        "accounts/wage_wallet_api.py": "the admin's payable list for one worker; placement days only to a client that knows placements (rule 6)",
        "accounts/deletion.py": "account deletion",
        "accounts/management/commands/create_review_accounts.py": "test data",
        "reserve/": "the reserved wage balance of programmes Wathb pays; a placement programme cannot be one (rule 3)",
        "adminweb/views.py": "the ops overview: open disputes is the admin's own work queue and must include placement disputes the admin settles",
    }
    APPS = ("observers", "reporting", "fund", "adminweb", "yawmiyati", "moderation", "notifications", "accounts", "businesses", "reserve", "sms")
    PATTERN = re.compile(r"(Assignment|WageObligation|JobListing|JobApplication|AttendanceRecord|CompletionRecord)\.objects")

    def test_every_query_site_is_a_proven_figure_or_excluded_with_a_reason(self):
        import pathlib
        root = pathlib.Path(__file__).resolve().parents[2]
        sites = []
        for app in self.APPS:
            for path in (root / app).rglob("*.py"):
                rel = str(path.relative_to(root))
                if "/tests/" in rel or "/migrations/" in rel:
                    continue
                if self.PATTERN.search(path.read_text()):
                    sites.append(rel)
        proven = {"observers/metrics.py", "reporting/views.py"}  # covered by figure_sites
        unexplained = [s for s in sites if s not in proven and not any(s.startswith(k) for k in self.EXCLUDED)]
        self.assertEqual(unexplained, [], "a new place counts days, wages or workers: add it to figure_sites or exclude it with a reason")
        sites_fn = figure_sites(self.b)
        before = snapshot(sites_fn)
        self.activity()
        after = snapshot(sites_fn)
        self.assertEqual(before, after)


# ── 5 ─────────────────────────────────────────────────────────────────────────────

def _personas(b):
    return {"worker": api(b.worker_a), "business": api(b.host_user), "admin": api(b.admin)}


def _routes(b):
    """GET routes of the worker, business and admin APIs with real ids, plus the observer page and the org API."""
    week = (b.today - datetime.timedelta(days=7)).isoformat()
    worker = ["/api/v1/auth/me/", "/api/v1/workers/profile/", "/api/v1/workers/applications/", "/api/v1/jobs/",
              f"/api/v1/jobs/{b.open_job.pk}/", "/api/v1/assignments/", f"/api/v1/assignments/{b.daily_verified.pk}/",
              f"/api/v1/assignments/{b.daily_verified.pk}/attendance/", "/api/v1/wages/",
              f"/api/v1/wages/{b.daily_verified.wage_obligation.pk}/", "/api/v1/disputes/", "/api/v1/notifications/",
              "/api/v1/moderation/blocks/", "/api/v1/workers/wage-wallet/", "/api/v1/app/config/", "/api/v1/app/rules/",
              "/api/v1/jobs/categories/"]
    business = ["/api/v1/auth/me/", "/api/v1/businesses/profile/", "/api/v1/jobs/", "/api/v1/assignments/", "/api/v1/wages/",
                "/api/v1/disputes/", "/api/v1/notifications/", "/api/v1/programmes/support-payments/", "/api/v1/programmes/reserve/",
                "/api/v1/programmes/daily-support/"]
    admin = ["/api/v1/admin/businesses/", "/api/v1/admin/workers/", "/api/v1/admin/audit-log/",
             f"/api/v1/admin/reconciliation/?week={week}", "/api/v1/admin/disputes/stale-wages/", "/api/v1/admin/disputes/unpaid-wages/",
             "/api/v1/admin/categories/", f"/api/v1/admin/businesses/{b.host.pk}/jobs/", "/api/v1/admin/reports/",
             "/api/v1/admin/support-payments/", "/api/v1/admin/institutions/", "/api/v1/admin/programmes/",
             f"/api/v1/admin/programmes/{b.programme.pk}/", f"/api/v1/admin/programmes/{b.programme.pk}/summary/",
             f"/api/v1/admin/workers/{b.worker_a.worker_profile.pk}/payable-assignments/", "/api/v1/admin/fund/pools/",
             "/api/v1/admin/fund/campaigns/", "/api/v1/admin/fund/daily/", "/api/v1/admin/reserve/weeks/", "/api/v1/jobs/",
             "/api/v1/assignments/", "/api/v1/wages/", "/api/v1/disputes/", "/api/v1/notifications/"]
    org = ["/api/v1/org/me/", f"/api/v1/org/programmes/{b.programme.pk}/summary/", f"/api/v1/org/programmes/{b.programme.pk}/businesses/",
           f"/api/v1/org/programmes/{b.programme.pk}/days/", f"/api/v1/org/programmes/{b.programme.pk}/statements/",
           f"/api/v1/org/programmes/{b.programme.pk}/reports/", f"/api/v1/org/programmes/{b.programme.pk}/placements/",
           f"/api/v1/org/programmes/{b.programme.pk}/termination-requests/", f"/api/v1/org/programmes/{b.programme.pk}/extension-requests/",
           f"/api/v1/org/programmes/{b.programme.pk}/period-pays/"]
    return {"worker": worker, "business": business, "admin": admin, "org": org}


VOLATILE = re.compile(r'"(updated_at|last_login|server_time|generated_at)": ?"[^"]*"')
CLOCK = re.compile(r"[\d٠-٩]{1,2}:[\d٠-٩]{2}")
CSRF = re.compile(r'name="csrfmiddlewaretoken" value="[^"]+"')


def _normalise(url, body):
    text = body.decode("utf-8", "replace")
    if url.endswith("/admin/audit-log/"):
        data = json.loads(text)
        rows = data["results"] if isinstance(data, dict) and "results" in data else data
        return sorted((r["action"], r["model_name"], r["object_id"]) for r in rows if r["action"] not in VIEW_ACTIONS)
    return CSRF.sub("", CLOCK.sub("", VOLATILE.sub("", text)))


class SettingOffResponsesAreByteIdentical(IsolationBase):
    """With PLACEMENTS_ENABLED off and placement rows present in the database, every existing endpoint of the worker,
    business, admin, observer and org APIs answers exactly what it answered before the rows existed."""

    def test_worker_business_admin_observer_and_org_responses(self):
        routes = _routes(self.b)

        def take():
            out = {}
            with override_settings(**OFF):
                personas = _personas(self.b)
                for persona, urls in routes.items():
                    client = self.org(self.b.manager) if persona == "org" else personas[persona]
                    for url in urls:
                        r = client.get(url)
                        out[(persona, url)] = (r.status_code, _normalise(url, r.content))
                self.client.post(reverse("observers:login"), {"email": "observer@example.org", "password": "Observer-Pass-2026!"})
                r = self.client.get(reverse("observers:dashboard"))
                out[("observer", "dashboard")] = (r.status_code, _normalise("observer", r.content))
                self.client.logout()
                sign_in_member(self.client, self.b.manager)
                for name in ("programmes:dashboard", "programmes:days", "programmes:reports", "programmes:report-summary-csv"):
                    r = self.client.get(reverse(name))
                    out[("org-web", name)] = (r.status_code, _normalise("web", r.content))
                self.client.logout()
            return out

        before = take()
        a = self.activity()
        after = take()
        self.assertEqual(set(before), set(after))
        from placements.client import PLACEMENT_ACTION_PREFIXES
        for key in before:
            self.assertEqual(before[key][0], after[key][0], key)
            if key[1].endswith("/admin/audit-log/"):
                # the log grows with the lazy steps the first pass's own GETs ran (auto-confirmations, the fund check);
                # what it must never show a client that does not know placements is any placement event
                new_rows = [r for r in after[key][1] if r not in before[key][1]]
                for action, model_name, object_id in new_rows:
                    self.assertFalse(action.startswith(PLACEMENT_ACTION_PREFIXES), (action, model_name))
                    self.assertNotIn(model_name, PLACEMENT_MODELS, (action, model_name))
                    self.assertNotIn(object_id, a.all_ids, (action, model_name, object_id))
                continue
            self.assertEqual(before[key][1], after[key][1], key)
        for key, (status, _) in before.items():
            if key[0] == "org" and any(key[1].endswith(t) for t in ("placements/", "termination-requests/", "extension-requests/", "period-pays/")):
                self.assertEqual(status, 404, key)
            else:
                self.assertEqual(status, 200, key)


# ── 6 ─────────────────────────────────────────────────────────────────────────────

KNOWN_STATUSES = None


def known_statuses():
    from assignments.models import AssignmentStatus, AttendanceStatus, CompletionStatus
    from disputes.models import DisputeCategory, DisputeStatus
    from jobs.models import ApplicationStatus, JobListingStatus
    from notifications.models import NotificationType
    from wages.models import PaymentAttemptStatus, PaymentDeclarationStatus, ProofLevel, WageObligationStatus
    out = set()
    for enum in (AssignmentStatus, AttendanceStatus, CompletionStatus, DisputeCategory, DisputeStatus, ApplicationStatus,
                 JobListingStatus, NotificationType, PaymentAttemptStatus, PaymentDeclarationStatus, ProofLevel, WageObligationStatus):
        out |= set(enum.values)
    out |= {"", "PENDING", "APPROVED", "REJECTED", "VERIFIED", "ACTIVE", "SUSPENDED", "LIVE", "DRAFT", "ENDED", "CLOSED", "UPCOMING",
            "RUNNING", "PLANNED", "CANCELLED", "COMPLETED", "OPEN", "PAID", "SENT", "FAILED", "DONE", "NOT_RECEIVED", "CONFIRMED",
            "RECEIVED", "NONE", "WAITING", "QUEUED", "RESOLVED", "IN_REVIEW", "SETTLED", "UNKNOWN", "NEW", "READY", "STOPPED"}
    return out


def status_values(value, out=None):
    out = set() if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("status", "notification_type", "proof_level", "category") and isinstance(v, str):
                out.add(v)
            status_values(v, out)
    elif isinstance(value, list):
        for v in value:
            status_values(v, out)
    return out


ADDITIVE_KEYS = {"placement_seat_id", "completion_label", "placements_enabled", "placements"}
NOT_RELEASED = {"admin/audit-log/"}


@override_settings(**ON)
class UnawareClientNeverReceivesPlacementItems(IsolationBase):
    """With the setting on, the endpoints the released Android and iPhone versions call (released_endpoints.py) never
    return a placement item, a generated day, a status value outside today's lists, or a key beyond the documented
    additive ones, unless the client sends X-Wathb-Placements: 1."""

    def test_released_endpoints_as_worker_business_and_admin(self):
        routes = _routes(self.b)
        released = set(RELEASED_ENDPOINTS)
        # every released GET route is exercised: the concrete urls below map onto the released list
        def shape(url):
            path = url.split("?")[0][len("/api/v1/"):]
            return re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "X", path)
        with override_settings(**OFF):
            off_keys = {}
            personas = _personas(self.b)
            for persona in ("worker", "business", "admin"):
                for url in routes[persona]:
                    off_keys[(persona, url)] = set(flat_keys(personas[persona].get(url).json()))
        a = self.activity()
        personas = _personas(self.b)
        statuses = known_statuses()
        for persona in ("worker", "business", "admin"):
            for url in routes[persona]:
                if shape(url) not in released:  # the ops panel's own routes (the audit log) are not the apps'
                    self.assertIn(shape(url), NOT_RELEASED, f"{url} is not a released endpoint; adjust the route list")
                    continue
                r = personas[persona].get(url)
                self.assertEqual(r.status_code, 200, (persona, url))
                data = r.json()
                text = json.dumps(data, ensure_ascii=False)
                self.assertEqual(mentions(text, a.all_ids), [], (persona, url))
                self.assertFalse(any(f'"{m}"' in text for m in PLACEMENT_MODELS), (persona, url))
                self.assertLessEqual(status_values(data), statuses, (persona, url))
                self.assertLessEqual(set(flat_keys(data)) - off_keys[(persona, url)], ADDITIVE_KEYS, (persona, url))
        # a client that declares itself aware gets the generated days
        aware = APIClient()
        aware.force_authenticate(self.b.worker_a)
        text = json.dumps(rows_of(aware.get("/api/v1/assignments/", **AWARE)))
        self.assertTrue(mentions(text, {str(i) for i in a.assignment_ids}))
        text = json.dumps(rows_of(aware.get("/api/v1/notifications/", **AWARE)))
        self.assertTrue(any(m in text for m in ("PeriodPay", "PlacementAbsence", "PlacementSeat")))

    MUST_EXERCISE = ("jobs/", "assignments/", "wages/", "disputes/", "notifications/", "workers/applications/", "admin/disputes/stale-wages/",
                     "admin/disputes/unpaid-wages/", "admin/reconciliation/", "admin/workers/", "admin/businesses/",
                     "admin/fund/daily/", "programmes/support-payments/", "programmes/daily-support/", "admin/programmes/",
                     "admin/businesses/X/jobs/", "admin/workers/X/payable-assignments/", "admin/programmes/X/summary/")

    def test_every_released_list_endpoint_that_can_carry_a_day_is_exercised(self):
        """The released endpoints that list or count days, wages, applications or disputes are all in the route list
        above; the others take an id the app can only learn from these, or are writes, or carry no day at all."""
        for e in self.MUST_EXERCISE:
            self.assertIn(e, RELEASED_ENDPOINTS, e)
        exercised = {re.sub(r"[0-9a-f]{8}-[0-9a-f-]{27}|\d+", "X", u.split("?")[0][len("/api/v1/"):]) for urls in _routes(self.b).values() for u in urls}
        self.assertEqual([e for e in self.MUST_EXERCISE if e not in exercised], [])


def flat_keys(value, out=None):
    """Every key, except inside the documented additive subtrees (the `placements` object of app/rules)."""
    out = [] if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            out.append(k)
            if k in ADDITIVE_KEYS:
                continue
            flat_keys(v, out)
    elif isinstance(value, list):
        for v in value:
            flat_keys(v, out)
    return out
