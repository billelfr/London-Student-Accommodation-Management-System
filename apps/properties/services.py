

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.accounts.services import log_action

from .models import (
    Accommodation,
    AccommodationFacility,
    FacilityBooking,
    Rate,
    Residence,
    StatusHistory,
    Unavailability,
    UnitStatus,
)


def is_available(room, start, end):
    # TODO: Check accommodation and unavailability records.
    return True


def estimate_cost(room, start, end):
    # TODO: Calculate the actual rate, deposit, and billing unit.
    return 0


def _validate_accommodation_invariants(*, floor, flat, capacity, area, reference_weekly_rate):
    if flat is not None and flat.floor_id != floor.id:
        raise ValidationError("Selected flat must belong to the selected floor.")
    if capacity < 1:
        raise ValidationError("Capacity must be at least 1.")
    if area is not None and area < 0:
        raise ValidationError("Area cannot be negative.")
    if reference_weekly_rate is not None and reference_weekly_rate < 0:
        raise ValidationError("Reference weekly rate cannot be negative.")


def create_residence(*, actor, **data):
    try:
        residence = Residence.objects.create(**data)
    except IntegrityError as exc:
        raise ValidationError("A residence with this code already exists.") from exc
    log_action(actor, "residence_created", residence)
    return residence


def update_residence(residence, *, actor, **data):
    changed_fields = []
    for key, value in data.items():
        setattr(residence, key, value)
        changed_fields.append(key)
    try:
        if changed_fields:
            residence.save(update_fields=changed_fields)
    except IntegrityError as exc:
        raise ValidationError("A residence with this code already exists.") from exc
    log_action(actor, "residence_updated", residence)
    return residence


@transaction.atomic
def create_accommodation(*, actor, facilities=None, **data):
    _validate_accommodation_invariants(
        floor=data["floor"],
        flat=data.get("flat"),
        capacity=data["capacity"],
        area=data.get("area"),
        reference_weekly_rate=data.get("reference_weekly_rate"),
    )
    try:
        accommodation = Accommodation.objects.create(**data)
    except IntegrityError as exc:
        raise ValidationError("An accommodation with this code already exists.") from exc

    if facilities:
        AccommodationFacility.objects.bulk_create(
            [
                AccommodationFacility(accommodation=accommodation, facility=facility)
                for facility in facilities
            ]
        )

    StatusHistory.objects.create(
        accommodation=accommodation,
        status=accommodation.status,
        changed_by=actor,
    )
    log_action(actor, "accommodation_created", accommodation)
    return accommodation


@transaction.atomic
def update_accommodation(accommodation, *, actor, facilities=None, **data):
    previous_status = accommodation.status
    _validate_accommodation_invariants(
        floor=data.get("floor", accommodation.floor),
        flat=data.get("flat", accommodation.flat),
        capacity=data.get("capacity", accommodation.capacity),
        area=data.get("area", accommodation.area),
        reference_weekly_rate=data.get(
            "reference_weekly_rate", accommodation.reference_weekly_rate
        ),
    )

    changed_fields = []
    for key, value in data.items():
        setattr(accommodation, key, value)
        changed_fields.append(key)

    try:
        if changed_fields:
            accommodation.save(update_fields=changed_fields)
    except IntegrityError as exc:
        raise ValidationError("An accommodation with this code already exists.") from exc

    if facilities is not None:
        accommodation.facility_links.all().delete()
        AccommodationFacility.objects.bulk_create(
            [
                AccommodationFacility(accommodation=accommodation, facility=facility)
                for facility in facilities
            ]
        )

    if accommodation.status != previous_status:
        StatusHistory.objects.create(
            accommodation=accommodation,
            status=accommodation.status,
            changed_by=actor,
        )

    log_action(actor, "accommodation_updated", accommodation)
    return accommodation


@transaction.atomic
def change_accommodation_status(accommodation, *, status, actor):
    if status not in UnitStatus.values:
        raise ValidationError("Invalid accommodation status.")
    if accommodation.status == status:
        return accommodation

    accommodation.status = status
    accommodation.save(update_fields=["status"])
    StatusHistory.objects.create(
        accommodation=accommodation,
        status=status,
        changed_by=actor,
    )
    log_action(actor, f"accommodation_status_{status}", accommodation)
    return accommodation


def create_rate(*, actor, **data):
    if data["valid_to"] < data["valid_from"]:
        raise ValidationError("Valid-to date cannot be before valid-from date.")
    if data["amount"] < 0:
        raise ValidationError("Rate amount cannot be negative.")
    deposit = data.get("deposit_amount")
    if deposit is not None and deposit < 0:
        raise ValidationError("Deposit amount cannot be negative.")
    discount = data.get("discount_percent")
    if discount is not None and (discount < 0 or discount > 100):
        raise ValidationError("Discount percent must be between 0 and 100.")
    rate = Rate.objects.create(**data)
    log_action(actor, "rate_created", rate)
    return rate


def create_unavailability(*, actor, **data):
    end_date = data.get("end_date")
    if end_date is not None and end_date < data["start_date"]:
        raise ValidationError("End date cannot be before start date.")
    entry = Unavailability.objects.create(**data)
    log_action(actor, "unavailability_created", entry)
    return entry


@transaction.atomic
def book_shared_facility(*, shared_facility, student, starts_at, ends_at, actor=None):
    if not shared_facility.is_bookable:
        raise ValidationError("This shared facility is not bookable.")
    if ends_at <= starts_at:
        raise ValidationError("End time must be after start time.")
    has_conflict = FacilityBooking.objects.filter(
        shared_facility=shared_facility,
        is_cancelled=False,
        starts_at__lt=ends_at,
        ends_at__gt=starts_at,
    ).exists()
    if has_conflict:
        raise ValidationError("This facility is already booked for the selected slot.")
    booking = FacilityBooking.objects.create(
        shared_facility=shared_facility,
        student=student,
        starts_at=starts_at,
        ends_at=ends_at,
    )
    log_action(actor or student.user, "facility_booking_created", booking)
    return booking


def cancel_facility_booking(booking, *, actor):
    if booking.is_cancelled:
        raise ValidationError("This facility booking is already cancelled.")
    booking.is_cancelled = True
    booking.save(update_fields=["is_cancelled"])
    log_action(actor, "facility_booking_cancelled", booking)
    return booking
