from django.contrib import admin

from .models import (
    Complaint,
    ComplaintType,
    IncidentCategory,
    MaintenanceRequest,
    WorkOrder,
)


class WorkOrderInline(admin.TabularInline):
    model = WorkOrder
    extra = 0


@admin.register(IncidentCategory)
class IncidentCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "target_hours")
    search_fields = ("name",)


@admin.register(MaintenanceRequest)
class MaintenanceRequestAdmin(admin.ModelAdmin):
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
class ComplaintTypeAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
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
