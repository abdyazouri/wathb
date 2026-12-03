# CONSENT_VERSION is the newest consent text, the one the apps show. settings.CONSENT_REQUIRED_VERSION
# (env var, default 1) is the oldest version still accepted: registration needs at least that version,
# and a worker or business whose accepted version is older gets 403 consent_required everywhere until
# they accept the newest one (POST auth/consent/).
#
# RELEASE RULE: when CONSENT_VERSION is bumped, raise versionCode in android/app/build.gradle.kts in the
# same release. Raise CONSENT_REQUIRED_VERSION on Render only together with APP_MIN_SUPPORTED_VERSION_CODE,
# once the new app is available: older apps must update before the server refuses their consent.
# The text is repeated in android ConsentScreen.kt and ios RegisterViews.swift; keep all three identical.
from django.conf import settings
from rest_framework.exceptions import PermissionDenied

from accounts.models import Role

CONSENT_VERSION = 2
CONSENT_ROLES = (Role.WORKER, Role.BUSINESS)


class ConsentRequired(PermissionDenied):
    default_detail = "يجب الموافقة على الشروط وسياسة الخصوصية المحدّثة قبل المتابعة."
    error_code = "consent_required"


def consent_required(user):
    """A worker or business whose accepted consent is older than the oldest still accepted.
    Nobody is asked while CONSENT_REQUIRED_VERSION is 1 (before the switch): some accounts have no
    recorded consent (made before consent existed, or by an admin), and they must not be blocked then.
    After the switch they are asked like everyone else."""
    required = settings.CONSENT_REQUIRED_VERSION
    return required > 1 and user.role in CONSENT_ROLES and (user.consent_version or 0) < required


CONSENT_TEXT = """شروط الاستخدام وسياسة الخصوصية — وَثْب

باستخدامك لتطبيق وَثْب، فإنك توافق على ما يلي:

١. جمع البيانات
نجمع رقم هاتفك وبيانات ملفك الشخصي وسجل عملك على المنصة.

٢. استخدام البيانات
تُستخدم بياناتك لمطابقتك بأصحاب العمل، وإدارة المدفوعات، وتحسين الخدمة، وضمان سلامة المنصة.

٣. حماية بياناتك
لا نبيع بياناتك ولا نشاركها مع أطراف خارجية لأغراض تجارية.
حاضنتنا Tech for Palestine تطّلع، عبر لوحة متابعة للقراءة فقط، على أسماء المنشآت والعمال، وعناوين فرص العمل، وحالة العمل والأجور، دون أرقام الهواتف أو الهويات أو بيانات المحافظ أو أرقام العمليات أو نصوص الاعتراضات.

٤. حقوقك
يحق لك حذف حسابك وبياناتك في أي وقت من «حسابي ← حذف حسابي» في التطبيق، أو بالتواصل مع الدعم.

٥. التعديلات
قد نُحدِّث هذه الشروط ونُخطرك بأي تغييرات جوهرية.

بالمتابعة، تؤكد أنك قرأت هذه الشروط وتوافق عليها."""
