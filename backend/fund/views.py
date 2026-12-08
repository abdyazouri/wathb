"""POST /hooks/chuffed/ — Chuffed's signed donation webhook (fund.chuffed.handle_webhook)."""
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from fund.chuffed import handle_webhook


@csrf_exempt
@require_POST
def chuffed_webhook(request):
    status, reason = handle_webhook(request.body, request.headers.get("Signature", ""))
    return JsonResponse({"status": reason}, status=status)
