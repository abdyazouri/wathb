from .base import *  # noqa: F401, F403

DEBUG = False
ALLOWED_HOSTS = ["localhost", "testserver"]

PAYMENT_PROVIDER = "fake"
JAWWAL_PAY_AUTOMATIC = False  # payment tests switch it on explicitly

# Disable throttling in tests — override DEFAULT_THROTTLE_RATES to very high values
# (PhoneTokenObtainPairView uses explicit throttle_classes so we also override the cache key)
REST_FRAMEWORK["DEFAULT_THROTTLE_CLASSES"] = []
REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    "login_per_ip": "1000/min",
    "login_per_phone": "1000/min",
    "delete_account": "1000/min",
    "acknowledge_password": "1000/min",
    "change_password": "1000/min",
    "wage_wallet": "1000/min",
}

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "yawmiyati_test",
        "USER": "macbook",
        "PASSWORD": "",
        "HOST": "localhost",
        "PORT": "5432",
    }
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

MEDIA_ROOT = "/tmp/yawmiyati_test_media/"

# The fund: test-only keys (fund tests override them where it matters).
DONOR_REF_HASH_KEY = "test-donor-reference-key"
CHUFFED_WEBHOOK_SECRET = "test-chuffed-secret"

# SMS: off unless a test switches it on; HotSMS is never called (tests mock sms.hotsms).
SMS_SENDING_ENABLED = False
HOTSMS_API_TOKEN = ""
HOTSMS_DLR_KEY = "test-dlr-key"
SMS_WAGE_REMINDERS_ENABLED = False
SMS_OTP_ENABLED = False
SMS_PHONE_VERIFICATION_REQUIRED = False

# Placements: off; the placements tests turn it on with override_settings.
PLACEMENTS_ENABLED = False
QUALIFICATION_DOCUMENTS_ENABLED = False

# Resets in-memory state (the HotSMS circuit breaker) before every test.
TEST_RUNNER = "yawmiyati.test_runner.Runner"
