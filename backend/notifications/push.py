"""Push notifications through Firebase Cloud Messaging (HTTP v1).

Every new in-app Notification is also pushed to the recipient's devices (notifications.signals).
The push is queued after the transaction commits and sent on a small thread pool with short
timeouts, so it never slows down or breaks the request that created the notification; failures
are only logged. Without credentials (GOOGLE_APPLICATION_CREDENTIALS) nothing is sent.

Lock-screen privacy: our titles always put names, amounts and job titles after the first colon
(«وصلك أجرك: 250 ₪»), so the push title is the part before it, and the body is a fixed line. The one
exception is an announcement from the admin (notifications.announcements), pushed as the admin wrote it.
Token values and credential contents are never logged.
"""
import logging
import os
import threading
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TIMEOUT = (3, 5)  # seconds: connect, read
ANDROID_CHANNEL = "wathb_alerts"

BODIES = {
    "JobListing": "افتح وَثْب لتفاصيل فرصة العمل.",
    "JobApplication": "افتح وَثْب لتفاصيل طلبك.",
    "Assignment": "افتح وَثْب لتفاصيل المهمة.",
    "WageObligation": "افتح وَثْب لتفاصيل الأجر.",
    "Dispute": "افتح وَثْب لتفاصيل الاعتراض.",
    "SupportPayment": "افتح وَثْب لتأكيد استلام دفعة الدعم.",
}
DEFAULT_BODY = "افتح وَثْب للتفاصيل."

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")
_load_lock = threading.Lock()
_refresh_lock = threading.Lock()
_state = {"loaded": False, "credentials": None}


def lock_screen_title(title):
    head = (title or "").split(":", 1)[0].strip()
    if head == "تذكير":  # reminder titles are fixed text, without names or amounts
        return title.strip()
    return head or "وَثْب"


def build_message(notification):
    if notification.notification_type == "ADMIN_ANNOUNCEMENT":
        # «إرسال إشعار» from the admin: the admin's own title and text, shown as written.
        title, body = notification.title.strip() or "وَثْب", notification.body
    else:
        title, body = lock_screen_title(notification.title), BODIES.get(notification.related_model, DEFAULT_BODY)
    return {
        "title": title,
        "body": body,
        # Data values must be strings; the app opens the related screen from them.
        "data": {
            "notification_id": str(notification.pk),
            "type": notification.notification_type,
            "related_model": notification.related_model or "",
            "related_id": notification.related_id or "",
        },
    }


def credentials():
    """The service-account credentials, loaded once per process; None when push is off."""
    if not _state["loaded"]:
        with _load_lock:
            if not _state["loaded"]:
                _state["credentials"] = _load_credentials()
                _state["loaded"] = True
    return _state["credentials"]


def is_configured():
    return credentials() is not None


def _load_credentials():
    path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
    if not path:
        logger.warning("Push disabled: GOOGLE_APPLICATION_CREDENTIALS is not set")
        return None
    try:
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_file(path, scopes=[SCOPE])
    except Exception as exc:
        logger.warning("Push disabled: Firebase credentials could not be loaded [%s]", type(exc).__name__)
        return None
    if not creds.project_id:
        logger.warning("Push disabled: the Firebase credentials have no project_id")
        return None
    return creds


def push_notification(notification):
    """Queue the push for a just-committed notification. Never raises."""
    try:
        creds = credentials()
        if creds is None:
            logger.info("Push skipped (no credentials) for notification %s", notification.pk)
            return
        if not notification.recipient.is_active:
            return
        from notifications.models import DeviceToken
        tokens = list(DeviceToken.objects.filter(user_id=notification.recipient_id).values_list("token", flat=True))
        if tokens:
            _submit(creds, tokens, build_message(notification))
    except Exception as exc:
        logger.warning("Push not queued for notification %s [%s]", getattr(notification, "pk", "?"),
                       type(exc).__name__)


def _submit(creds, tokens, message):
    _executor.submit(_thread_main, creds, tokens, message)


def _thread_main(creds, tokens, message):
    from django.db import connection
    try:
        _send_all(creds, tokens, message)
    finally:
        connection.close()  # the pool thread's own connection


def _access_token(creds):
    from google.auth.transport.requests import Request

    class ShortTimeoutRequest(Request):
        def __call__(self, *args, **kwargs):
            kwargs["timeout"] = TIMEOUT[1]
            return super().__call__(*args, **kwargs)

    with _refresh_lock:
        if not creds.valid:
            creds.refresh(ShortTimeoutRequest())
        return creds.token


def _send_all(creds, tokens, message):
    """Send one message to each token; forget tokens Firebase no longer knows. Never raises."""
    import requests
    from notifications.models import DeviceToken

    try:
        access_token = _access_token(creds)
    except Exception as exc:
        logger.warning("Push failed: no Firebase access token [%s]", type(exc).__name__)
        return
    url = f"https://fcm.googleapis.com/v1/projects/{creds.project_id}/messages:send"
    stale = []
    for token in tokens:
        payload = {"message": {
            "token": token,
            "notification": {"title": message["title"], "body": message["body"]},
            "data": message["data"],
            "android": {"priority": "HIGH", "notification": {"channel_id": ANDROID_CHANNEL}},
        }}
        try:
            r = requests.post(url, json=payload, headers={"Authorization": f"Bearer {access_token}"}, timeout=TIMEOUT)
        except Exception as exc:
            logger.warning("Push failed [%s]", type(exc).__name__)
            continue
        if r.status_code == 200:
            continue
        if r.status_code == 404 or "UNREGISTERED" in r.text:
            stale.append(token)
        else:
            logger.warning("Push rejected by Firebase: HTTP %s", r.status_code)
    if stale:
        try:
            DeviceToken.objects.filter(token__in=stale).delete()
            logger.info("Removed %d device token(s) Firebase no longer knows", len(stale))
        except Exception as exc:
            logger.warning("Could not remove stale device tokens [%s]", type(exc).__name__)
