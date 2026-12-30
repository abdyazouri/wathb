from django.conf import settings
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class AppConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from sms import codes
        from yawmiyati import cycle
        cycle.run_throttled()  # a backup for the scheduler (manage.py run_cycle every 15 minutes)
        data = {
            "min_supported_version_code": settings.APP_MIN_SUPPORTED_VERSION_CODE,
            "latest_version_code": settings.APP_LATEST_VERSION_CODE,
            "apk_download_url": settings.APP_APK_DOWNLOAD_URL,
            "support_whatsapp": settings.SUPPORT_WHATSAPP,
            # Phone codes by SMS: the apps show code verification at registration, «نسيت كلمة السر؟» and «تأكيد
            # رقمي» only when sms_otp_enabled; registration needs a code when phone_verification_required.
            "sms_otp_enabled": codes.available(),
            "phone_verification_required": codes.verification_required(),
            # «محفظة استلام الأجر» in the worker's profile (accounts.wage_wallet). Optional for the apps.
            "wage_wallet_choice_enabled": bool(settings.WAGE_WALLET_CHOICE_ENABLED),
            # The iPhone app's forced update (Android reads min_supported_version_code). 0 = off.
            "ios_min_supported_build": settings.IOS_MIN_SUPPORTED_BUILD,
            "ios_app_store_url": settings.IOS_APP_STORE_URL,
            # «وَثْب يدفع عنكم» offered in the admin's programme form (optional for the apps).
            "wathb_pays_enabled": bool(settings.WATHB_PAYS_ENABLED),
        }
        if settings.PLACEMENTS_ENABLED:  # placements (docs/PLACEMENTS.md): the key exists only while on
            data["placements_enabled"] = True
        if getattr(settings, "DEMO_MODE", False):  # the demo service only; production never sends the key
            data["demo_mode"] = True
        return Response(data)


class AppRulesView(APIView):
    """GET /api/v1/app/rules/: the business rules the apps show (yawmiyati/app_rules.py). Public: labels only."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from yawmiyati import app_rules
        return Response(app_rules.rules())
