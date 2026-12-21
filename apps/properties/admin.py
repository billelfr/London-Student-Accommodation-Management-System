from django.contrib import admin
from django.db import transaction

from apps.accounts.services import log_action
from .models import (
    Accommodation,
    AccommodationFacility,
    AccommodationPhoto,
    AccommodationType,
    Building,
    Facility,
    FacilityBooking,
    Flat,
    Floor,
    Rate,
    Residence,
    SharedFacility,
    StatusHistory,
    Unavailability,
)

PROPERTY_ADMIN_ROLES = ("accommodation_officer", "residence_manager", "manager")


class AuditedPropertyAdmin(admin.ModelAdmin):
    def _may_manage(self, request):
        user = request.user
        return user.is_superuser or bool(
            user.role and user.role.name in PROPERTY_ADMIN_ROLES
        )

    def has_module_permission(self, request):
        return self._may_manage(request)

    def has_view_permission(self, request, obj=None):
        return self._may_manage(request)

    def has_add_permission(self, request):
        return self._may_manage(request)

    def has_change_permission(self, request, obj=None):
        return self._may_manage(request)

    def has_delete_permission(self, request, obj=None):
        return self._may_manage(request)

    @transaction.atomic
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        event = "updated" if change else "created"
        log_action(
            request.user,
            f"property_admin_{obj._meta.model_name}_{event}",
            obj,
        )

    @transaction.atomic
    def delete_model(self, request, obj):
        log_action(
            request.user,
            f"property_admin_{obj._meta.model_name}_deleted",
            obj,
        )
        super().delete_model(request, obj)

    @transaction.atomic
    def delete_queryset(self, request, queryset):
        for obj in queryset:
            log_action(
                request.user,
                f"property_admin_{obj._meta.model_name}_deleted",
                obj,
            )
        super().delete_queryset(request, queryset)


class ReadOnlyPropertyAdmin(AuditedPropertyAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class AccommodationPhotoInline(admin.TabularInline):
    model = AccommodationPhoto
    extra = 0


class AccommodationFacilityInline(admin.TabularInline):
    model = AccommodationFacility
    autocomplete_fields = ("facility",)
    extra = 1


@admin.register(Residence)
class ResidenceAdmin(AuditedPropertyAdmin):
    list_display = ("code", "name", "borough", "postcode", "manager", "is_active")
    list_filter = ("borough", "is_active")
    search_fields = ("code", "name", "postcode")


@admin.register(Building)
class BuildingAdmin(AuditedPropertyAdmin):
    list_display = ("name", "residence")
    list_filter = ("residence",)


@admin.register(Floor)
class FloorAdmin(AuditedPropertyAdmin):
    list_display = ("building", "floor_number")
    list_filter = ("building__residence",)


@admin.register(Flat)
class FlatAdmin(AuditedPropertyAdmin):
    list_display = ("flat_number", "floor")


@admin.register(AccommodationType)
class AccommodationTypeAdmin(AuditedPropertyAdmin):
    list_display = ("name", "capacity", "private_bathroom", "is_accessible", "guarantor_rule")
    list_filter = ("guarantor_rule", "private_bathroom", "is_accessible")


@admin.register(Accommodation)
class AccommodationAdmin(AuditedPropertyAdmin):
    list_display = ("code", "type", "room_number", "status", "is_accessible", "available_from")
    list_filter = ("status", "type", "is_accessible", "floor__building__residence")
    search_fields = ("code", "room_number")
    
    inlines = [AccommodationPhotoInline, AccommodationFacilityInline]

    @transaction.atomic
    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        log_action(
            request.user,
            "property_admin_accommodation_related_updated",
            form.instance,
        )


@admin.register(Facility)
class FacilityAdmin(AuditedPropertyAdmin):
    search_fields = ("name",)


@admin.register(SharedFacility)
class SharedFacilityAdmin(AuditedPropertyAdmin):
    list_display = ("name", "residence", "facility", "is_bookable")
    list_filter = ("residence", "is_bookable")


@admin.register(FacilityBooking)
class FacilityBookingAdmin(AuditedPropertyAdmin):
    list_display = ("shared_facility", "student", "starts_at", "ends_at", "is_cancelled")
    list_filter = ("is_cancelled", "shared_facility__residence")


@admin.register(Rate)
class RateAdmin(AuditedPropertyAdmin):
    list_display = ("residence", "type", "unit", "amount", "valid_from", "valid_to")
    list_filter = ("residence", "type", "unit")


@admin.register(Unavailability)
class UnavailabilityAdmin(AuditedPropertyAdmin):
    list_display = ("accommodation", "start_date", "end_date", "reason")


@admin.register(StatusHistory)
class StatusHistoryAdmin(ReadOnlyPropertyAdmin):
    list_display = ("accommodation", "status", "changed_by", "changed_at")
    list_filter = ("status",)
