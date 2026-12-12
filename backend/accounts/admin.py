from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from accounts.models import User, WorkerProfile, BusinessProfile
from yawmiyati.request_ip import client_ip


@admin.action(description="إعادة تعيين كلمة المرور (كلمة مؤقتة تُعرض مرة واحدة، ويُطلب تغييرها)")
def reset_password(modeladmin, request, queryset):
    """Same path as the admin app: temporary password, sessions ended, change forced, audited."""
    from accounts.passwords import RESETTABLE_ROLES, reset_password_by_admin
    parts = []
    for user in queryset:
        if user.role not in RESETTABLE_ROLES or not user.is_active:
            continue
        password = reset_password_by_admin(request.user, user, ip_address=client_ip(request))
        parts.append(f"#{user.pk}: {password}")
    if not parts:
        modeladmin.message_user(request, "لا يمكن إعادة التعيين إلا لحسابات العمال والمنشآت النشطة.",
                                level=messages.ERROR)
        return
    modeladmin.message_user(
        request,
        "كلمات مرور مؤقتة — أعطها لأصحابها بعد التأكد من هويتهم، وسيُطلب منهم تغييرها: " + " | ".join(parts),
        level=messages.WARNING,
    )


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    actions = [reset_password]
    list_display = ["phone", "email", "role", "is_verified", "is_active", "date_joined"]
    list_filter = ["role", "is_verified", "is_active"]
    search_fields = ["phone", "email"]
    ordering = ["-date_joined"]
    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        ("Info", {"fields": ("email", "role", "is_verified")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
    )
    add_fieldsets = (
        (None, {"fields": ("phone", "password1", "password2", "role")}),
    )
    filter_horizontal = ("groups", "user_permissions")


@admin.register(WorkerProfile)
class WorkerProfileAdmin(admin.ModelAdmin):
    list_display = ["full_name", "user", "location_city", "is_available"]
    search_fields = ["full_name", "user__phone"]


@admin.register(BusinessProfile)
class BusinessProfileAdmin(admin.ModelAdmin):
    list_display = ["legal_name", "user", "verification_status", "location_city"]
    list_filter = ["verification_status"]
    search_fields = ["legal_name", "user__phone"]
