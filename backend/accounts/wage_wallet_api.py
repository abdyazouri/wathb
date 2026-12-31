"""«محفظة استلام الأجر» for the signed-in worker (/api/v1/workers/wage-wallet/…), accounts.wage_wallet.

- GET wage-wallet/: the wallet and provider wages go to now, the providers, whether the choice is enabled and how a
  change is confirmed ("sms": a code to the registered number; "password": only when SMS codes are off or for a
  test account).
- POST wage-wallet/send-code/: the SMS code (purpose WAGE_WALLET), with the limits of every other code.
- POST wage-wallet/ {"provider", "wallet" ("" or null: the registered phone), "code" or "current_password"}.
While WAGE_WALLET_CHOICE_ENABLED is off, both POSTs answer 403 and nothing changes. A failed SMS never falls back to
the password.

The admin (POST /api/v1/admin/assignments/<id>/payee-wallet/ {"provider", "wallet", "note"}) can change the wallet
frozen on one assignment, when the worker says it cannot receive there and the wage is not declared paid yet. Audited
with the last 4 digits; the business is told. While the choice is off, only the number can change (Jawwal Pay).
"""
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from accounts import wage_wallet
from accounts.models import WalletProvider, WorkerProfile
from accounts.permissions import IsAdminRole, IsWorker
from accounts.test_data import is_test_user
from accounts.utils import normalize_phone
from sms import codes
from sms.models import CodePurpose
from yawmiyati.request_ip import client_ip

DISABLED = "تغيير محفظة استلام الأجر غير متاح الآن."
SENT = "أرسلنا رمزًا إلى رقمك المسجّل."


class _WageWalletThrottle(UserRateThrottle):
    scope = "wage_wallet"


def method(user):
    """How a change is confirmed: "sms", or "password" when codes are off or for a test account (no SMS)."""
    return "sms" if codes.available() and not is_test_user(user) else "password"


def wallet_json(user):
    wallet, provider = wage_wallet.current(user)
    return {"enabled": wage_wallet.enabled(), "provider": provider, "provider_name": wage_wallet.provider_name(provider),
            "wallet": wallet, "uses_registered_phone": wallet == user.phone,
            "providers": [{"value": v, "name": wage_wallet.provider_name(v)} for v in WalletProvider.values],
            "verification": method(user)}


def _bad(field, detail, http=status.HTTP_400_BAD_REQUEST):
    return Response({"error": field, "detail": detail, field: [detail]}, status=http)


def _disabled():
    return Response({"error": "disabled", "detail": DISABLED}, status=status.HTTP_403_FORBIDDEN)


class WageWalletView(APIView):
    permission_classes = [IsWorker]

    def get_throttles(self):
        return [_WageWalletThrottle()] if self.request.method == "POST" else []

    def get(self, request):
        return Response(wallet_json(request.user))

    def post(self, request):
        if not wage_wallet.enabled():
            return _disabled()
        user, data = request.user, request.data
        provider = data.get("provider")
        if provider not in WalletProvider.values:
            return _bad("provider", "اختر جهة المحفظة.")
        raw = str(data.get("wallet") or "").strip()
        try:
            wallet = normalize_phone(raw) if raw else user.phone
        except ValueError as exc:
            return _bad("wallet", str(exc))
        ip = client_ip(request)
        how = method(user)
        if how == "sms":
            try:
                codes.verify(user.phone, CodePurpose.WAGE_WALLET, data.get("code"), user=user, ip=ip)
            except codes.CodeError as exc:
                return Response(exc.body(), status=exc.status)
        elif not user.check_password(str(data.get("current_password") or "")):
            return _bad("current_password", "كلمة المرور الحالية غير صحيحة.")
        with transaction.atomic():
            profile = WorkerProfile.objects.select_for_update().get(user=user)
            before_wallet, before_provider = wage_wallet.current(user)
            profile.wage_wallet = "" if wallet == user.phone else wallet
            profile.wage_wallet_provider = provider
            profile.save(update_fields=["wage_wallet", "wage_wallet_provider"])
            user.worker_profile = profile
            _audit(user, ip, how, before_wallet, before_provider, wallet, provider)
            transaction.on_commit(lambda: _notify(user, wallet, provider), robust=True)
        return Response(wallet_json(user))


class WageWalletSendCodeView(APIView):
    permission_classes = [IsWorker]

    def post(self, request):
        if not wage_wallet.enabled():
            return _disabled()
        user = request.user
        if is_test_user(user):
            return Response(codes.CodeError("test_account").body(), status=status.HTTP_400_BAD_REQUEST)
        if not codes.available():
            return Response(codes.CodeError("disabled").body(), status=status.HTTP_503_SERVICE_UNAVAILABLE)
        try:
            codes.issue(user.phone, CodePurpose.WAGE_WALLET, ip=client_ip(request), user=user)
        except codes.CodeError as exc:
            return Response(exc.body(), status=exc.status)
        return Response({"detail": SENT, "resend_after": int(codes.COOLDOWN.total_seconds()),
                         "expires_in": int(codes.TTL.total_seconds())})


def _audit(user, ip, how, before_wallet, before_provider, wallet, provider):
    """The last 4 digits only, never the whole number."""
    from audit.models import AuditEvent
    AuditEvent.objects.create(
        actor=user, action="wage_wallet_changed", model_name="WorkerProfile", object_id=str(user.pk), ip_address=ip,
        details={"provider_before": before_provider, "wallet_last4_before": wage_wallet.last4(before_wallet),
                 "provider": provider, "wallet_last4": wage_wallet.last4(wallet), "confirmed_by": how})


def _notify(user, wallet, provider):
    from yawmiyati.money import to_arabic_indic
    from notifications.models import Notification, NotificationType
    Notification.objects.create(
        recipient=user, notification_type=NotificationType.WAGE_WALLET_CHANGED,
        title="تغيّرت محفظة استلام أجرك",
        body=(f"أجور فرص العمل التي تقبلها من الآن تُحوَّل إلى {wage_wallet.provider_name(provider)} على الرقم المنتهي "
              f"بـ{to_arabic_indic(wage_wallet.last4(wallet))}. إن لم تغيّرها أنت، تواصل مع دعم وَثْب فورًا."),
        related_model="WorkerProfile", related_id=str(user.pk))


class PayeeWalletError(Exception):
    def __init__(self, field, detail, http=status.HTTP_400_BAD_REQUEST):
        super().__init__(detail)
        self.field, self.detail, self.http = field, detail, http


def change_payee_wallet(admin, pk, provider, raw_wallet, note, ip=None):
    """The wallet frozen on one assignment, changed by the admin (the API below and the admin web panel): returns
    (assignment, wallet, provider) or raises PayeeWalletError. Audited with the last 4 digits; the business is told."""
    from assignments.models import Assignment, AssignmentStatus
    from wages.models import OPEN_ATTEMPT_STATUSES, PaymentAttempt, WageObligation, WageObligationStatus
    if provider not in WalletProvider.values:
        raise PayeeWalletError("provider", "اختر جهة المحفظة.")
    if provider != WalletProvider.JAWWAL_PAY and not wage_wallet.enabled():
        raise PayeeWalletError("provider", "اختيار جهة غير Jawwal Pay غير متاح قبل تحديث التطبيقات.")
    try:
        wallet = normalize_phone(str(raw_wallet or ""))
    except ValueError as exc:
        raise PayeeWalletError("wallet", str(exc))
    note = str(note or "").strip()
    if not note:
        raise PayeeWalletError("note", "اكتب سبب التغيير.")
    with transaction.atomic():
        assignment = (Assignment.objects.select_for_update(of=("self",)).select_related("worker", "job__business")
                      .filter(pk=pk).first())
        if assignment is None:
            raise PayeeWalletError("not_found", "غير موجود.", status.HTTP_404_NOT_FOUND)
        if assignment.status not in (AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE,
                                     AssignmentStatus.COMPLETED):
            raise PayeeWalletError("assignment", "لم يقبل العامل هذه المهمة.", status.HTTP_409_CONFLICT)
        wage = WageObligation.objects.select_for_update().filter(assignment=assignment).first()
        payable = (WageObligationStatus.PENDING, WageObligationStatus.DUE, WageObligationStatus.REJECTED)
        if wage is not None and (wage.status not in payable or PaymentAttempt.objects.filter(
                wage_obligation=wage, status__in=OPEN_ATTEMPT_STATUSES).exists()):
            raise PayeeWalletError("assignment", "أُعلن دفع هذا الأجر، فلا تتغيّر محفظته.", status.HTTP_409_CONFLICT)
        payout = getattr(wage, "reserve_payout", None) if wage is not None else None
        if payout is not None:  # a reserved day: Wathb transfers, to the wallet on the payout
            from reserve.models import PayoutStatus, WagePayout
            payout = WagePayout.objects.select_for_update().get(pk=payout.pk)
            if payout.status == PayoutStatus.SENT:
                raise PayeeWalletError("assignment", "حوّل وَثْب هذا الأجر، فلا تتغيّر محفظته.",
                                       status.HTTP_409_CONFLICT)
        before_wallet, before_provider = wage_wallet.frozen(assignment)
        assignment.payee_wallet, assignment.payee_wallet_provider = wallet, provider
        assignment.save(update_fields=["payee_wallet", "payee_wallet_provider"])
        if payout is not None:
            payout.payee_wallet, payout.payee_provider = wallet, provider
            payout.save(update_fields=["payee_wallet", "payee_provider"])
        from audit.models import AuditEvent
        AuditEvent.objects.create(
            actor=admin, action="payee_wallet_changed_by_admin", model_name="Assignment",
            object_id=str(assignment.pk), ip_address=ip,
            details={"provider_before": before_provider, "wallet_last4_before": wage_wallet.last4(before_wallet),
                     "provider": provider, "wallet_last4": wage_wallet.last4(wallet), "note": note[:300]})
        transaction.on_commit(lambda: _notify_business(assignment, wallet, provider, wathb_pays=payout is not None),
                              robust=True)
    return assignment, wallet, provider


class AdminPayeeWalletView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        data = request.data
        try:
            assignment, wallet, provider = change_payee_wallet(request.user, pk, data.get("provider"),
                                                               data.get("wallet"), data.get("note"),
                                                               ip=client_ip(request))
        except PayeeWalletError as exc:
            if exc.field == "not_found":
                return Response({"detail": exc.detail}, status=exc.http)
            return _bad(exc.field, exc.detail, exc.http)
        return Response({"assignment": str(assignment.pk), "worker_wallet": wallet, "worker_wallet_provider": provider,
                         "worker_wallet_provider_name": wage_wallet.provider_name(provider)})


def _notify_business(assignment, wallet, provider, wathb_pays=False):
    from yawmiyati.money import to_arabic_indic
    from notifications.models import Notification, NotificationType
    Notification.objects.create(
        recipient=assignment.job.business.user, notification_type=NotificationType.PAYEE_WALLET_CHANGED,
        title="تغيّرت محفظة العامل لفرصة عمل",
        body=(f"غيّر مشرف وَثْب محفظة استلام الأجر للعامل في «{assignment.job.title}»: "
              f"{wage_wallet.provider_name(provider)} على الرقم المنتهي بـ{to_arabic_indic(wage_wallet.last4(wallet))}. "
              + ("سيحوّل وَثْب الأجر إليها من رصيدكم المحجوز، ولا شيء مطلوب منكم." if wathb_pays else "حوّل الأجر إليها.")),
        related_model="Assignment", related_id=str(assignment.pk))


class AdminPayableAssignmentsView(APIView):
    """GET /api/v1/admin/workers/<worker profile id>/payable-assignments/ — the worker's accepted assignments whose
    wage is not declared paid yet (no wage, or one still payable, with no transfer under way), newest first, with the
    wallet frozen on each: where the admin changes it the same day (AdminPayeeWalletView, same rules)."""
    permission_classes = [IsAdminRole]

    def get(self, request, pk):
        profile = WorkerProfile.objects.select_related("user").filter(pk=pk).first()
        if profile is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        from placements.client import knows_placements
        return Response(payable_assignments(profile, include_placements=knows_placements(request)))


def payable_assignments(profile, include_placements=True):
    """The worker's accepted assignments whose wage is not declared paid yet, newest first, with the wallet frozen on
    each (the API above and the admin web panel)."""
    from assignments.models import Assignment, AssignmentStatus
    from wages.models import OPEN_ATTEMPT_STATUSES, WageObligationStatus
    payable = (WageObligationStatus.PENDING, WageObligationStatus.DUE, WageObligationStatus.REJECTED)
    rows = (Assignment.objects.filter(worker=profile.user, status__in=(
        AssignmentStatus.ACCEPTED, AssignmentStatus.ACTIVE, AssignmentStatus.COMPLETED))
        .select_related("job__business", "worker", "wage_obligation").order_by("-job__work_date", "-accepted_at"))
    if not include_placements:  # the admin app, until it knows placements (placements.client)
        rows = rows.filter(job__placement_seat__isnull=True)
    out = []
    for a in rows:
        wage = getattr(a, "wage_obligation", None)
        if wage is not None and (wage.status not in payable or wage.payment_attempts.filter(
                status__in=OPEN_ATTEMPT_STATUSES).exists()):
            continue
        wallet, provider = wage_wallet.frozen(a)
        out.append({"assignment": str(a.pk), "job_title": a.job.title, "business": a.job.business.legal_name,
                    "work_date": a.job.work_date.isoformat(), "wage_status": wage.status if wage else None,
                    "worker_wallet": wallet, "worker_wallet_provider": provider,
                    "worker_wallet_provider_name": wage_wallet.provider_name(provider)})
    return out
