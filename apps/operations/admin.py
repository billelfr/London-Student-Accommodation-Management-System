from django.contrib import admin
from django.db import transaction

from apps.accounts.services import log_action

from .models import (
    AuditLog,
    Complaint,
    ComplaintType,
    IncidentCategory,
    MaintenanceRequest,
    WorkOrder,
)

MAINTENANCE_ADMIN_ROLES = ("maintenance", "residence_manager", "manager")
COMPLAINT_ADMIN_ROLES = ("residence_manager", "manager")


class AuditedOperationsAdmin(admin.ModelAdmin):
    allowed_roles = ()

    def _may_access(self, request):
        user = request.user
        return user.is_superuser or bool(
            user.role and user.role.name in self.allowed_roles
        )

    def has_module_permission(self, request):
        return self._may_access(request)

    def has_view_permission(self, request, obj=None):
        return self._may_access(request)

    def has_add_permission(self, request):
        return self._may_access(request)

    def has_change_permission(self, request, obj=None):
        return self._may_access(request)

    def has_delete_permission(self, request, obj=None):
        return self._may_access(request)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        event = "updated" if change else "created"
        log_action(
            request.user,
            f"operations_admin_{obj._meta.model_name}_{event}",
            obj,
        )

    @transaction.atomic
    def delete_model(self, request, obj):
        log_action(
            request.user,
            f"operations_admin_{obj._meta.model_name}_deleted",
            obj,
        )
        super().delete_model(request, obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        for obj in queryset:
            log_action(
                request.user,
                f"operations_admin_{obj._meta.model_name}_deleted",
                obj,
            )
        super().delete_queryset(request, queryset)


class ReadOnlyOperationsAdmin(AuditedOperationsAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class WorkOrderInline(admin.TabularInline):
    model = WorkOrder
    extra = 0
    can_delete = False
    readonly_fields = tuple(field.name for field in WorkOrder._meta.fields)


@admin.register(IncidentCategory)
class IncidentCategoryAdmin(AuditedOperationsAdmin):
    allowed_roles = MAINTENANCE_ADMIN_ROLES
    list_display = ("name", "target_hours")
    search_fields = ("name",)


@admin.register(MaintenanceRequest)
class MaintenanceRequestAdmin(ReadOnlyOperationsAdmin):
    allowed_roles = MAINTENANCE_ADMIN_ROLES
    list_display = (
        "request_number",
        "student",
        "residence",
        "category",
        "urgency",
        "status",
        "created_at",
        "resolved_at",
    )
    list_filter = ("status", "urgency", "residence", "category")
    search_fields = (
        "request_number",
        "description",
        "student__user__email",
        "accommodation__code",
    )
    date_hierarchy = "created_at"
    inlines = (WorkOrderInline,)


@admin.register(ComplaintType)
class ComplaintTypeAdmin(AuditedOperationsAdmin):
    allowed_roles = COMPLAINT_ADMIN_ROLES
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Complaint)
class ComplaintAdmin(ReadOnlyOperationsAdmin):
    allowed_roles = COMPLAINT_ADMIN_ROLES
    list_display = (
        "pk",
        "student",
        "residence",
        "type",
        "status",
        "handled_by",
        "created_at",
        "resolved_at",
    )
    list_filter = ("status", "residence", "type")
    search_fields = ("description", "student__user__email")
    date_hierarchy = "created_at"


@admin.register(AuditLog)
class AuditLogAdmin(ReadOnlyOperationsAdmin):
    allowed_roles = ("manager",)
    list_display = ("created_at", "user", "action", "entity", "entity_id")
    list_filter = ("action", "entity", "created_at")
    search_fields = ("user__email", "action", "entity")
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    readonly_fields = (
        "user",
        "action",
        "entity",
        "entity_id",
        "details",
        "created_at",
    )
