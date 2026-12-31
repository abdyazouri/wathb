"""Phase 2 (docs/PLACEMENTS.md, section 8): posting rules and hours caps, visibility by list and by id, one
application, one offer, one acceptance, the frozen seat, one held seat per worker, ordinary opportunities still open
to a seated worker, and the setting off."""
import datetime

from django.test import TestCase, override_settings
from django.utils import timezone

from audit.models import AuditEvent
from placements import placing
from placements.models import Placement, PlacementApplication, PlacementSeat, PlacementStatus, SeatStatus
from placements.tests.helpers import ON, api, list_worker, make_admin, make_business, make_placement_programme, make_worker
from programmes import services as programme_services
from programmes.models import Eligibility, Institution
from programmes.tests.helpers import HASH_KEY, make_programme

URL = "/api/v1/placements/placements/"
SAT, SUN, MON, TUE, WED, THU = 5, 6, 0, 1, 2, 3


def next_weekday(weekday, after=None):
    day = (after or timezone.localdate()) + datetime.timedelta(days=1)
    while day.weekday() != weekday:
        day += datetime.timedelta(days=1)
    return day


def body(programme=None, **over):
    start = next_weekday(SUN)
    b = {"title": "مهندس موقع", "description": "إشراف", "category": "CONSTRUCTION", "speciality": "ENGINEERING",
         "location_address": "شارع الرشيد", "location_city": "غزة", "start_date": start.isoformat(),
         "end_date": (start + datetime.timedelta(days=55)).isoformat(), "working_weekdays": [SUN, MON, TUE, WED, THU],
         "start_time": "08:00", "end_time": "15:00", "daily_wage": 8000, "seat_count": 2}
    if programme is not None:
        b["programme"] = programme.pk
    b.update(over)
    return b


@override_settings(ELIGIBILITY_HASH_KEY=HASH_KEY)
class Base(TestCase):

    def setUp(self):
        today = timezone.localdate()
        self.programme = make_placement_programme(start=today - datetime.timedelta(days=7), weeks=20)
        self.host_user, self.host = make_business("+970599800001", name="مكتب الإعمار")
        programme_services.add_business(self.programme, self.host, joined_on=today - datetime.timedelta(days=7))
        self.listed = make_worker("+970599800002", name="عامل مدرج")
        self.unlisted = make_worker("+970599800003", name="عامل غير مدرج")
        list_worker(self.programme, self.listed)
        self.admin = make_admin()

    def post_placement(self, user=None, **over):
        with ON:
            return api(user or self.host_user).post(URL, body(self.programme, **over), format="json")

    def published(self, **over):
        r = self.post_placement(**over)
        self.assertEqual(r.status_code, 201, r.content[:400])
        with ON:
            p = api(self.host_user).post(f"{URL}{r.json()['id']}/publish/")
        self.assertEqual(p.status_code, 200, p.content[:400])
        return Placement.objects.get(pk=r.json()["id"])


class PostingTests(Base):

    def test_a_host_in_the_programme_posts_a_draft_then_publishes_it(self):
        r = self.post_placement()
        self.assertEqual(r.status_code, 201, r.content[:400])
        data = r.json()
        self.assertEqual((data["status"], data["seat_count"], data["daily_wage"]), ("DRAFT", 2, 8000))
        self.assertEqual(data["monthly_estimate"]["amount"], round(8000 * 5 * 52 / 12))
        # 173,333 agorot read as a whole number of shekels with the thousands separator, on one short line
        self.assertEqual((data["monthly_estimate"]["display"], data["monthly_estimate"]["label"]), ("١٬٧٣٣ ₪", "تقدير شهري للاطلاع"))
        self.assertFalse(hasattr(Placement, "monthly_estimate_amount"))  # computed, never stored
        with ON:
            p = api(self.host_user).post(f"{URL}{data['id']}/publish/")
        self.assertEqual(p.json()["status"], "PUBLISHED")
        self.assertTrue(AuditEvent.objects.filter(action="placement_published").exists())

    def test_only_a_business_in_a_placement_programme(self):
        other_user, other = make_business("+970599800010", name="خارج البرنامج")
        r = self.post_placement(user=other_user)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"], "not_host")
        daily = make_programme(institution=Institution.objects.create(name="يومية"), eligibility=Eligibility.LIST)
        programme_services.add_business(daily, other)
        with ON:
            r = api(other_user).post(URL, body(daily), format="json")
        self.assertEqual(r.json()["error"], "not_host")

    def test_inside_the_programme_dates(self):
        late = self.programme.end_date + datetime.timedelta(days=1)
        r = self.post_placement(end_date=late.isoformat())
        self.assertEqual(r.json()["error"], "outside_programme")

    def test_hours_caps(self):
        r = self.post_placement(start_time="07:00", end_time="16:00")  # 9 hours a day over the cap of 8
        self.assertEqual(r.json()["error"], "daily_hours")
        self.assertIn("٨", r.json()["detail"].replace("8", "٨"))
        r = self.post_placement(start_time="08:00", end_time="16:00", working_weekdays=[SAT, SUN, MON, TUE, WED, THU])
        self.assertEqual(r.json()["error"], "weekly_hours")  # 8 x 6 = 48 over 45
        self.programme.daily_hours_cap = None
        self.programme.weekly_hours_cap = None
        self.programme.save()
        r = self.post_placement(start_time="07:00", end_time="17:00", working_weekdays=[SAT, SUN, MON, TUE, WED, THU])
        self.assertEqual(r.status_code, 201, r.content[:300])

    def test_other_rules(self):
        self.assertEqual(self.post_placement(working_weekdays=[]).status_code, 400)
        self.assertEqual(self.post_placement(daily_wage=0).status_code, 400)
        self.assertEqual(self.post_placement(end_time="07:00").json()["error"], "times")
        self.assertEqual(self.post_placement(category="NOPE").json()["error"], "category")
        yesterday = (timezone.localdate() - datetime.timedelta(days=1)).isoformat()
        r = self.post_placement(start_date=yesterday)
        self.assertEqual(r.status_code, 201)  # a draft may be drafted late
        with ON:
            p = api(self.host_user).post(f"{URL}{r.json()['id']}/publish/")
        self.assertEqual(p.json()["error"], "past")

    def test_edit_only_while_draft_and_cancel_only_before_seats(self):
        placement = self.published()
        with ON:
            r = api(self.host_user).patch(f"{URL}{placement.pk}/", {"title": "آخر"}, format="json")
            self.assertEqual(r.json()["error"], "not_draft")
            r = api(self.host_user).post(f"{URL}{placement.pk}/cancel/", {"reason": "تغيّرت الخطة"}, format="json")
            self.assertEqual(r.json()["status"], "CANCELLED")
        self.assertTrue(AuditEvent.objects.filter(action="placement_cancelled").exists())


class VisibilityTests(Base):

    def test_listed_worker_sees_it_by_list_and_by_id_the_unlisted_does_not(self):
        placement = self.published()
        with ON:
            self.assertEqual([p["id"] for p in api(self.listed).get(URL).json()], [placement.pk])
            self.assertEqual(api(self.listed).get(f"{URL}{placement.pk}/").status_code, 200)
            self.assertEqual(api(self.unlisted).get(URL).json(), [])
            self.assertEqual(api(self.unlisted).get(f"{URL}{placement.pk}/").status_code, 404)
            self.assertEqual(api(self.unlisted).post(f"{URL}{placement.pk}/apply/").status_code, 404)

    def test_drafts_and_the_other_side_are_not_seen(self):
        self.post_placement()  # a draft
        with ON:
            self.assertEqual(api(self.listed).get(URL).json(), [])
        placement = self.published()
        tester = make_worker("+970599800020", is_test=True)
        list_worker(self.programme, tester)
        with ON:
            self.assertEqual(api(tester).get(URL).json(), [])  # a test worker, a real host
            self.assertEqual(api(self.host_user).get(URL).json()[0]["id"], placement.pk)
            self.assertEqual(len(api(self.admin).get(URL).json()), 2)


class ApplicationTests(Base):

    def setUp(self):
        super().setUp()
        self.placement = self.published()

    def apply(self, worker=None):
        with ON:
            return api(worker or self.listed).post(f"{URL}{self.placement.pk}/apply/", {"cover_note": "جاهز"}, format="json")

    def offer(self, app_id, user=None):
        with ON:
            return api(user or self.host_user).post(f"{URL}{self.placement.pk}/applications/{app_id}/offer/")

    def test_one_application_one_offer_one_acceptance(self):
        r = self.apply()
        self.assertEqual(r.status_code, 201, r.content[:300])
        self.assertEqual(self.apply().status_code, 409)
        app_id = r.json()["id"]
        with ON:
            apps = api(self.host_user).get(f"{URL}{self.placement.pk}/applications/").json()
        self.assertEqual([a["id"] for a in apps], [app_id])
        self.assertEqual(self.offer(app_id).status_code, 200)
        self.assertEqual(self.offer(app_id).status_code, 400)  # a second offer: the application is not pending
        seat = PlacementSeat.objects.get(placement=self.placement, worker=self.listed)
        self.assertEqual(seat.status, SeatStatus.OFFERED)
        with ON:
            r = api(self.listed).post(f"/api/v1/placements/seats/{seat.pk}/accept/")
            self.assertEqual(r.status_code, 200, r.content[:300])
            self.assertEqual(api(self.listed).post(f"/api/v1/placements/seats/{seat.pk}/accept/").status_code, 400)
        seat.refresh_from_db()
        self.assertEqual(seat.status, SeatStatus.ACCEPTED)  # the placement starts next Sunday: ACTIVE on that day
        self.assertEqual(seat.terms_snapshot["daily_wage"], 8000)
        self.assertEqual(seat.terms_snapshot["pay_period"], self.programme.pay_period)
        self.assertEqual(seat.payee_wallet, self.listed.phone)  # the wallet frozen with the terms
        self.assertEqual(seat.payee_wallet_provider, "JAWWAL_PAY")
        for action in ("placement_applied", "placement_offer_made", "seat_accepted"):
            self.assertTrue(AuditEvent.objects.filter(action=action).exists(), action)

    def test_decline_reject_and_withdraw_leave_no_seat(self):
        app_id = self.apply().json()["id"]
        with ON:
            self.assertEqual(api(self.listed).post(f"{URL}{self.placement.pk}/applications/{app_id}/withdraw/").status_code, 200)
        self.assertEqual(PlacementApplication.objects.get(pk=app_id).status, "WITHDRAWN")
        second = make_worker("+970599800030")
        list_worker(self.programme, second)
        app2 = self.apply(second).json()["id"]
        self.offer(app2)
        seat = PlacementSeat.objects.get(worker=second)
        with ON:
            self.assertEqual(api(second).post(f"/api/v1/placements/seats/{seat.pk}/decline/").status_code, 200)
        self.assertFalse(PlacementSeat.objects.filter(worker=second).exists())
        third = make_worker("+970599800031")
        list_worker(self.programme, third)
        app3 = self.apply(third).json()["id"]
        self.offer(app3)
        with ON:
            self.assertEqual(api(self.host_user).post(f"{URL}{self.placement.pk}/applications/{app3}/reject/").status_code, 200)
        self.assertFalse(PlacementSeat.objects.filter(worker=third).exists())
        self.assertEqual(PlacementApplication.objects.get(pk=app3).status, "REJECTED")

    def test_seat_count_is_respected(self):
        workers = []
        for i in range(3):
            w = make_worker(f"+97059980004{i}")
            list_worker(self.programme, w)
            workers.append(w)
        app_ids = [self.apply(w).json()["id"] for w in workers]
        self.assertEqual(self.offer(app_ids[0]).status_code, 200)
        self.assertEqual(self.offer(app_ids[1]).status_code, 200)
        self.assertEqual(self.offer(app_ids[2]).json()["error"], "no_seats")

    def test_one_held_seat_per_worker_across_programmes_and_day_opportunities_stay_open(self):
        app_id = self.apply().json()["id"]
        self.offer(app_id)
        seat = PlacementSeat.objects.get(worker=self.listed)
        with ON:
            api(self.listed).post(f"/api/v1/placements/seats/{seat.pk}/accept/")
        # a second placement programme, another host, the same worker
        other_programme = make_placement_programme(institution=Institution.objects.create(name="مؤسسة ثانية"),
                                                   start=timezone.localdate() - datetime.timedelta(days=3), weeks=12)
        other_user, other_host = make_business("+970599800050", name="شركة")
        programme_services.add_business(other_programme, other_host)
        list_worker(other_programme, self.listed)
        with ON:
            r = api(other_user).post(URL, body(other_programme), format="json")
            api(other_user).post(f"{URL}{r.json()['id']}/publish/")
            app2 = api(self.listed).post(f"{URL}{r.json()['id']}/apply/").json()["id"]
            api(other_user).post(f"{URL}{r.json()['id']}/applications/{app2}/offer/")
            seat2 = PlacementSeat.objects.get(placement_id=r.json()["id"], worker=self.listed)
            refused = api(self.listed).post(f"/api/v1/placements/seats/{seat2.pk}/accept/")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual(refused.json()["error"], "already_seated")
        self.assertIn("مقعد نشط", refused.json()["detail"])
        # an ordinary day opportunity from the same host is still open to the seated worker
        from jobs.models import JobListing
        job = JobListing.objects.create(business=self.host, title="يوم تحميل", description="d", location_address="غزة",
                                        location_city="غزة", work_date=timezone.localdate() + datetime.timedelta(days=2),
                                        start_time=datetime.time(8), end_time=datetime.time(14), wage_amount=6000,
                                        status="PUBLISHED", programme=self.programme, published_at=timezone.now())
        with ON:
            r = api(self.listed).post(f"/api/v1/jobs/{job.pk}/apply/")
        self.assertEqual(r.status_code, 201, r.content[:300])

    def test_the_worker_sees_own_seats_and_applications_the_host_sees_its_seats(self):
        app_id = self.apply().json()["id"]
        self.offer(app_id)
        with ON:
            mine = api(self.listed).get("/api/v1/placements/seats/").json()
            self.assertEqual(len(mine), 1)
            self.assertEqual(api(self.unlisted).get("/api/v1/placements/seats/").json(), [])
            host = api(self.host_user).get(f"{URL}{self.placement.pk}/seats/").json()
            self.assertEqual(host[0]["worker_name"], "عامل مدرج")
            detail = api(self.listed).get(f"{URL}{self.placement.pk}/").json()
            self.assertEqual(detail["my_application"]["status"], "OFFERED")
            self.assertEqual(detail["my_seat"]["status"], "OFFERED")
            self.assertEqual(api(self.unlisted).get(f"/api/v1/placements/seats/{mine[0]['id']}/").status_code, 404)


class SettingOffTests(Base):

    def test_nothing_answers_while_off(self):
        for user in (self.host_user, self.listed, self.admin):
            self.assertEqual(api(user).get(URL).status_code, 404)
            self.assertEqual(api(user).get("/api/v1/placements/seats/").status_code, 404)
        self.assertEqual(api(self.host_user).post(URL, body(self.programme), format="json").status_code, 404)
        self.assertFalse(Placement.objects.exists())
