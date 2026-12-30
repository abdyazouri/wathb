"""Admin: the specialities (/api/v1/admin/specialities/), as the sectors (jobs.admin_categories). 404 while
PLACEMENTS_ENABLED is off.
- GET: every speciality, in order;
- POST {"name_ar", "name_en", "category"?, "sort_order"?}: a new active speciality; its code is generated, never edited;
- PATCH <id>/ {"name_ar"?, "name_en"?, "category"?, "sort_order"?, "active"?}: edit, stop or reactivate.
No deletion: a stopped speciality is left out of every new choice and old records keep showing it."""
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from jobs import categories
from placements.api import PlacementsSwitchMixin
from placements.models import Speciality
from programmes.services import audit


def speciality_json(s):
    return {"id": s.pk, "code": s.code, "name_ar": s.name_ar, "name_en": s.name_en, "category": s.category,
            "sort_order": s.sort_order, "active": s.active, "in_use": s.qualifications.exists()}


def _clean(data, partial, instance=None):
    fields = {}
    for key in ("name_ar", "name_en"):
        if key in data or not partial:
            value = str(data.get(key) or "").strip()
            if not value or len(value) > 60:
                return None, "اكتب الاسم بالعربية والإنجليزية (حتى ٦٠ حرفًا)."
            clash = Speciality.objects.filter(**{f"{key}__iexact": value})
            if instance is not None:
                clash = clash.exclude(pk=instance.pk)
            if clash.exists():
                return None, f"يوجد تخصص بالاسم «{value}»."
            fields[key] = value
    if "category" in data:
        category = str(data.get("category") or "").strip()
        if category and not categories.exists(category):
            return None, "فئة غير معروفة."
        fields["category"] = category
    if "sort_order" in data:
        order = data.get("sort_order")
        if not isinstance(order, int) or isinstance(order, bool) or not 0 <= order <= 100000:
            return None, "الترتيب عدد من ٠ فأكثر."
        fields["sort_order"] = order
    if "active" in data:
        if not isinstance(data.get("active"), bool):
            return None, "active: true أو false."
        fields["active"] = data["active"]
    return fields, None


def _generate_code(name_en):
    import re
    base = re.sub(r"[^A-Z0-9]+", "_", (name_en or "").upper()).strip("_")[:16] or "SPECIALITY"
    code, n = base, 2
    while Speciality.objects.filter(code=code).exists():
        code = f"{base[:16]}_{n}"
        n += 1
    return code


class SpecialitiesView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response([speciality_json(s) for s in Speciality.objects.all()])

    @transaction.atomic
    def post(self, request):
        fields, error = _clean(request.data, partial=False)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
        fields.pop("active", None)
        if "sort_order" not in fields:
            last = Speciality.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
            fields["sort_order"] = last + 10
        s = Speciality.objects.create(code=_generate_code(fields["name_en"]), **fields)
        audit(request.user, "speciality_added", "Speciality", s.pk, code=s.code, name_ar=s.name_ar, name_en=s.name_en)
        return Response(speciality_json(s), status=status.HTTP_201_CREATED)


class SpecialityDetailView(PlacementsSwitchMixin, APIView):
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def patch(self, request, pk):
        s = Speciality.objects.select_for_update().filter(pk=pk).first()
        if s is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        fields, error = _clean(request.data, partial=True, instance=s)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
        before = {k: getattr(s, k) for k in fields}
        changed = {k: v for k, v in fields.items() if before[k] != v}
        for k, v in changed.items():
            setattr(s, k, v)
        if changed:
            s.save(update_fields=list(changed))
            if "active" in changed:
                audit(request.user, "speciality_reactivated" if s.active else "speciality_stopped", "Speciality", s.pk,
                      code=s.code)
            edits = {k: {"from": before[k], "to": v} for k, v in changed.items() if k != "active"}
            if edits:
                audit(request.user, "speciality_edited", "Speciality", s.pk, code=s.code, changes=edits)
        return Response(speciality_json(s))
