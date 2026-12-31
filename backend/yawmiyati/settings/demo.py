"""Isolated demo of «حساب المؤسسة» (/org/) for presentations: its own SQLite file and fictional data only.

Render service wathb-demo (Build: bash build_demo.sh) runs with DJANGO_SETTINGS_MODULE=yawmiyati.settings.demo.
The file demo.sqlite3 is created and seeded during the build (seed_org_demo); whatever is done in the demo is
gone when the service restarts or sleeps, because the instance's disk goes back to the build.

- Never PostgreSQL: DATABASES is replaced, so every DB_* variable is ignored, and any other engine is refused.
- Nothing leaves the demo: no push (the Firebase credentials variable is cleared), console email, no SMS or
  WhatsApp, JAWWAL_PAY_AUTOMATIC off whatever the environment says.
- Only /org/, the mobile API (/api/v1/, for the «وَثْب تجريبي» iPhone build) and robots.txt are served
  (programmes.demo.DemoModeMiddleware); Django admin and the observer pages are 404.
- Local preview over http://127.0.0.1 only with DEMO_LOCAL_PREVIEW=1, which is refused on Render.

Environment: DJANGO_SECRET_KEY, and for seed_org_demo the DEMO_* logins (see that command).
RENDER_EXTERNAL_HOSTNAME is set by Render itself. DEMO_EXTRA_HOSTS (optional, comma separated): more names the demo
answers at. ORG_ACCOUNT_URL (default https://app.wathb.quotefather.com): where the sample's «الرجوع إلى حسابكم» leads.
"""
import hashlib
import os

# notifications.push reads this variable directly: cleared before anything can load the credentials.
os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)

from decouple import Csv, config  # noqa: E402
from django.core.exceptions import ImproperlyConfigured  # noqa: E402

from .base import *  # noqa: F401, F403, E402

DEMO_MODE = True
DEBUG = False
IS_PRODUCTION = True  # production posture: no Django admin, no fake payment provider, no seed_institution_demo

DEMO_LOCAL_PREVIEW = config("DEMO_LOCAL_PREVIEW", default=False, cast=bool)
if DEMO_LOCAL_PREVIEW and os.environ.get("RENDER"):
    raise ImproperlyConfigured("DEMO_LOCAL_PREVIEW is for a local preview only, never on Render.")

# ── database: one SQLite file, nothing else ─────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "demo.sqlite3",  # noqa: F405
        "OPTIONS": {
            "timeout": 20,  # seconds a writer waits for the lock (busy timeout)
            "transaction_mode": "IMMEDIATE",  # take the write lock at BEGIN: no mid-transaction "database is locked"
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",  # readers never block the writer
        },
    }
}
if DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
    raise ImproperlyConfigured("The demo runs on SQLite only.")

# ── hosts and HTTPS (as production) ─────────────────────────────────────────────
_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()
ALLOWED_HOSTS = [_host] if _host else []
# More names the demo answers at (comma separated), e.g. demo.wathb.quotefather.com.
ALLOWED_HOSTS += config("DEMO_EXTRA_HOSTS", default="", cast=Csv())
if DEMO_LOCAL_PREVIEW:
    ALLOWED_HOSTS += ["127.0.0.1", "localhost"]
else:
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOWED_ORIGINS = []

# The sample programme (/org/sample/, programmes/sample_seed.py): «الرجوع إلى حسابكم» leads to ORG_ACCOUNT_URL + "/org/",
# the institution's real account.
ORG_ACCOUNT_URL = config("ORG_ACCOUNT_URL", default="https://app.wathb.quotefather.com").rstrip("/")

# ── only the /org/ pages ────────────────────────────────────────────────────────
ROOT_URLCONF = "yawmiyati.demo_urls"
MIDDLEWARE = [
    MIDDLEWARE[0],  # noqa: F405  SecurityMiddleware (HTTPS redirect first)
    "programmes.demo.DemoModeMiddleware",
    *MIDDLEWARE[1:],  # noqa: F405
]
TEMPLATES = [{**TEMPLATES[0], "OPTIONS": {  # noqa: F405
    **TEMPLATES[0]["OPTIONS"],  # noqa: F405
    "context_processors": [*TEMPLATES[0]["OPTIONS"]["context_processors"], "programmes.demo.demo_mode"],  # noqa: F405
}}]

# ── nothing leaves the demo ─────────────────────────────────────────────────────
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
EMAIL_SENDING_ENABLED = False  # the fund's emails stay in «البريد الصادر», whatever the variables say
SMS_SENDING_ENABLED = False  # no SMS leaves the demo, and it never calls HotSMS
HOTSMS_API_TOKEN = ""
SMS_WAGE_REMINDERS_ENABLED = False
SMS_OTP_ENABLED = False
SMS_PHONE_VERIFICATION_REQUIRED = False
JAWWAL_PAY_AUTOMATIC = False
PAYMENT_PROVIDER = "jawwal"
# Placements (docs/PLACEMENTS.md): off unless the demo service sets PLACEMENTS_ENABLED=true; then build_demo.sh also
# seeds the sample placement programme (seed_placement_demo, phase 9). Document uploads stay off on the demo.
PLACEMENTS_ENABLED = config("PLACEMENTS_ENABLED", default=False, cast=bool)
QUALIFICATION_DOCUMENTS_ENABLED = False

# Fingerprints of the fictional list's phone numbers: derived from the secret key, so no extra variable.
ELIGIBILITY_HASH_KEY = hashlib.sha256(b"wathb-demo-eligibility:" + SECRET_KEY.encode()).hexdigest()  # noqa: F405
OBSERVER_BASE_URL = f"https://{_host}" if _host else "http://127.0.0.1:8000"
PUBLIC_BASE_URL = PUBLIC_BASE_URL or OBSERVER_BASE_URL  # noqa: F405
DONOR_PORTAL_URL = f"{PUBLIC_BASE_URL.rstrip('/')}/donor/"
# The fund (fund app): derived from the secret key unless set, so the demo needs no extra variables. The simulated
# donations are signed with this webhook secret.
DONOR_REF_HASH_KEY = DONOR_REF_HASH_KEY or hashlib.sha256(b"wathb-demo-donor-ref:" + SECRET_KEY.encode()).hexdigest()  # noqa: F405
CHUFFED_WEBHOOK_SECRET = CHUFFED_WEBHOOK_SECRET or hashlib.sha256(b"wathb-demo-chuffed:" + SECRET_KEY.encode()).hexdigest()  # noqa: F405

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"django": {"handlers": ["console"], "level": "ERROR", "propagate": False}},
}
