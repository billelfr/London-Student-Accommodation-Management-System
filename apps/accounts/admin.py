from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.db import transaction

from .services import log_action
from .models import Role, User

MANAGER_ROLE = "manager"


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)

    def _may_manage_roles(self, request):
        user = request.user
        return user.is_superuser or bool(
            user.role and user.role.name == MANAGER_ROLE
        )

    def has_module_permission(self, request):
        return self._may_manage_roles(request)

    def has_view_permission(self, request, obj=None):
        return self._may_manage_roles(request)

    def has_add_permission(self, request):
        return self._may_manage_roles(request)

    def has_change_permission(self, request, obj=None):
        return self._may_manage_roles(request)

    def has_delete_permission(self, request, obj=None):
        return self._may_manage_roles(request)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        log_action(
            request.user,
            "role_updated" if change else "role_created",
            obj,
        )

    @transaction.atomic
    def delete_model(self, request, obj):
        log_action(request.user, "role_deleted", obj)
        super().delete_model(request, obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        for obj in queryset:
            log_action(request.user, "role_deleted", obj)
        super().delete_queryset(request, queryset)


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    model = User
    list_display = ("email", "first_name", "last_name", "role", "is_active")
    list_filter = ("is_active", "is_staff", "role")
    search_fields = ("email", "first_name", "last_name")
    ordering = ("email",)
    fieldsets = (
        (None, {"fields": ("email", "password", "role", "phone")}),
        ("Personal info", {"fields": ("first_name", "last_name")}),
        (
            "Permissions",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "password1", "password2", "role", "phone")}),
    )

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        log_action(
            request.user,
            "account_updated" if change else "account_created",
            obj,
        )

    def _may_administer_users(self, request):
        return request.user.is_superuser

    def has_module_permission(self, request):
        return self._may_administer_users(request)

    def has_view_permission(self, request, obj=None):
        return self._may_administer_users(request)

    def has_add_permission(self, request):
        return self._may_administer_users(request)

    def has_change_permission(self, request, obj=None):
        return self._may_administer_users(request)

    def has_delete_permission(self, request, obj=None):
        # Deactivation keeps application, booking, and audit history intact.
        return False
