from django.conf import settings
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView


class AppConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        from fund import weekly
        weekly.lazy()  # no cron on the free service: the fund's weekly check runs on the first call after its time
        data = {
            "min_supported_version_code": settings.APP_MIN_SUPPORTED_VERSION_CODE,
            "latest_version_code": settings.APP_LATEST_VERSION_CODE,
            "apk_download_url": settings.APP_APK_DOWNLOAD_URL,
            "support_whatsapp": settings.SUPPORT_WHATSAPP,
        }
        if getattr(settings, "DEMO_MODE", False):  # the demo service only; production never sends the key
            data["demo_mode"] = True
        return Response(data)
