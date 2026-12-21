"""Creating and changing workers and businesses in the admin web panel: the temporary password shown once and never
kept; one message per bad field with what was typed kept; a stale form changing nothing; a phone change that asks
first, says what it affects, names a clash and never moves a wallet frozen on an assignment; the test flag refused
both ways once there are real records; audit events with old and new values (numbers by their last four digits);
and national_id_hash in no form or template."""
import datetime
import glob
import json

from django.test import override_settings
from django.utils import timezone

from accounts import wage_wallet
from accounts.models import BusinessProfile, Role, User, WalletProvider, WorkerProfile
from adminweb.tests.helpers import PanelBase
from audit.models import AuditEvent
from programmes.models import EligibleWorker
from programmes.tests.helpers import make_business, make_day, make_programme, make_worker

TODAY = timezone.localdate()


class Base(PanelBase):
    def setUp(self):
        super().setUp()
        self.sign_in()

    def event(self, action):
        return AuditEvent.objects.filter(action=action).order_by("-timestamp").first()

    def all_details(self):
        return json.dumps(list(AuditEvent.objects.values_list("details", flat=True)), ensure_ascii=False)

    def page_values(self, url):
        r = self.client.get(url)
        return {f["name"]: ("1" if f["checked"] else "") if f["kind"] == "check" else f["value"]
                for f in r.context["fields"]} | {"stamp": r.context["stamp"], "action": "save"}

    def save(self, url, **changes):
        return self.client.post(url, {**self.page_values(url), **changes})

    def confirm(self, url, ask):
        return self.client.post(url, {"action": ask["action"], "confirm": "1", "token": ask["token"],
                                      **ask.get("fields", {})})


class CreateTests(Base):
    def test_a_worker_is_created_with_a_temporary_password_shown_once_and_never_stored(self):
        r = self.client.post("/ops/people/workers/new/", {
            "action": "save", "phone": "0599 300 001", "full_name": "سامي يوسف", "location_city": "غزة",
            "location_region": "الشمال", "skills": "بناء", "experience_summary": "خمس سنوات", "is_available": "1"})
        self.assertEqual(r.status_code, 200)
        password = r.context["temporary_password"]
        self.assertContains(r, password)
        profile = WorkerProfile.objects.get(full_name="سامي يوسف")
        user = profile.user
        self.assertEqual((user.phone, user.role, profile.location_region, profile.is_available),
                         ("+970599300001", Role.WORKER, "الشمال", True))
        self.assertTrue(user.must_change_password)
        self.assertTrue(user.check_password(password))
        self.assertNotEqual(user.password, password)
        self.assertIsNone(user.consent_version)  # the app asks for the terms at the first sign-in
        self.assertNotIn(password, str(dict(self.client.session)))
        self.assertNotIn(password, self.all_details())
        self.assertNotContains(self.client.get(f"/ops/people/workers/{profile.pk}/"), password)
        self.assertTrue(self.event("password_reset_by_admin"))  # the reset button's own code made it
        changes = self.event("worker_created_by_admin").details["changes"]
        self.assertEqual((changes["phone"], changes["full_name"]), (["", "…0001"], ["", "سامي يوسف"]))

    def test_a_business_is_created(self):
        r = self.client.post("/ops/people/businesses/new/", {
            "action": "save", "phone": "0599300002", "legal_name": "ورشة النجار", "trade_name": "النجار",
            "registration_number": "R-55", "location_address": "شارع عمر المختار", "location_city": "غزة",
            "contact_name": "أحمد", "contact_phone": "0599300003", "capacity": "4"})
        self.assertTrue(r.context["temporary_password"])
        bp = BusinessProfile.objects.get(legal_name="ورشة النجار")
        self.assertEqual((bp.contact_phone, bp.capacity, bp.verification_status, bp.user.must_change_password),
                         ("+970599300003", 4, "PENDING", True))
        self.assertEqual(self.event("business_created_by_admin").details["changes"]["contact_phone"], ["", "…0003"])

    def test_one_message_per_bad_field_and_typed_values_kept(self):
        r = self.client.post("/ops/people/businesses/new/", {
            "action": "save", "phone": "12345", "legal_name": "", "contact_name": "أحمد", "contact_phone": "",
            "capacity": "5000", "trade_name": "ما كتبته"})
        self.assertEqual(r.status_code, 400)
        errors = {f["name"]: f["error"] for f in r.context["fields"] if f["error"]}
        self.assertEqual(set(errors), {"phone", "legal_name", "contact_phone", "capacity"})
        self.assertContains(r, "ما كتبته", status_code=400)
        self.assertFalse(BusinessProfile.objects.exists())

    def test_a_duplicate_phone_is_refused_naming_the_clash(self):
        make_worker("+970599300010", name="هالة")
        r = self.client.post("/ops/people/businesses/new/", {
            "action": "save", "phone": "0599300010", "legal_name": "ب", "contact_name": "ج", "contact_phone": "0599300011"})
        self.assertContains(r, "هذا الرقم مسجّل للعامل «هالة»", status_code=400)
        self.assertFalse(BusinessProfile.objects.exists())
        r = self.client.post("/ops/people/workers/new/?lang=en", {"action": "save", "phone": "0599300010",
                                                                  "full_name": "x"})
        self.assertContains(r, "This number belongs to the worker «هالة»", status_code=400)


class EditTests(Base):
    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599300020", name="ليلى")
        self.profile = self.worker.worker_profile
        self.url = f"/ops/people/workers/{self.profile.pk}/edit/"

    def test_edit_a_worker_audits_old_and_new(self):
        r = self.save(self.url, full_name="ليلى حسن", location_region="الوسطى", is_available="")
        self.assertEqual(r["Location"], f"/ops/people/workers/{self.profile.pk}/")
        self.profile.refresh_from_db()
        self.assertEqual((self.profile.full_name, self.profile.is_available), ("ليلى حسن", False))
        self.assertEqual(self.event("worker_updated_by_admin").details["changes"],
                         {"full_name": ["ليلى", "ليلى حسن"], "location_region": ["", "الوسطى"],
                          "is_available": ["True", "False"]})

    def test_a_stale_form_changes_nothing(self):
        values = self.page_values(self.url)
        WorkerProfile.objects.filter(pk=self.profile.pk).update(full_name="غيّره غيري")
        r = self.client.post(self.url, {**values, "full_name": "اسمي"})
        self.assertContains(r, "تغيّر هذا السجل منذ فتحت الصفحة", status_code=400)
        self.assertEqual(WorkerProfile.objects.get(pk=self.profile.pk).full_name, "غيّره غيري")

    def test_edit_a_business_with_wallets_audited_by_their_last_four_digits(self):
        _, bp = make_business("+970599300030", name="مخبز")
        url = f"/ops/people/businesses/{bp.pk}/edit/"
        r = self.save(url, jawwal_pay_wallet="0599 123 456", support_wallet="0569876543",
                      support_wallet_provider="PALPAY", public_name_consent="1", trade_name="مخبز الأمل")
        self.assertEqual(r["Location"], f"/ops/people/businesses/{bp.pk}/")
        bp.refresh_from_db()
        self.assertEqual((bp.jawwal_pay_wallet, bp.support_wallet, bp.support_wallet_provider, bp.public_name_consent),
                         ("+970599123456", "+970569876543", "PALPAY", True))
        changes = self.event("business_updated_by_admin").details["changes"]
        self.assertEqual(changes["jawwal_pay_wallet"], ["", "…3456"])
        self.assertEqual(changes["support_wallet"], ["", "…6543"])
        self.assertEqual(changes["public_name_consent"], ["False", "True"])
        details = self.all_details()
        for whole in ("599123456", "569876543"):
            self.assertNotIn(whole, details)

    def test_the_wage_wallet_is_linked_not_edited(self):
        r = self.client.get(self.url)
        self.assertNotIn("wage_wallet", {f["name"] for f in r.context["fields"]})
        self.assertContains(r, f"/ops/people/workers/{self.profile.pk}/#wallet")


class PhoneTests(Base):
    def setUp(self):
        super().setUp()
        self.worker = make_worker("+970599300040", name="رامي")
        self.profile = self.worker.worker_profile
        self.url = f"/ops/people/workers/{self.profile.pk}/edit/"
        _, self.business = make_business("+970599300041", name="ورشة")
        programme = make_programme()
        day = programme.start_date
        # Accepted before wallets were frozen (reads the registered phone), and one frozen on another wallet.
        self.unpinned = make_day(programme, self.business, self.worker, day)
        self.frozen = make_day(programme, self.business, self.worker, day + datetime.timedelta(days=1))
        self.frozen.payee_wallet, self.frozen.payee_wallet_provider = "+970569000777", WalletProvider.PALPAY
        self.frozen.save()

    def test_it_asks_first_and_says_what_it_affects(self):
        r = self.save(self.url, phone="0599300049")
        ask = r.context["ask"]
        lines = " ".join(ask["lines"])
        self.assertIn("محفظة الأجر لهذا العامل فارغة", lines)
        self.assertIn("0599300049", lines)
        self.assertEqual(User.objects.get(pk=self.worker.pk).phone, "+970599300040")  # nothing yet
        self.profile.wage_wallet = "+970569111222"
        self.profile.save()
        r = self.save(self.url, phone="0599300049")
        self.assertIn("ليست فارغة", " ".join(r.context["ask"]["lines"]))

    def test_frozen_assignment_wallets_do_not_move(self):
        before = [wage_wallet.frozen(a) for a in (self.unpinned, self.frozen)]
        self.assertEqual(before, [("+970599300040", "JAWWAL_PAY"), ("+970569000777", "PALPAY")])
        ask = self.save(self.url, phone="0599300049").context["ask"]
        r = self.confirm(self.url, ask)
        self.assertEqual(r["Location"], f"/ops/people/workers/{self.profile.pk}/")
        self.worker.refresh_from_db()
        self.assertEqual((self.worker.phone, self.worker.phone_verified_at), ("+970599300049", None))
        for a in (self.unpinned, self.frozen):
            a.refresh_from_db()
        self.assertEqual([wage_wallet.frozen(a) for a in (self.unpinned, self.frozen)], before)
        event = self.event("phone_changed_by_admin").details
        self.assertEqual((event["changes"]["phone"], event["assignments_pinned"]), (["…0040", "…0049"], 1))
        self.assertNotIn("599300049", self.all_details())

    def test_a_phone_in_use_is_named_not_a_500(self):
        r = self.save(self.url, phone="0599300041")
        self.assertContains(r, "هذا الرقم مسجّل للمنشأة «ورشة»", status_code=400)
        self.assertEqual(User.objects.get(pk=self.worker.pk).phone, "+970599300040")

    def test_a_business_contact_phone_follows_when_it_was_the_same(self):
        self.business.contact_phone = "0599300041"
        self.business.save()
        url = f"/ops/people/businesses/{self.business.pk}/edit/"
        ask = self.save(url, phone="0599300048").context["ask"]
        self.assertIn("هاتف المسؤول هو الرقم نفسه", " ".join(ask["lines"]))
        self.confirm(url, ask)
        self.business.refresh_from_db()
        self.assertEqual((self.business.user.phone, self.business.contact_phone), ("+970599300048", "+970599300048"))


class TestFlagTests(Base):
    def flip(self, url, to):
        r = self.client.post(url, {"action": "test", "is_test": "1" if to else "0"})
        return r if r.status_code == 400 else self.confirm(url, r.context["ask"])

    def test_marked_and_unmarked_while_there_are_no_records(self):
        worker = make_worker("+970599300050")
        url = f"/ops/people/workers/{worker.worker_profile.pk}/edit/"
        self.flip(url, True)
        self.assertTrue(WorkerProfile.objects.get(user=worker).is_test)
        self.flip(url, False)
        self.assertFalse(WorkerProfile.objects.get(user=worker).is_test)
        self.assertEqual(self.event("test_flag_set_by_admin").details["changes"], {"is_test": ["True", "False"]})

    def test_refused_both_ways_once_there_are_real_records(self):
        programme = make_programme()
        for is_test, phones in ((False, ("+970599300060", "+970599300061")), (True, ("+970599300062", "+970599300063"))):
            worker = make_worker(phones[0], is_test=is_test)
            _, business = make_business(phones[1], is_test=is_test)
            make_day(programme, business, worker, programme.start_date, wage_status="DUE")
            for url, model, pk in ((f"/ops/people/workers/{worker.worker_profile.pk}/edit/", WorkerProfile,
                                    worker.worker_profile.pk),
                                   (f"/ops/people/businesses/{business.pk}/edit/", BusinessProfile, business.pk)):
                r = self.flip(url, not is_test)
                self.assertContains(r, "لا يتغيّر: للحساب", status_code=400)
                self.assertEqual(model.objects.get(pk=pk).is_test, is_test)
        r = self.client.post(f"/ops/people/workers/{worker.worker_profile.pk}/edit/?lang=en",
                             {"action": "test", "is_test": "0"})
        self.assertContains(r, "the account has real assignments, wages or payments", status_code=400)


class TemplateTests(Base):
    def test_national_id_hash_is_in_no_form_or_template(self):
        for path in glob.glob("adminweb/templates/**/*.html", recursive=True) + glob.glob("adminweb/*.py"):
            with open(path, encoding="utf-8") as f:
                self.assertNotIn("national_id", f.read(), path)
        worker = make_worker("+970599300070")
        WorkerProfile.objects.filter(user=worker).update(national_id_hash="f" * 64)
        r = self.client.get(f"/ops/people/workers/{worker.worker_profile.pk}/edit/")
        self.assertNotContains(r, "national_id")
        self.assertNotContains(r, "f" * 64)
        r = self.save(f"/ops/people/workers/{worker.worker_profile.pk}/edit/", national_id_hash="0" * 64)
        self.assertEqual(WorkerProfile.objects.get(user=worker).national_id_hash, "f" * 64)

    def test_every_new_page_reads_in_english(self):
        worker = make_worker("+970599300080")
        _, business = make_business("+970599300081")
        for url, text in (("/ops/people/workers/new/", "Create the account"),
                          ("/ops/people/businesses/new/", "Contact phone"),
                          (f"/ops/people/workers/{worker.worker_profile.pk}/edit/", "Wage wallet now"),
                          (f"/ops/people/businesses/{business.pk}/edit/", "Support share wallet number"),
                          ("/ops/people/workers/", "New worker")):
            self.assertContains(self.client.get(url + "?lang=en"), text, msg_prefix=url)


class SupportWalletTests(Base):
    """One rule for the admin API and the panel: what one refuses, the other refuses; what one stores, the other
    stores the same way."""
    def setUp(self):
        super().setUp()
        _, self.bp = make_business("+970599300090", name="فرن")
        self.api_url = f"/api/v1/admin/businesses/{self.bp.pk}/programme-profile/"
        self.url = f"/ops/people/businesses/{self.bp.pk}/edit/"
        from rest_framework.test import APIClient
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def reset(self):
        BusinessProfile.objects.filter(pk=self.bp.pk).update(support_wallet="", support_wallet_provider="")

    def stored(self):
        bp = BusinessProfile.objects.get(pk=self.bp.pk)
        return bp.support_wallet, bp.support_wallet_provider

    def test_both_surfaces_accept_and_refuse_the_same(self):
        cases = [(("0599 777 888", "PALPAY"), ("+970599777888", "PALPAY")),
                 (("٠٥٦٩-٧٧٧-٨٨٨", "OTHER"), ("+970569777888", "OTHER")),
                 (("", "PALPAY"), ("", "")),
                 (("PS92PALS000000000400123456702", "BANK_OF_PALESTINE"), None),  # an IBAN is not a wallet number
                 (("0599777888", ""), None),
                 (("0599777888", "WESTERN_UNION"), None)]
        for (wallet, provider), expected in cases:
            self.reset()
            r = self.api.patch(self.api_url, {"support_wallet": wallet, "support_wallet_provider": provider},
                               format="json")
            api_result = self.stored() if r.status_code == 200 else None
            self.reset()
            r = self.save(self.url, support_wallet=wallet, support_wallet_provider=provider)
            panel_result = self.stored() if r.status_code == 302 else None
            self.assertEqual((api_result, panel_result), (expected, expected), (wallet, provider))

    def test_a_refusal_names_the_field_on_both(self):
        r = self.api.patch(self.api_url, {"support_wallet": "IBAN-123"}, format="json")
        self.assertEqual((r.status_code, r.data["field"]), (400, "support_wallet"))
        r = self.save(self.url, support_wallet="IBAN-123", support_wallet_provider="PALPAY")
        self.assertEqual({f["name"] for f in r.context["fields"] if f["error"]}, {"support_wallet"})
        r = self.save(self.url, support_wallet="0599777888", support_wallet_provider="")
        self.assertEqual({f["name"] for f in r.context["fields"] if f["error"]}, {"support_wallet_provider"})

    def test_the_api_logs_the_wallet_by_its_last_four_digits(self):
        self.api.patch(self.api_url, {"support_wallet": "0599777888", "support_wallet_provider": "PALPAY"},
                       format="json")
        details = self.event("business_programme_profile_set").details
        self.assertEqual((details["after"]["support_wallet"], details["support_wallet_changed"]), ("…7888", True))
        self.assertNotIn("599777888", self.all_details())


@override_settings(ELIGIBILITY_HASH_KEY="test-eligibility-key")
class PhoneListingAndSessionTests(Base):
    def setUp(self):
        super().setUp()
        from programmes import services
        self.worker = make_worker("+970599300100", name="نور")
        self.profile = self.worker.worker_profile
        self.url = f"/ops/people/workers/{self.profile.pk}/edit/"
        self.programme = make_programme(name="دعم الأجور في رفح")
        services.import_workers(self.programme, "phone,ref\n0599300109,R-1\n")
        self.listing = EligibleWorker.objects.get(programme=self.programme)

    def ask(self):
        return self.save(self.url, phone="0599300109").context["ask"]

    def test_the_list_is_named_and_nothing_is_linked_unless_ticked(self):
        ask = self.ask()
        self.assertIn("دعم الأجور في رفح", ask["choices"][0]["label"])
        self.assertIn("لا يُربط العامل بأي منها إلا إذا أشّرت عليها", " ".join(ask["lines"]))
        self.confirm(self.url, ask)  # not ticked
        self.listing.refresh_from_db()
        self.assertEqual(User.objects.get(pk=self.worker.pk).phone, "+970599300109")
        self.assertIsNone(self.listing.worker)
        self.assertFalse(AuditEvent.objects.filter(action__in=("eligible_worker_linked_by_admin",
                                                                "eligible_worker_matched")).exists())

    def test_a_ticked_list_is_linked_as_its_own_audit_event(self):
        ask = self.ask()
        r = self.client.post(self.url, {"action": "save", "confirm": "1", "token": ask["token"], **ask["fields"],
                                        "link": str(ask["choices"][0]["value"])})
        self.assertEqual(r.status_code, 302)
        self.listing.refresh_from_db()
        self.assertEqual(self.listing.worker_id, self.worker.pk)
        event = self.event("eligible_worker_linked_by_admin")
        self.assertEqual((event.actor, event.object_id, event.details["programme_id"]),
                         (self.admin, str(self.listing.pk), self.programme.pk))
        self.assertNotIn("599300109", self.all_details())

    def test_every_session_ends_and_the_screen_says_so(self):
        from notifications.models import DeviceToken
        from rest_framework_simplejwt.tokens import RefreshToken
        refresh = str(RefreshToken.for_user(self.worker))
        DeviceToken.objects.create(user=self.worker, token="old-sim-device")
        ask = self.ask()
        self.assertIn("تنتهي كل جلسات التطبيق", " ".join(ask["lines"]))
        self.confirm(self.url, ask)
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, content_type="application/json")
        self.assertEqual(r.status_code, 401)
        self.assertFalse(DeviceToken.objects.filter(user=self.worker).exists())
        self.assertTrue(self.event("phone_changed_by_admin").details["sessions_ended"])


class CheckSupportWalletsTests(Base):
    def test_it_lists_what_the_rule_refuses_masked_and_changes_nothing(self):
        from io import StringIO

        from django.core.management import call_command
        rows = [("+970599111222", "PALPAY"), ("0599111333", ""), ("PS92PALS000000000400123456702", "BANK_OF_PALESTINE"),
                ("0599111444", "WESTERN_UNION"), ("", "")]
        made = []
        for n, (wallet, provider) in enumerate(rows):
            _, bp = make_business(f"+97059930020{n}", name=f"منشأة {n}")
            BusinessProfile.objects.filter(pk=bp.pk).update(support_wallet=wallet, support_wallet_provider=provider)
            made.append(bp.pk)
        before = list(BusinessProfile.objects.order_by("pk").values_list("support_wallet", "support_wallet_provider"))
        out = StringIO()
        call_command("check_support_wallets", stdout=out)
        text = out.getvalue()
        self.assertIn("Refused by the new rule: 3 (saves blocked in the apps and the panel: 1; provider to choose: 2).",
                      text)
        self.assertIn(f"#{made[2]}  منشأة 2  wallet …6702  provider BANK_OF_PALESTINE  reason wallet", text)
        self.assertIn(f"#{made[1]}  منشأة 1  wallet …1333  provider —  reason provider_required", text)
        self.assertIn(f"#{made[3]}  منشأة 3  wallet …1444  provider WESTERN_UNION  reason provider", text)
        for whole in ("599111333", "400123456702", "599111444"):
            self.assertNotIn(whole, text)
        self.assertEqual(list(BusinessProfile.objects.order_by("pk").values_list("support_wallet",
                                                                                "support_wallet_provider")), before)


class SessionVersionTests(Base):
    """A phone change (or an admin reset) stops an access token already issued at once, not after its lifetime."""
    def login_app(self, phone):
        r = self.client.post("/api/v1/auth/login/", {"phone": phone, "password": "P@ss1234"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200, r.content)
        return r.json()

    def me(self, access):
        return self.client.get("/api/v1/auth/me/", HTTP_AUTHORIZATION=f"Bearer {access}").status_code

    def test_an_open_app_stops_at_its_next_request_after_a_phone_change(self):
        worker = make_worker("+970599300300", name="سلمى")
        tokens = self.login_app("0599300300")
        self.assertEqual(self.me(tokens["access"]), 200)
        url = f"/ops/people/workers/{worker.worker_profile.pk}/edit/"
        self.confirm(url, self.save(url, phone="0599300309").context["ask"])
        self.assertEqual(self.me(tokens["access"]), 401)  # within its 15 minutes, refused now
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]},
                             content_type="application/json")
        self.assertEqual(r.status_code, 401)
        fresh = self.login_app("0599300309")  # the new number signs in, and its tokens work
        self.assertEqual(self.me(fresh["access"]), 200)
        r = self.client.post("/api/v1/auth/token/refresh/", {"refresh": fresh["refresh"]},
                             content_type="application/json")
        self.assertEqual(self.me(r.json()["access"]), 200)  # a refreshed access token keeps the claim

    def test_a_token_from_before_this_change_still_works_until_sessions_end(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        worker = make_worker("+970599300310")
        legacy = RefreshToken.for_user(worker)  # no session claim: counts as version 0
        self.assertEqual(self.me(str(legacy.access_token)), 200)
        from accounts.passwords import end_sessions
        end_sessions(worker)
        self.assertEqual(self.me(str(legacy.access_token)), 401)


class ListTests(Base):
    def test_the_page_line_is_three_separate_numbers(self):
        for n in range(31):
            make_worker(f"+9705993004{n:02d}")
        self.assertEqual(self.client.get("/ops/people/workers/").context["page_line"], "الصفحة ١ من ٢، والمجموع ٣١")
        self.assertEqual(self.client.get("/ops/people/workers/?lang=en").context["page_line"],
                         "Page 1 of 2, 31 in total")
        for n in range(3):
            make_business(f"+9705993005{n:02d}")
        self.assertEqual(self.client.get("/ops/people/businesses/?lang=ar").context["page_line"],
                         "الصفحة ١ من ١، والمجموع ٣")

    def test_test_accounts_are_hidden_by_default_and_shown_on_request(self):
        make_worker("+970599300600", name="حقيقي")
        make_worker("+970599300601", name="تجريبي", is_test=True)
        make_business("+970599300602", name="منشأة تجريبية", is_test=True)
        r = self.client.get("/ops/people/workers/")
        self.assertEqual([row["name"] for row in r.context["rows"]], ["حقيقي"])
        self.assertTrue(r.context["hide_test"])
        self.assertContains(r, "حسابات اختبار مخفية: ١")
        r = self.client.get("/ops/people/workers/?hide_test=0")
        self.assertEqual({row["name"] for row in r.context["rows"]}, {"حقيقي", "تجريبي"})
        self.assertContains(r, '<span class="badge other">تجريبي</span>')
        self.assertFalse(self.client.get("/ops/people/businesses/").context["rows"])
        self.assertEqual(len(self.client.get("/ops/people/businesses/?hide_test=0&hide_test=1").context["rows"]), 0)
        self.assertEqual(len(self.client.get("/ops/people/businesses/?hide_test=0").context["rows"]), 1)


class DeleteTests(Base):
    def url(self, profile):
        kind = "workers" if isinstance(profile, WorkerProfile) else "businesses"
        return f"/ops/people/{kind}/{profile.pk}/edit/"

    def unverified_worker(self, phone="+970599300700", name="سعاد"):
        worker = make_worker(phone, name=name)
        User.objects.filter(pk=worker.pk).update(is_verified=False)
        return WorkerProfile.objects.get(user=worker)

    def test_an_empty_account_is_deleted_after_a_question_naming_it(self):
        profile = self.unverified_worker()
        r = self.client.post(self.url(profile), {"action": "delete"})
        ask = r.context["ask"]
        self.assertIn("سعاد", ask["question"])
        self.assertIn("0700", ask["question"])
        r = self.confirm(self.url(profile), ask)
        self.assertEqual(r["Location"], "/ops/people/workers/")
        self.assertFalse(User.objects.filter(phone="+970599300700").exists())
        details = self.event("worker_deleted_by_admin").details
        self.assertEqual((details["name"], details["phone_last4"]), ("سعاد", "…0700"))
        self.assertNotIn("599300700", self.all_details())

    def test_refused_with_the_reason_named(self):
        verified = make_worker("+970599300710").worker_profile
        r = self.client.post(self.url(verified), {"action": "delete"})
        self.assertContains(r, "لا يُحذف هذا الحساب: موثَّق", status_code=400)
        programme = make_programme()
        with_work = self.unverified_worker("+970599300711")
        _, business = make_business("+970599300712")
        make_day(programme, business, with_work.user, programme.start_date)
        r = self.client.post(self.url(with_work), {"action": "delete"})
        self.assertContains(r, "له مهام", status_code=400)
        listed = self.unverified_worker("+970599300713")
        EligibleWorker.objects.create(programme=programme, worker=listed.user, phone_hash="f" * 64, pseudonym=1)
        self.assertContains(self.client.post(self.url(listed), {"action": "delete"}), "مربوط بقائمة مؤهلين",
                            status_code=400)
        User.objects.filter(pk=business.user_id).update(is_verified=False)
        r = self.client.post(f"{self.url(business)}?lang=en", {"action": "delete"})
        self.assertContains(r, "it has assignments", status_code=400)
        for profile in (verified, with_work, listed, business):
            self.assertTrue(type(profile).objects.filter(pk=profile.pk).exists())

    def test_a_donation_with_the_accounts_email_keeps_it(self):
        from fund import chuffed
        from fund.models import Campaign
        from programmes.models import Institution
        profile = self.unverified_worker("+970599300720")
        User.objects.filter(pk=profile.user_id).update(email="donor@example.org")
        fund = Institution.objects.create(name="صندوق", kind="WATHB_FUND")
        campaign = Campaign.objects.create(fund=fund, title_ar="ح", title_en="C")
        chuffed.record(chuffed.Parsed(donation_id="d-1", campaign_id="", amount=1000, currency="USD",
                                      converted_amount=1000, donated_at=timezone.now(), email="donor@example.org",
                                      first_name="D", category=""), campaign, "CSV")
        r = self.client.post(self.url(profile), {"action": "delete"})
        self.assertContains(r, "له تبرعات", status_code=400)
