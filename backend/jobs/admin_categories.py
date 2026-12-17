"""Admin: the sectors (/api/v1/admin/categories/). Every add, edit, stop, reactivation and deletion is in the audit log.
- GET: every category, in order, with what uses it;
- POST {"name_ar", "name_en", "keywords"?, "sort_order"?}: a new active category; its code is generated, never edited;
- PATCH <id>/ {"name_ar"?, "name_en"?, "keywords"?, "sort_order"?, "active"?}: edit, stop (left out of every new
  choice; old records keep showing it) or reactivate;
- DELETE <id>/: only while nothing uses it (409 with what uses it: stop it instead). OTHER is never stopped or deleted.
"""
from django.db import transaction
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from jobs import categories
from jobs.models import Category

USAGE_AR = {"jobs": "فرص عمل", "businesses": "منشآت", "programmes": "برامج", "donations": "تبرعات",
            "fund_entries": "قيود الصندوق"}


def category_json(c):
    usage = categories.usage(c.code)
    return {"id": c.pk, "code": c.code, "name_ar": c.name_ar, "name_en": c.name_en, "keywords": c.keywords,
            "sort_order": c.sort_order, "active": c.active, "usage": usage,
            "usage_display": "، ".join(f"{n} {USAGE_AR[k]}" for k, n in usage.items()),
            "can_delete": not usage and c.code != categories.OTHER, "can_stop": c.code != categories.OTHER}


def _audit(request, action, c, **details):
    from programmes.services import audit
    audit(request.user, action, "Category", c.pk, code=c.code, **details)


def _clean(data, partial, instance=None):
    """(fields, error)."""
    fields = {}
    for key in ("name_ar", "name_en"):
        if key in data or not partial:
            value = str(data.get(key) or "").strip()
            if not value or len(value) > 60:
                return None, "اكتب الاسم بالعربية والإنجليزية (حتى ٦٠ حرفًا)."
            clash = Category.objects.filter(**{f"{key}__iexact": value})
            if instance is not None:
                clash = clash.exclude(pk=instance.pk)
            if clash.exists():
                return None, f"يوجد قطاع بالاسم «{value}»."
            fields[key] = value
    if "keywords" in data:
        fields["keywords"] = str(data.get("keywords") or "").strip()[:300]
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


class CategoriesView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response([category_json(c) for c in Category.objects.all()])

    @transaction.atomic
    def post(self, request):
        fields, error = _clean(request.data, partial=False)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
        fields.pop("active", None)
        if "sort_order" not in fields:
            last = Category.objects.order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
            fields["sort_order"] = last + 10
        c = Category.objects.create(code=categories.generate_code(fields["name_en"], fields["name_ar"]), **fields)
        _audit(request, "category_added", c, name_ar=c.name_ar, name_en=c.name_en)
        return Response(category_json(c), status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    permission_classes = [IsAdminRole]

    @transaction.atomic
    def patch(self, request, pk):
        c = Category.objects.select_for_update().filter(pk=pk).first()
        if c is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        fields, error = _clean(request.data, partial=True, instance=c)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
        if fields.get("active") is False and c.code == categories.OTHER:
            return Response({"detail": "«أخرى» هي القطاع الاحتياطي، فلا تُوقَف."}, status=status.HTTP_400_BAD_REQUEST)
        before = {k: getattr(c, k) for k in fields}
        changed = {k: v for k, v in fields.items() if before[k] != v}
        for k, v in changed.items():
            setattr(c, k, v)
        if changed:
            c.save(update_fields=list(changed))
            if "active" in changed:
                _audit(request, "category_reactivated" if c.active else "category_stopped", c)
            edits = {k: {"from": before[k], "to": v} for k, v in changed.items() if k != "active"}
            if edits:
                _audit(request, "category_edited", c, changes=edits)
        return Response(category_json(c))

    @transaction.atomic
    def delete(self, request, pk):
        c = Category.objects.select_for_update().filter(pk=pk).first()
        if c is None:
            return Response({"detail": "غير موجود."}, status=status.HTTP_404_NOT_FOUND)
        if c.code == categories.OTHER:
            return Response({"detail": "«أخرى» هي القطاع الاحتياطي، فلا تُحذف."}, status=status.HTTP_400_BAD_REQUEST)
        usage = categories.usage(c.code)
        if usage:
            return Response({"error": "in_use", "usage": usage,
                             "detail": f"لا يُحذف قطاع مستعمل ({category_json(c)['usage_display']}). أوقفه بدلًا من ذلك."},
                            status=status.HTTP_409_CONFLICT)
        _audit(request, "category_deleted", c, name_ar=c.name_ar, name_en=c.name_en)
        c.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
