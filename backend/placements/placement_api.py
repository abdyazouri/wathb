"""Placements, phase 2 (docs/PLACEMENTS.md, section 8): the API for the apps. 404 for everything while
PLACEMENTS_ENABLED is off (after authentication and permissions, as the phase 1 views).

GET/POST placements/placements/                     the host's placements (business), the visible ones (worker: on the
                                                     programme's list, by list and by id), all (admin); POST: a draft
GET/PATCH placements/placements/<id>/               detail; PATCH a draft (host)
POST     placements/placements/<id>/publish/        host
POST     placements/placements/<id>/cancel/         host, before the start and before any accepted seat
POST     placements/placements/<id>/apply/          worker, once
GET      placements/placements/<id>/applications/   host, admin
POST     placements/placements/<id>/applications/<app>/offer/ | reject/   host, admin
POST     placements/placements/<id>/applications/<app>/withdraw/          worker (pending only)
GET      placements/placements/<id>/seats/          host, admin, the worker (own)
GET      placements/seats/                          worker: own seats; host: seats on its placements
GET      placements/seats/<id>/                     parties and admin, with the days
POST     placements/seats/<id>/accept/ | decline/   worker
GET      placements/seats/<id>/days/                parties and admin

Phase 3 (section 9):
GET      placements/seats/<id>/absences/            parties and admin: absent days with excuses, the unexcused run,
                                                     the threshold, may_request_termination, the requests
POST     placements/absences/<id>/excuse/           worker, once per absent day: {"kind", "note"?}
POST     placements/seats/<id>/withdraw/            worker: {"reason"}
GET/POST placements/seats/<id>/termination-requests/ host (POST, at the threshold), parties and admin (GET)

Phase 4 (section 10):
GET      placements/period-pays/?seat=<id>          worker: own; host: its seats'; admin: all
GET      placements/period-pays/<id>/               parties and admin, with the covered days and their dispute outcome
POST     placements/period-pays/<id>/declare/       host: {"transaction_reference", "payment_date"?}, one transfer for the period
POST     placements/period-pays/<id>/confirm/       worker: {"password"?}, once for every covered day
POST     placements/period-pays/<id>/report/        worker: {"category": PAYMENT_NOT_RECEIVED | WAGE_DISPUTED, "description"?}
POST     placements/period-pays/<id>/settle/        admin: {"action": verify | reject, "review_notes"}, every disputed day

Phase 5 (section 11):
GET/POST placements/period-pays/<id>/extension/     host (POST: {"reason_kind", "requested_until", "note"?}, once, before the
                                                     due date); parties and admin (GET)
GET      placements/extension-requests/             worker: own seats'; host: its; admin: all (?pending=1: the admin's turn)
GET      placements/extension-requests/<id>/
POST     placements/extension-requests/<id>/approve/ | reroute/   admin, a technical request (no refuse)
"""
import datetime

from django.db.models import Q
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import Role
from accounts.permissions import IsAdminRole, IsBusiness, IsVerifiedBusiness, IsWorker
from placements import absence as absence_rules
from placements import days as day_rules
from placements import ending
from placements import extensions
from placements import periods
from placements import placing
from placements.api import PlacementsSwitchMixin
from placements.models import PayExtensionRequest, PeriodPay, Placement, PlacementAbsence, PlacementApplication, PlacementSeat, Speciality
from programmes.models import Programme
from yawmiyati.request_ip import client_ip

NOT_FOUND = {"detail": "غير موجود."}


def _refused(exc):
    body = {"error": exc.code, "detail": exc.detail}
    if exc.field:
        body["fields"] = {exc.field: [exc.detail]}
    return Response(body, status=status.HTTP_400_BAD_REQUEST)


class PlacementWriteSerializer(serializers.Serializer):
    programme = serializers.PrimaryKeyRelatedField(queryset=Programme.objects.all(), required=False)
    title = serializers.CharField(max_length=300)
    description = serializers.CharField(allow_blank=True, required=False, default="")
    speciality = serializers.SlugRelatedField(slug_field="code", queryset=Speciality.objects.filter(active=True),
                                              allow_null=True, required=False)
    category = serializers.CharField(max_length=20, required=False, default="OTHER")
    location_address = serializers.CharField(max_length=500, allow_blank=True, required=False, default="")
    location_city = serializers.CharField(max_length=100, allow_blank=True, required=False, default="")
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    working_weekdays = serializers.ListField(child=serializers.IntegerField(min_value=0, max_value=6), allow_empty=False)
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    daily_wage = serializers.IntegerField(min_value=1)
    seat_count = serializers.IntegerField(min_value=1, max_value=200, required=False, default=1)


def _placement_for(user, pk):
    """The placement as the user may see it, or None: the host its own, the admin any, the worker a visible one or
    one they applied to or hold a seat in."""
    if user.role == Role.BUSINESS:
        return placing.for_host(user.business_profile).filter(pk=pk).first()
    if user.role == Role.ADMIN:
        return Placement.objects.select_related("programme", "business", "speciality").filter(pk=pk).first()
    if user.role == Role.WORKER:
        return (Placement.objects.select_related("programme", "business", "speciality")
                .filter(Q(pk__in=placing.visible_to_worker(user).values("pk")) | Q(applications__worker=user)
                        | Q(seats__worker=user), pk=pk).distinct().first())
    return None


class PlacementListView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if user.role == Role.BUSINESS:
            qs = placing.for_host(user.business_profile)
        elif user.role == Role.WORKER:
            qs = placing.visible_to_worker(user)
        elif user.role == Role.ADMIN:
            qs = Placement.objects.select_related("programme", "business", "speciality")
        else:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        programme = request.query_params.get("programme")
        if programme and programme.isdigit():
            qs = qs.filter(programme_id=programme)
        return Response([placing.placement_json(p, viewer=user) for p in qs.order_by("-created_at")])

    def post(self, request):
        if not IsVerifiedBusiness().has_permission(request, self):
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        ser = PlacementWriteSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        values = dict(ser.validated_data)
        programme = values.pop("programme", None)
        business = request.user.business_profile
        if programme is None:  # the host's current placement programme, if it is in exactly one
            memberships = [m for m in business.programme_memberships.select_related("programme")
                           if m.programme.is_placement and m.covers(datetime.date.today())]
            programme = memberships[0].programme if len(memberships) == 1 else None
        try:
            placement = placing.create_placement(business, programme, values, request.user, ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        return Response(placing.placement_json(placement, viewer=request.user), status=status.HTTP_201_CREATED)


class PlacementDetailView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        placement = _placement_for(request.user, pk)
        if placement is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(placing.placement_json(placement, viewer=request.user))

    def patch(self, request, pk):
        if request.user.role != Role.BUSINESS:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        placement = _placement_for(request.user, pk)
        if placement is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        ser = PlacementWriteSerializer(data=request.data, partial=True)
        ser.is_valid(raise_exception=True)
        values = dict(ser.validated_data)
        values.pop("programme", None)
        try:
            placing.update_placement(placement, values, request.user, ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        placement.refresh_from_db()
        return Response(placing.placement_json(placement, viewer=request.user))


class _HostAction(PlacementsSwitchMixin, APIView):
    permission_classes = [IsBusiness]
    action = None

    def post(self, request, pk):
        placement = _placement_for(request.user, pk)
        if placement is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            if self.action == "publish":
                placing.publish_placement(placement, request.user, ip=client_ip(request))
            else:
                placing.cancel_placement(placement, request.user, reason=str(request.data.get("reason", "")),
                                         ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        placement.refresh_from_db()
        return Response(placing.placement_json(placement, viewer=request.user))


class PlacementPublishView(_HostAction):
    action = "publish"


class PlacementCancelView(_HostAction):
    action = "cancel"


class PlacementApplyView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request, pk):
        placement = placing.visible_to_worker(request.user).filter(pk=pk).first()
        if placement is None:
            return Response({"detail": "فرصة العمل غير موجودة أو غير متاحة."}, status=status.HTTP_404_NOT_FOUND)
        try:
            application = placing.apply(placement, request.user, cover_note=str(request.data.get("cover_note", "")),
                                        ip=client_ip(request))
        except placing.PlacementError as exc:
            code = status.HTTP_409_CONFLICT if exc.code == "already_applied" else status.HTTP_400_BAD_REQUEST
            return Response({"error": exc.code, "detail": exc.detail}, status=code)
        return Response(placing.application_json(application), status=status.HTTP_201_CREATED)


class PlacementApplicationsView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        if request.user.role not in (Role.BUSINESS, Role.ADMIN):
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        placement = _placement_for(request.user, pk)
        if placement is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        from moderation.blocking import exclude_blocked_applicants
        rows = exclude_blocked_applicants(placement.applications.select_related("worker__worker_profile"),
                                          placement.business.user)
        return Response([placing.application_json(a) for a in rows.order_by("applied_at")])


class ApplicationActionView(PlacementsSwitchMixin, APIView):
    """offer and reject: the host (or the admin); withdraw: the worker."""
    permission_classes = [IsAuthenticated]
    action = None

    def post(self, request, pk, app_id):
        user = request.user
        if self.action in ("offer", "reject") and user.role not in (Role.BUSINESS, Role.ADMIN):
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        if self.action == "withdraw" and user.role != Role.WORKER:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        placement = _placement_for(user, pk)
        application = (PlacementApplication.objects.select_related("worker__worker_profile", "placement__business")
                       .filter(pk=app_id, placement=placement).first()) if placement else None
        if application is None or (self.action == "withdraw" and application.worker_id != user.pk):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            if self.action == "offer":
                placing.offer(application, user, ip=client_ip(request))
            elif self.action == "reject":
                placing.reject(application, user, ip=client_ip(request))
            else:
                placing.withdraw(application, user, ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        application.refresh_from_db()
        return Response(placing.application_json(application))


class PlacementSeatsView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        placement = _placement_for(request.user, pk)
        if placement is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        rows = placement.seats.select_related("worker__worker_profile", "placement")
        if request.user.role == Role.WORKER:
            rows = rows.filter(worker=request.user)
        elif request.user.role not in (Role.BUSINESS, Role.ADMIN):
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response([placing.seat_json(s) for s in rows])


def _seat_for(user, pk):
    qs = PlacementSeat.objects.select_related("placement__programme", "placement__business", "worker__worker_profile",
                                              "application")
    if user.role == Role.WORKER:
        return qs.filter(pk=pk, worker=user).first()
    if user.role == Role.BUSINESS:
        return qs.filter(pk=pk, placement__business__user=user).first()
    if user.role == Role.ADMIN:
        return qs.filter(pk=pk).first()
    return None


class SeatListView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        qs = PlacementSeat.objects.select_related("placement", "worker__worker_profile")
        if user.role == Role.WORKER:
            qs = qs.filter(worker=user)
        elif user.role == Role.BUSINESS:
            qs = qs.filter(placement__business__user=user)
        elif user.role != Role.ADMIN:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response([placing.seat_json(s) for s in qs.order_by("-offered_at")])


class SeatDetailView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(placing.seat_json(seat, with_days=True))


class SeatDaysView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        today = datetime.date.today()
        return Response({"seat_id": seat.pk, "status": seat.status, "days": day_rules.seat_days(seat),
                         "next_working_day": (day_rules.next_working_day(seat.placement, today).isoformat()
                                              if day_rules.next_working_day(seat.placement, today) else None),
                         "labels": day_rules.DAY_LABELS})


class SeatAcceptView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            placing.accept(seat, request.user, ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        seat.refresh_from_db()
        return Response(placing.seat_json(seat, with_days=True))


class SeatDeclineView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            application = placing.decline(seat, request.user, ip=client_ip(request))
        except placing.PlacementError as exc:
            return _refused(exc)
        return Response(placing.application_json(application))


# ── phase 3: absences, excuses, termination requests, withdrawal ─────────────────

def _refused_rule(exc):
    body = {"error": exc.code, "detail": exc.detail}
    if exc.field:
        body["fields"] = {exc.field: [exc.detail]}
    return Response(body, status=status.HTTP_400_BAD_REQUEST)


class SeatAbsencesView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(ending.seat_absences_json(seat))


class AbsenceExcuseView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request, pk):
        absence = PlacementAbsence.objects.select_related("seat").filter(pk=pk, seat__worker=request.user).first()
        if absence is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            absence_rules.excuse(absence, request.user, str(request.data.get("kind", "")), str(request.data.get("note", "")),
                                 ip=client_ip(request))
        except absence_rules.AbsenceError as exc:
            return _refused_rule(exc)
        absence.refresh_from_db()
        return Response(absence_rules.absence_json(absence))


class SeatWithdrawView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            ending.withdraw_seat(seat, request.user, str(request.data.get("reason", "")), ip=client_ip(request))
        except ending.EndingError as exc:
            return _refused_rule(exc)
        seat.refresh_from_db()
        return Response(placing.seat_json(seat, with_days=True))


class SeatTerminationRequestsView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response([ending.request_json(r) for r in seat.termination_requests.select_related("seat__placement")])

    def post(self, request, pk):
        if request.user.role != Role.BUSINESS:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        seat = _seat_for(request.user, pk)
        if seat is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            req = ending.request_termination(seat, request.user, reason=str(request.data.get("reason", "")), ip=client_ip(request))
        except ending.EndingError as exc:
            return _refused_rule(exc)
        return Response(ending.request_json(req), status=status.HTTP_201_CREATED)


# ── phase 4: paying by period ────────────────────────────────────────────────────

def _period_pays_for(user):
    qs = PeriodPay.objects.select_related("seat__placement__programme", "seat__placement__business", "seat__worker")
    if user.role == Role.WORKER:
        return qs.filter(seat__worker=user)
    if user.role == Role.BUSINESS:
        return qs.filter(seat__placement__business__user=user)
    if user.role == Role.ADMIN:
        return qs
    return qs.none()


class PeriodPayListView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _period_pays_for(request.user)
        seat = request.query_params.get("seat")
        if seat and seat.isdigit():
            qs = qs.filter(seat_id=seat)
        for pp in qs:
            periods.refresh_status(pp)
        return Response([periods.period_pay_json(pp, viewer=request.user) for pp in qs])


class PeriodPayDetailView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pp = _period_pays_for(request.user).filter(pk=pk).first()
        if pp is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        periods.refresh_status(pp)
        pp.refresh_from_db()
        return Response(periods.period_pay_json(pp, with_days=True, viewer=request.user))


class _PeriodPayAction(PlacementsSwitchMixin, APIView):
    role = None

    def post(self, request, pk):
        if request.user.role != self.role:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        pp = _period_pays_for(request.user).filter(pk=pk).first()
        if pp is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            self.act(request, pp)
        except periods.PeriodError as exc:
            return _refused_rule(exc)
        pp.refresh_from_db()
        return Response(periods.period_pay_json(pp, with_days=True, viewer=request.user))


class PeriodPayDeclareView(_PeriodPayAction):
    permission_classes = [IsBusiness]
    role = Role.BUSINESS

    def act(self, request, pp):
        from wages.serializers import PaymentDeclarationCreateSerializer
        ser = PaymentDeclarationCreateSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        periods.declare(pp, request.user, ser.validated_data["transaction_reference"],
                        payment_date=ser.validated_data.get("payment_date"), ip=client_ip(request))


class PeriodPayConfirmView(_PeriodPayAction):
    """As wages.views.AcknowledgePaymentView: the app confirms the worker first (device), or the password comes here."""
    permission_classes = [IsWorker]
    role = Role.WORKER

    def get_throttles(self):
        from wages.views import _AcknowledgePasswordThrottle
        return [_AcknowledgePasswordThrottle()] if "password" in self.request.data else []

    def post(self, request, pk):
        password = request.data.get("password")
        if password is not None and not request.user.check_password(password):
            return Response({"detail": "كلمة المرور غير صحيحة."}, status=status.HTTP_403_FORBIDDEN)
        return super().post(request, pk)

    def act(self, request, pp):
        periods.confirm(pp, request.user, ip=client_ip(request),
                        confirmed_with="password" if request.data.get("password") is not None else "device")


class PeriodPayReportView(_PeriodPayAction):
    permission_classes = [IsWorker]
    role = Role.WORKER

    def act(self, request, pp):
        periods.report(pp, request.user, category=str(request.data.get("category", "PAYMENT_NOT_RECEIVED")),
                       description=str(request.data.get("description", "")), ip=client_ip(request))


class PeriodPaySettleView(_PeriodPayAction):
    permission_classes = [IsAdminRole]
    role = Role.ADMIN

    def act(self, request, pp):
        periods.settle(pp, request.user, str(request.data.get("action", "")), str(request.data.get("review_notes", "")),
                       ip=client_ip(request))


# ── phase 5: extensions of the pay due date ──────────────────────────────────────

def _extension_requests_for(user):
    qs = PayExtensionRequest.objects.select_related("period_pay__seat__placement__programme", "period_pay__seat__placement__business",
                                                    "period_pay__seat__worker")
    if user.role == Role.WORKER:
        return qs.filter(period_pay__seat__worker=user)
    if user.role == Role.BUSINESS:
        return qs.filter(period_pay__seat__placement__business__user=user)
    if user.role == Role.ADMIN:
        return qs
    return qs.none()


class PeriodPayExtensionView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        pp = _period_pays_for(request.user).filter(pk=pk).first()
        if pp is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        req = PayExtensionRequest.objects.filter(period_pay=pp).first()
        return Response(extensions.request_json(req) if req else None)

    def post(self, request, pk):
        if request.user.role != Role.BUSINESS:
            return Response({"detail": "ليس لديك صلاحية للقيام بهذا الإجراء."}, status=status.HTTP_403_FORBIDDEN)
        pp = _period_pays_for(request.user).filter(pk=pk).first()
        if pp is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        until = serializers.DateField(required=False, allow_null=True).run_validation(request.data.get("requested_until")) \
            if request.data.get("requested_until") not in (None, "") else None
        try:
            req = extensions.request_extension(pp, request.user, str(request.data.get("reason_kind", "")), until,
                                               note=str(request.data.get("note", "")), ip=client_ip(request))
        except extensions.ExtensionError as exc:
            return _refused_rule(exc)
        return Response(extensions.request_json(req), status=status.HTTP_201_CREATED)


class ExtensionRequestListView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = _extension_requests_for(request.user)
        if request.query_params.get("pending") and request.user.role == Role.ADMIN:
            qs = [r for r in qs if r.status == "PENDING" and r.decider == "WATHB"]
        return Response([extensions.request_json(r) for r in qs])


class ExtensionRequestDetailView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        req = _extension_requests_for(request.user).filter(pk=pk).first()
        if req is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        return Response(extensions.request_json(req))


class ExtensionAdminDecisionView(PlacementsSwitchMixin, APIView):
    """The Wathb admin: approve, or reroute to the institution. There is no refuse."""
    permission_classes = [IsAdminRole]
    approve = True

    def post(self, request, pk):
        req = _extension_requests_for(request.user).filter(pk=pk).first()
        if req is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            extensions.admin_decide(req, request.user, self.approve, note=str(request.data.get("note", "")), ip=client_ip(request))
        except extensions.ExtensionError as exc:
            return _refused_rule(exc)
        req.refresh_from_db()
        return Response(extensions.request_json(req))
