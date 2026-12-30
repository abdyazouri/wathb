"""The worker's own qualification (docs/PLACEMENTS.md, section 7), under /api/v1/workers/qualification/, and the list
of specialities. Every view answers 404 while PLACEMENTS_ENABLED is off, so an app that does not know placements never
sees them.

GET    workers/qualification/            the record (created empty on first read), consents, trust levels, texts
PATCH  workers/qualification/            education_level, speciality, graduation_year, years_experience, syndicate_name,
                                         syndicate_number, reference_name, reference_phone
POST   workers/qualification/consents/   {"kind": DOCUMENT_UPLOAD | CANDIDATE_VISIBILITY, "given": true | false}
POST   workers/qualification/document/   multipart "file" (JPEG, PNG or PDF), only while QUALIFICATION_DOCUMENTS_ENABLED
GET    workers/qualification/document/   the worker's own file
DELETE workers/qualification/document/
GET    placements/specialities/          the active specialities (any signed-in user)
"""
from django.conf import settings
from django.http import FileResponse, Http404
from rest_framework import serializers, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsWorker
from placements import consent as consent_texts
from placements import services
from placements.models import ConsentKind, EducationLevel, Speciality, WorkerQualification
from programmes.services import audit
from yawmiyati.request_ip import client_ip

EDITABLE = ("education_level", "speciality", "graduation_year", "years_experience", "syndicate_name",
            "syndicate_number", "reference_name", "reference_phone")


class PlacementsSwitchMixin:
    """404 for everything while the setting is off: the endpoint does not exist yet. Authentication and permissions
    run first, so a token the API refuses (an observer's, another role's) keeps its 403, as the evidence switch does."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not services.enabled():
            raise Http404


class QualificationSerializer(serializers.ModelSerializer):
    speciality = serializers.SlugRelatedField(slug_field="code", queryset=Speciality.objects.filter(active=True),
                                              allow_null=True, required=False)
    reference_phone = serializers.CharField(allow_blank=True, required=False, max_length=30)

    class Meta:
        model = WorkerQualification
        fields = EDITABLE

    def validate_reference_phone(self, value):
        try:
            return services.tidy_reference_phone(value)
        except ValueError:
            raise serializers.ValidationError("رقم هاتف المرجع ليس رقم جوال فلسطينيًا.")

    def validate(self, data):
        for key in ("syndicate_name", "syndicate_number", "reference_name"):
            if key in data:
                data[key] = (data[key] or "").strip()
        return data


def qualification_json(qualification, request=None):
    linked = services.reference_business(qualification)
    data = {
        "education_level": qualification.education_level,
        "education_level_display": qualification.get_education_level_display(),
        "speciality": qualification.speciality.code if qualification.speciality else None,
        "speciality_display": qualification.speciality.name_ar if qualification.speciality else "",
        "graduation_year": qualification.graduation_year, "years_experience": qualification.years_experience,
        "syndicate_name": qualification.syndicate_name, "syndicate_number": qualification.syndicate_number,
        "reference_name": qualification.reference_name, "reference_phone": qualification.reference_phone,
        "reference_business": {"name": linked.legal_name} if linked else None,
        "documents_enabled": services.documents_enabled(),
        "document": {"name": qualification.document_name, "content_type": qualification.document_content_type,
                     "size": qualification.document_size,
                     "uploaded_at": qualification.document_uploaded_at.isoformat()
                     if qualification.document_uploaded_at else None} if qualification.document else None,
        "consents": {kind: _consent_json(qualification.worker, kind) for kind in ConsentKind.values},
        "trust": services.trust(qualification),
        "lists": {"education_level": [{"value": v, "label": label} for v, label in EducationLevel.choices],
                  "speciality": services.speciality_options()},
    }
    return data


def _consent_json(worker, kind):
    latest = services.consent_state(worker, kind)
    version, text = consent_texts.TEXTS[kind]
    return {"given": bool(latest and latest.given), "recorded_at": latest.recorded_at.isoformat() if latest else None,
            "text_version": version, "text": text}


class QualificationView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def get(self, request):
        return Response(qualification_json(services.get_or_create(request.user), request))

    def patch(self, request):
        qualification = services.get_or_create(request.user)
        before = {f: getattr(qualification, f + "_id" if f == "speciality" else f) for f in EDITABLE}
        serializer = QualificationSerializer(qualification, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        after = {f: getattr(qualification, f + "_id" if f == "speciality" else f) for f in EDITABLE}
        changed = sorted(f for f in EDITABLE if before[f] != after[f])
        if changed:
            audit(request.user, "qualification_updated", "WorkerQualification", qualification.pk,
                  ip=client_ip(request), fields=changed)  # the values stay out of the log
        return Response(qualification_json(qualification, request))

    put = patch


class QualificationConsentView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request):
        kind = request.data.get("kind")
        given = request.data.get("given")
        if kind not in ConsentKind.values or not isinstance(given, bool):
            return Response({"detail": "kind: DOCUMENT_UPLOAD أو CANDIDATE_VISIBILITY، وgiven: true أو false."},
                            status=status.HTTP_400_BAD_REQUEST)
        qualification = services.get_or_create(request.user)
        services.record_consent(request.user, kind, given, ip=client_ip(request))
        if kind == ConsentKind.DOCUMENT_UPLOAD and not given and qualification.document:
            services.remove_document(qualification, actor=request.user, ip=client_ip(request))
        return Response(qualification_json(qualification, request))


class QualificationDocumentView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsWorker]

    def post(self, request):
        qualification = services.get_or_create(request.user)
        try:
            services.store_document(qualification, request.FILES.get("file"), ip=client_ip(request))
        except services.DocumentRefused as exc:
            code = status.HTTP_410_GONE if exc.code == "disabled" else status.HTTP_400_BAD_REQUEST
            return Response({"error": exc.code, "detail": exc.detail}, status=code)
        return Response(qualification_json(qualification, request), status=status.HTTP_201_CREATED)

    def get(self, request):
        qualification = services.worker_qualification_for(request.user)
        if qualification is None or not qualification.document:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        audit(request.user, "qualification_document_viewed", "WorkerQualification", qualification.pk,
              ip=client_ip(request), viewer="worker")
        return FileResponse(qualification.document.open("rb"), content_type=qualification.document_content_type)

    def delete(self, request):
        qualification = services.worker_qualification_for(request.user)
        if qualification is not None:
            services.remove_document(qualification, actor=request.user, ip=client_ip(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SpecialityListView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response([{"code": s.code, "name_ar": s.name_ar, "name_en": s.name_en}
                         for s in Speciality.objects.filter(active=True)])
