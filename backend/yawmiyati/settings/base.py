from pathlib import Path
from datetime import timedelta
from decouple import config, Csv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config("DJANGO_SECRET_KEY")
DEBUG = config("DJANGO_DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("DJANGO_ALLOWED_HOSTS", default="localhost", cast=Csv())

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "drf_spectacular",
    "django_filters",
    # Internal
    "accounts",
    "businesses",
    "jobs",
    "assignments",
    "wages",
    "disputes",
    "funding",
    "notifications",
    "audit",
    "reporting",
    "observers",
    "programmes",
    "placements",
    "fund",
    "reserve",
    "moderation",
    "sms",
    "adminweb",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "yawmiyati.middleware.ApiArabicLocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "observers.middleware.ObserverAccessMiddleware",
    "programmes.middleware.InstitutionAccessMiddleware",
    "adminweb.middleware.AdminWebMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "yawmiyati.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "yawmiyati.wsgi.application"
ASGI_APPLICATION = "yawmiyati.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": config("DB_NAME", default="yawmiyati_dev"),
        "USER": config("DB_USER", default="macbook"),
        "PASSWORD": config("DB_PASSWORD", default=""),
        "HOST": config("DB_HOST", default="localhost"),
        "PORT": config("DB_PORT", default="5432"),
    }
}

AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    "accounts.backends.PhoneAuthBackend",
    "observers.backends.ObserverEmailBackend",
    "programmes.backends.InstitutionEmailBackend",
]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ar"
TIME_ZONE = "Asia/Gaza"
USE_I18N = True
# Project 'ar' catalog: fills the few gaps in DRF/SimpleJWT's built-in Arabic.
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / config("MEDIA_ROOT", default="media")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.AppJWTAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.OrderingFilter",
        "rest_framework.filters.SearchFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "yawmiyati.exception_handler.custom_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "login_per_ip": "10/min",
        "login_per_phone": "5/min",
        "delete_account": "5/hour",
        "acknowledge_password": "10/hour",
        "change_password": "10/hour",
        "wage_wallet": "10/hour",
    },
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=config("JWT_ACCESS_TOKEN_LIFETIME_MINUTES", default=15, cast=int)
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=config("JWT_REFRESH_TOKEN_LIFETIME_DAYS", default=7, cast=int)
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    # INSTITUTION users' refresh tokens live 24 hours (programmes.tokens); other roles as above.
    "TOKEN_REFRESH_SERIALIZER": "programmes.tokens.RoleAwareTokenRefreshSerializer",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Yawmiyati API",
    "DESCRIPTION": "Daily work marketplace API for Gaza",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "COMPONENT_SPLIT_REQUEST": True,
}

MAX_UPLOAD_SIZE_BYTES = config("MAX_UPLOAD_SIZE_BYTES", default=5 * 1024 * 1024, cast=int)
ALLOWED_UPLOAD_CONTENT_TYPES = ["image/jpeg", "image/png", "application/pdf"]
# Payment evidence (upload and download) answers 410 Gone while this is False: no app uses it, and
# without external storage the files would not survive a redeploy. Deliberately not read from the
# environment: turning it back on is a code change, made together with the storage.
PAYMENT_EVIDENCE_ENABLED = False

CORS_ALLOWED_ORIGINS = config(
    "CORS_ALLOWED_ORIGINS",
    default="http://localhost:3000",
    cast=Csv(),
)

# National ID HMAC key — required in production, optional in dev/test.
NATIONAL_ID_HMAC_KEY = config("NATIONAL_ID_HMAC_KEY", default="")

# App update config — served by /api/v1/app/config/ (no auth).
# ── Wage payments (Jawwal Pay) ─────────────────────────────────────────────────
# A worker's wage never passes through Wathb: it goes straight from the business's wallet to the worker's. Donations
# to the Wathb Fund and programme budgets are held by Wathb until they are paid out, and every movement is recorded
# (as site/privacy/index.html says).
# Off (default): manual mode — the business transfers in its own Jawwal Pay app and
# confirms in Wathb; the worker's acknowledgement is the proof.
# On: the server initiates the transfer through PAYMENT_PROVIDER, and only if that
# provider reports itself available (the Jawwal Pay adapter does not, until it exists).
JAWWAL_PAY_AUTOMATIC = config("JAWWAL_PAY_AUTOMATIC", default=False, cast=bool)
# «محفظة استلام الأجر» (accounts.wage_wallet): while off, the apps hide the choice and the server refuses changes, so
# every worker is paid at Jawwal Pay on the registered phone. Turn on only after every business app in use names the
# provider (docs/play-store/release-day.md, «محفظة استلام الأجر»).
WAGE_WALLET_CHOICE_ENABLED = config("WAGE_WALLET_CHOICE_ENABLED", default=False, cast=bool)
# «وَثْب يدفع عنكم» (programmes.wathb): while off, the server refuses payer=WATHB on create and edit. Turn on only
# after the apps that name the payer in «دفعات الدعم» are required (docs/play-store/release-day.md).
WATHB_PAYS_ENABLED = config("WATHB_PAYS_ENABLED", default=False, cast=bool)
# Placements (docs/PLACEMENTS.md): programme kinds, host kinds and worker qualifications. While off, no new endpoint
# answers, no new field appears in any API response and no new form field shows; the suite passes unchanged.
PLACEMENTS_ENABLED = config("PLACEMENTS_ENABLED", default=False, cast=bool)
# The qualification certificate upload (placements.api). Off until the server has external storage: files go to
# MEDIA_ROOT, which does not survive a redeploy on the production host. DOCUMENT_CHECKED never needs the file: a
# member of the institution marks the qualification checked after seeing the certificate outside the app.
QUALIFICATION_DOCUMENTS_ENABLED = config("QUALIFICATION_DOCUMENTS_ENABLED", default=False, cast=bool)
# «حساب المؤسسة»'s welcome page (/org/welcome/, programmes.views.welcome). ORG_SAMPLE_URL: the sample programme on the
# demo service (empty: every trace of the sample is hidden). ORG_CONTACT_NAME and ORG_CONTACT_PHONE: the contact line
# (either empty: no contact line).
ORG_SAMPLE_URL = config("ORG_SAMPLE_URL", default="")
ORG_CONTACT_NAME = config("ORG_CONTACT_NAME", default="")
ORG_CONTACT_PHONE = config("ORG_CONTACT_PHONE", default="")
# The reserved wage balance for supported days (reserve/, docs/reserved-wage-balance.md). Off until the owner turns it
# on (the merchant wallet's contract and the legal answer first). Timings in hours unless named in days.
RESERVED_WAGES_ENABLED = config("RESERVED_WAGES_ENABLED", default=False, cast=bool)
RESERVE_REQUEST_DAYS = config("RESERVE_REQUEST_DAYS", default=4, cast=int)
RESERVE_PAY_HOURS = config("RESERVE_PAY_HOURS", default=48, cast=int)
RESERVE_REPLACEMENT_HOURS = config("RESERVE_REPLACEMENT_HOURS", default=24, cast=int)
RESERVE_MIN_GAP_HOURS = config("RESERVE_MIN_GAP_HOURS", default=24, cast=int)
RESERVE_CONFIRM_HOURS = config("RESERVE_CONFIRM_HOURS", default=24, cast=int)
RESERVE_MANUAL_PAYOUT_HOURS = config("RESERVE_MANUAL_PAYOUT_HOURS", default=24, cast=int)
RESERVE_WEEK_CLOSE_HOURS = config("RESERVE_WEEK_CLOSE_HOURS", default=24, cast=int)
RESERVE_RECONCILE_HOURS = config("RESERVE_RECONCILE_HOURS", default=24, cast=int)
RESERVE_REFUND_DAYS = config("RESERVE_REFUND_DAYS", default=3, cast=int)
RESERVE_TOPUP_FEE_BEARER = config("RESERVE_TOPUP_FEE_BEARER", default="business")
RESERVE_PAYOUT_FEE_BEARER = config("RESERVE_PAYOUT_FEE_BEARER", default="wathb")
RESERVE_REFUND_FEE_BEARER = config("RESERVE_REFUND_FEE_BEARER", default="business")
WATHB_MERCHANT_WALLET = config("WATHB_MERCHANT_WALLET", default="")
WATHB_MERCHANT_PROVIDER = config("WATHB_MERCHANT_PROVIDER", default="JAWWAL_PAY")
# The weekly reconciliation (reporting.reconciliation): a wage declared paid and not confirmed by the worker after
# this many hours (also «الأجور المتأخرة», wages.views.AdminStaleWageListView), and a support payment the business has
# not answered after this many days (fund daily and institution weekly alike).
RECONCILIATION_WAGE_HOURS = config("RECONCILIATION_WAGE_HOURS", default=24, cast=int)
RECONCILIATION_SUPPORT_DAYS = config("RECONCILIATION_SUPPORT_DAYS", default=3, cast=int)
PAYMENT_PROVIDER = config("PAYMENT_PROVIDER", default="jawwal")
IS_PRODUCTION = False

APP_MIN_SUPPORTED_VERSION_CODE = config("APP_MIN_SUPPORTED_VERSION_CODE", default=1, cast=int)
# The iPhone app's own minimum (CFBundleVersion, the build number): a lower build shows «يجب تحديث التطبيق» and
# nothing else. 0 = off. IOS_APP_STORE_URL, when set, is the button's link (empty: the screen shows only the text).
IOS_MIN_SUPPORTED_BUILD = config("IOS_MIN_SUPPORTED_BUILD", default=0, cast=int)
IOS_APP_STORE_URL = config("IOS_APP_STORE_URL", default="")
# Oldest consent version still accepted (accounts/consent.py). Release-day switch, with the line above.
CONSENT_REQUIRED_VERSION = config("CONSENT_REQUIRED_VERSION", default=1, cast=int)
APP_LATEST_VERSION_CODE = config("APP_LATEST_VERSION_CODE", default=1, cast=int)
APP_APK_DOWNLOAD_URL = config("APP_APK_DOWNLOAD_URL", default="")
SUPPORT_WHATSAPP = config("SUPPORT_WHATSAPP", default="+970000000000")

# Observer dashboard (observers app): read-only web access for partners, team members and funders.
OBSERVER_BASE_URL = config("OBSERVER_BASE_URL", default="https://wathb-api2.onrender.com")
OBSERVER_LINK_TIMEOUT_SECONDS = 48 * 3600   # one-time set-password link
OBSERVER_SESSION_SECONDS = 4 * 3600         # observers sign in again after 4 hours

# «حساب المؤسسة» (programmes app, /org/). Members sign in like observers (same link lifetime and
# session length). Phones on an institution's list are kept only as HMAC-SHA256 with this key.
ELIGIBILITY_HASH_KEY = config("ELIGIBILITY_HASH_KEY", default="")

# صندوق وَثْب (fund app). Donor reference codes are kept only as HMAC-SHA256 with DONOR_REF_HASH_KEY; Chuffed signs
# its webhook with CHUFFED_WEBHOOK_SECRET (the signing secret set on the campaign's webhook). Both empty: refused.
DONOR_REF_HASH_KEY = config("DONOR_REF_HASH_KEY", default="")
CHUFFED_WEBHOOK_SECRET = config("CHUFFED_WEBHOOK_SECRET", default="")
# The donor portal (/donor/) is served by this backend; the thank-you emails link to it.
PUBLIC_BASE_URL = config("PUBLIC_BASE_URL", default="")
DONOR_PORTAL_URL = f"{PUBLIC_BASE_URL.rstrip('/')}/donor/" if PUBLIC_BASE_URL else "/donor/"

# The fund's emails (fund/mailer.py) leave through any SMTP provider, with no code change: for Resend,
# EMAIL_HOST=smtp.resend.com, EMAIL_HOST_USER=resend and the API key as EMAIL_HOST_PASSWORD. Nothing is sent unless
# EMAIL_SENDING_ENABLED is true. Port 587 with EMAIL_USE_TLS (the default), or 465 with EMAIL_USE_SSL.
EMAIL_SENDING_ENABLED = config("EMAIL_SENDING_ENABLED", default=False, cast=bool)
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = config("EMAIL_HOST", default="")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_SSL = config("EMAIL_USE_SSL", default=False, cast=bool)
EMAIL_USE_TLS = config("EMAIL_USE_TLS", default=not EMAIL_USE_SSL, cast=bool)
EMAIL_TIMEOUT = config("EMAIL_TIMEOUT", default=8, cast=int)  # the Chuffed webhook answers within 10 seconds
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default="")  # e.g. "Wathb Fund <fund@wathb.quotefather.com>"
FUND_REPLY_TO = config("FUND_REPLY_TO", default="")

# The scheduler's call to POST /internal/cycle/ (yawmiyati/cycle_view.py), in the X-Cycle-Secret header. At least 32
# characters; unset or shorter, the endpoint answers 404 to everyone. The same value on the web service and the cron.
CYCLE_SECRET = config("CYCLE_SECRET", default="")

# SMS through HotSMS (sms app, REST API v2). Nothing is sent unless SMS_SENDING_ENABLED is true. HOTSMS_API_TOKEN is
# the static API token from the HotSMS portal (Settings > Security); HOTSMS_SENDER the approved sender name.
# HOTSMS_DLR_KEY guards the delivery-report webhook (/hooks/hotsms/dlr/): HotSMS does not sign its requests.
SMS_SENDING_ENABLED = config("SMS_SENDING_ENABLED", default=False, cast=bool)
HOTSMS_API_TOKEN = config("HOTSMS_API_TOKEN", default="")
HOTSMS_SENDER = config("HOTSMS_SENDER", default="Wathb")
HOTSMS_DLR_KEY = config("HOTSMS_DLR_KEY", default="")
SMS_LOW_CREDIT_THRESHOLD = config("SMS_LOW_CREDIT_THRESHOLD", default=200, cast=int)
# The evening wage reminders of fund programmes also go by SMS (fund.daily.send_reminders).
SMS_WAGE_REMINDERS_ENABLED = config("SMS_WAGE_REMINDERS_ENABLED", default=False, cast=bool)
# Phone codes by SMS (sms.codes): registration, password reset, confirming one's number. While SMS_OTP_ENABLED is
# false the code endpoints answer 503. SMS_PHONE_VERIFICATION_REQUIRED refuses registration without a verified phone.
SMS_OTP_ENABLED = config("SMS_OTP_ENABLED", default=False, cast=bool)
SMS_PHONE_VERIFICATION_REQUIRED = config("SMS_PHONE_VERIFICATION_REQUIRED", default=False, cast=bool)
# A cap on all codes across all phones (rolling hour and day): many phones share one IP behind a carrier's NAT and an
# attacker can rotate addresses, so this bounds the spam and the credit spent whatever the IP. Reached: send-code
# answers 503, admins are told.
SMS_OTP_HOURLY_CAP = config("SMS_OTP_HOURLY_CAP", default=30, cast=int)
SMS_OTP_DAILY_CAP = config("SMS_OTP_DAILY_CAP", default=100, cast=int)

# The client's IP (yawmiyati.request_ip): the TRUSTED_PROXY_HOPS-th X-Forwarded-For entry from the right, the address
# our outermost proxy saw; never the first entry, which any client can set. 0 ignores the header (no proxy). Default 1
# for Render: the entry Render's proxy appends. Check it with GET /api/v1/admin/request-ip/ (docs/DEPLOY_PROGRAMMES.md).
TRUSTED_PROXY_HOPS = config("TRUSTED_PROXY_HOPS", default=1, cast=int)

# Paying through a provider (Jawwal Pay through Phoenix, wages/payments/collect.py): the apps draw the payment card
# and the payout buttons the server sends. Off until the provider's API is wired. PAYMENT_UI_PREVIEW shows samples
# (nothing created or sent) and only on the demo service (settings/demo.py).
PAYMENT_COLLECTION_ENABLED = config("PAYMENT_COLLECTION_ENABLED", default=False, cast=bool)
PAYOUT_PROVIDER_ENABLED = config("PAYOUT_PROVIDER_ENABLED", default=False, cast=bool)
PAYMENT_UI_PREVIEW = config("PAYMENT_UI_PREVIEW", default=False, cast=bool)

# «تحويل الأجر» by hand to a worker at Jawwal Pay: a button that opens the dialer on Jawwal Pay's own transfer code,
# tel:*268*1*<worker's number>*<shekels>#, and the same code as a copyable line (wages/payments/collect.py). The payer
# types the wallet PIN on Jawwal Pay's own screen; Wathb never builds a code with a PIN. Off until seen on a real phone.
JAWWAL_PAY_USSD_SHORTCUT_ENABLED = config("JAWWAL_PAY_USSD_SHORTCUT_ENABLED", default=False, cast=bool)
