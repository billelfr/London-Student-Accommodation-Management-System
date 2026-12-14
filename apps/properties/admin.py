from django.contrib import admin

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


class AccommodationPhotoInline(admin.TabularInline):
    model = AccommodationPhoto
    extra = 0


class AccommodationFacilityInline(admin.TabularInline):
    model = AccommodationFacility
    autocomplete_fields = ("facility",)
    extra = 1


@admin.register(Residence)
class ResidenceAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "borough", "postcode", "manager", "is_active")
    list_filter = ("borough", "is_active")
    search_fields = ("code", "name", "postcode")


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("name", "residence")
    list_filter = ("residence",)


@admin.register(Floor)
class FloorAdmin(admin.ModelAdmin):
    list_display = ("building", "floor_number")
    list_filter = ("building__residence",)


@admin.register(Flat)
class FlatAdmin(admin.ModelAdmin):
    list_display = ("flat_number", "floor")


@admin.register(AccommodationType)
class AccommodationTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "capacity", "private_bathroom", "is_accessible", "guarantor_rule")
    list_filter = ("guarantor_rule", "private_bathroom", "is_accessible")


@admin.register(Accommodation)
class AccommodationAdmin(admin.ModelAdmin):
    list_display = ("code", "type", "room_number", "status", "is_accessible", "available_from")
    list_filter = ("status", "type", "is_accessible", "floor__building__residence")
    search_fields = ("code", "room_number")
    
    inlines = [AccommodationPhotoInline, AccommodationFacilityInline]


@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    search_fields = ("name",)


@admin.register(SharedFacility)
class SharedFacilityAdmin(admin.ModelAdmin):
    list_display = ("name", "residence", "facility", "is_bookable")
    list_filter = ("residence", "is_bookable")


@admin.register(FacilityBooking)
class FacilityBookingAdmin(admin.ModelAdmin):
    list_display = ("shared_facility", "student", "starts_at", "ends_at", "is_cancelled")
    list_filter = ("is_cancelled", "shared_facility__residence")


@admin.register(Rate)
class RateAdmin(admin.ModelAdmin):
    list_display = ("residence", "type", "unit", "amount", "valid_from", "valid_to")
    list_filter = ("residence", "type", "unit")


@admin.register(Unavailability)
class UnavailabilityAdmin(admin.ModelAdmin):
    list_display = ("accommodation", "start_date", "end_date", "reason")


@admin.register(StatusHistory)
class StatusHistoryAdmin(admin.ModelAdmin):
    list_display = ("accommodation", "status", "changed_by", "changed_at")
    list_filter = ("status",)
