"""The business's «الرصيد المحجوز» (/api/v1/programmes/reserve/): its balance per programme, its seats (share,
requested, deadline), Wathb's merchant wallet to transfer to, and «أعلمنا بتحويلك»."""
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsBusiness
from programmes.models import Programme
from reserve import closing
from reserve import money as M
from reserve import texts, weeks
from reserve.models import ReserveAccount, ReserveSeat
from reserve.views_common import account_json, merchant


def _business(request):
    return getattr(request.user, "business_profile", None)


class ReserveView(APIView):
    permission_classes = [IsBusiness]

    def get(self, request):
        business = _business(request)
        programmes = set(ReserveAccount.objects.filter(business=business).values_list("programme_id", flat=True)) | \
            set(ReserveSeat.objects.filter(business=business).values_list("week__programme_id", flat=True))
        accounts = []
        for programme in Programme.objects.filter(pk__in=programmes).order_by("-start_date"):
            account, _ = ReserveAccount.objects.get_or_create(programme=programme, business=business)
            accounts.append(account_json(account))
        # show: the apps show the screen only when the server says so (no app build when it is turned on); texts and
        # rules: every deadline, fee and rule sentence comes from here.
        shown = weeks.shown_to(business)
        return Response({"enabled": shown, "show": shown, "merchant": merchant(), "accounts": accounts,
                         "rules": texts.rules(), "texts": texts.business()})


class NotifyTransferView(APIView):
    """POST {"programme", "amount", "reference", "source_wallet"}: for the admin to match; adds nothing by itself."""
    permission_classes = [IsBusiness]

    def post(self, request):
        d = request.data
        programme = Programme.objects.filter(pk=d.get("programme")).first() if str(d.get("programme", "")).isdigit() \
            else None
        if programme is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        try:
            claim = M.claim_transfer(programme, _business(request), d.get("amount"), d.get("reference"),
                                     d.get("source_wallet"), request.user)
        except M.MoneyError as exc:
            return Response({"error": str(exc), "detail": M.ERRORS.get(str(exc), str(exc))}, status=400)
        return Response({"id": claim.pk, "status": claim.status, "created_at": claim.created_at.isoformat()},
                        status=status.HTTP_201_CREATED)




class RefundRequestView(APIView):
    """POST {"programme"}: «أعيدوا رصيدي»: the free balance back to the last wallet the business paid from."""
    permission_classes = [IsBusiness]

    def post(self, request):
        from reserve.views_common import refund_json
        pk = request.data.get("programme")
        programme = Programme.objects.filter(pk=pk).first() if str(pk or "").isdigit() else None
        if programme is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        try:
            refund = closing.request_refund(programme, _business(request), request.user)
        except closing.RefundError as exc:
            return Response({"error": str(exc), "detail": closing.ERRORS.get(str(exc), str(exc))}, status=400)
        return Response(refund_json(refund), status=status.HTTP_201_CREATED)
