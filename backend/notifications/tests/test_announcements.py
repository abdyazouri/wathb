"""«إرسال إشعار» (admin → a group of users): audiences, preview, the push as written, history, access."""
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.deletion import delete_account
from accounts.models import BusinessProfile, Role, WorkerProfile
from jobs.tests.test_jobs import make_business, make_user, make_worker
from notifications import push
from notifications.models import Notification, NotificationType

URL = reverse("admin-announcements")


class AnnouncementTests(APITestCase):

    def setUp(self):
        self.admin = make_user("+970599031000", Role.ADMIN)
        self.real_worker = make_worker("+970599031001")
        self.test_worker = make_worker("+970590020001")
        WorkerProfile.objects.filter(user=self.test_worker).update(is_test=True)
        self.real_biz_user, _ = make_business("+970599031002")
        self.test_biz_user, test_biz = make_business("+970590010001")
        BusinessProfile.objects.filter(pk=test_biz.pk).update(is_test=True)
        self.client.force_authenticate(user=self.admin)

    def send(self, audience, phones=None, preview=False, title="تحديث جديد", body="جرّب النسخة الجديدة من وَثْب."):
        payload = {"title": title, "body": body, "audience": audience, "preview": preview}
        if phones is not None:
            payload["phones"] = phones
        return self.client.post(URL, payload, format="json")

    def received(self):
        return set(Notification.objects.filter(notification_type=NotificationType.ADMIN_ANNOUNCEMENT)
                   .values_list("recipient__phone", flat=True))

    def test_audiences(self):
        cases = {
            "TESTERS": {"+970590020001", "+970590010001"},
            "WORKERS": {"+970599031001", "+970590020001"},
            "BUSINESSES": {"+970599031002", "+970590010001"},
            "ALL": {"+970599031001", "+970590020001", "+970599031002", "+970590010001"},
        }
        for audience, expected in cases.items():
            with self.subTest(audience=audience):
                Notification.objects.all().delete()
                response = self.send(audience)
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                self.assertEqual(response.data["sent"], len(expected))
                self.assertEqual(self.received(), expected)
        self.assertNotIn(self.admin.phone, self.received())

    def test_phones_reports_unknown_numbers(self):
        response = self.send("PHONES", phones=["0599031001", " 0590010001 ", "0599999999", "123"])
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(response.data["sent"], 2)
        self.assertEqual(sorted(response.data["unknown_phones"]), ["0599999999", "123"])
        self.assertEqual(self.received(), {"+970599031001", "+970590010001"})

    def test_preview_counts_without_sending(self):
        response = self.send("TESTERS", preview=True)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, {"recipients": 2, "unknown_phones": []})
        # The count is shown while the admin is still writing.
        response = self.send("ALL", preview=True, title="", body="")
        self.assertEqual(response.data["recipients"], 4)
        self.assertFalse(Notification.objects.exists())

    def test_deleted_and_inactive_accounts_are_left_out(self):
        delete_account(self.real_worker)
        self.test_worker.is_active = False
        self.test_worker.save(update_fields=["is_active"])
        response = self.send("WORKERS", preview=True)
        self.assertEqual(response.data["recipients"], 0)
        response = self.send("WORKERS")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Notification.objects.exists())

    def test_validation(self):
        for payload in ({"audience": "TESTERS", "title": "", "body": "x"},
                        {"audience": "TESTERS", "title": "x", "body": ""},
                        {"audience": "TESTERS", "title": "x" * 81, "body": "x"},
                        {"audience": "NOBODY", "title": "x", "body": "x"},
                        {"audience": "PHONES", "title": "x", "body": "x"}):
            with self.subTest(payload=payload):
                response = self.client.post(URL, payload, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Notification.objects.exists())

    def test_the_push_shows_the_text_as_written(self):
        self.send("PHONES", phones=["0599031001"], title="تحديث: نسخة جديدة", body="حدّث التطبيق من Google Play.")
        message = push.build_message(Notification.objects.get())
        self.assertEqual(message["title"], "تحديث: نسخة جديدة")
        self.assertEqual(message["body"], "حدّث التطبيق من Google Play.")
        self.assertEqual(message["data"]["type"], "ADMIN_ANNOUNCEMENT")
        self.assertEqual(message["data"]["related_model"], "")

    def test_recipient_sees_it_in_their_list(self):
        self.send("PHONES", phones=["0599031001"])
        self.client.force_authenticate(user=self.real_worker)
        rows = self.client.get(reverse("notification-list")).data
        rows = rows["results"] if isinstance(rows, dict) else rows
        self.assertEqual([(r["title"], r["body"]) for r in rows], [("تحديث جديد", "جرّب النسخة الجديدة من وَثْب.")])

    def test_history_newest_first_without_phone_numbers(self):
        self.send("TESTERS", title="الأول")
        self.send("PHONES", phones=["0599031001"], title="الثاني")
        self.send("ALL", preview=True, title="معاينة فقط")
        history = self.client.get(URL).data
        self.assertEqual([(h["title"], h["audience"], h["recipients"]) for h in history],
                         [("الثاني", "PHONES", 1), ("الأول", "TESTERS", 2)])
        self.assertNotIn("0599031001", str(history))
        self.assertNotIn("+970599031001", str(history))

    def test_only_admins(self):
        for user in (self.real_worker, self.real_biz_user):
            with self.subTest(role=user.role):
                self.client.force_authenticate(user=user)
                self.assertEqual(self.send("ALL").status_code, status.HTTP_403_FORBIDDEN)
                self.assertEqual(self.client.get(URL).status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Notification.objects.exists())
