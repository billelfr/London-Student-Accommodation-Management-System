

import calendar
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone

from apps.accounts.services import log_action
from apps.bookings.models import Booking, BookingStatus
from apps.operations.models import RequestStatus

from .models import (
    Accommodation,
    AccommodationFacility,
    PeriodUnit,
    Rate,
    Residence,
    StatusHistory,
    Unavailability,
    UnitStatus,
)

MONEY_QUANT = Decimal("0.01")


def _validate_stay_dates(start_date, end_date):
    if start_date is None or end_date is None:
        raise ValidationError("Both start_date and end_date are required.")
    if end_date <= start_date:
        raise ValidationError("End date must be after start date.")


def available_accommodation_ids(
    accommodations, start_date, end_date, *, exclude_booking_id=None
):
    """Return available room IDs using a fixed set of queries for any room count.

    ``accommodations`` is a queryset defining the report's residence/type scope.
    Booking and unavailability rules match :func:`is_available`.
    """
    _validate_stay_dates(start_date, end_date)
    candidates = accommodations.exclude(
        status__in=(UnitStatus.MAINTENANCE, UnitStatus.UNAVAILABLE)
    ).filter(Q(available_from__isnull=True) | Q(available_from__lte=start_date))
    candidate_ids = set(candidates.values_list("pk", flat=True))
    if not candidate_ids:
        return set()

    now = timezone.now()
    blocking_bookings = Booking.objects.filter(
        accommodation_id__in=candidate_ids,
        start_date__lt=end_date,
        end_date__gt=start_date,
    ).filter(
        Q(status=BookingStatus.CONFIRMED)
        | Q(
            status=BookingStatus.OFFERED,
            offer_expires_at__isnull=True,
        )
        | Q(
            status=BookingStatus.OFFERED,
            offer_expires_at__gt=now,
        )
    )
    if exclude_booking_id is not None:
        blocking_bookings = blocking_bookings.exclude(pk=exclude_booking_id)
    booked_ids = set(blocking_bookings.values_list("accommodation_id", flat=True))

    active_maintenance_statuses = (
        RequestStatus.NEW,
        RequestStatus.TO_ASSESS,
        RequestStatus.SCHEDULED,
        RequestStatus.IN_PROGRESS,
        RequestStatus.WAITING,
    )
    blocking_unavailabilities = Unavailability.objects.filter(
        accommodation_id__in=candidate_ids,
        start_date__lt=end_date,
    ).filter(Q(end_date__isnull=True) | Q(end_date__gt=start_date))
    # Manually recorded unavailability has no request and remains active until
    # its date range is closed. Request-linked records block only while the
    # maintenance request is active; resolved, closed, and rejected requests
    # no longer make the accommodation unavailable.
    blocking_unavailabilities = blocking_unavailabilities.filter(
        Q(request__isnull=True) | Q(request__status__in=active_maintenance_statuses)
    )

    unavailable_ids = set(
        blocking_unavailabilities.values_list("accommodation_id", flat=True)
    )
    return candidate_ids - booked_ids - unavailable_ids


def occupancy_summary(accommodations, as_of):
    """Canonical booking-based occupancy summary for ``accommodations`` on ``as_of``.

    - Numerator: distinct lettable rooms covered by a ``CONFIRMED`` booking with
      ``start_date <= as_of < end_date``.
    - Denominator: lettable rooms (*chambres exploitables*), excluding units in
      ``MAINTENANCE`` or ``UNAVAILABLE`` status.

    Shared by both the role dashboard and the property report so the two pages
    cannot diverge.
    """
    lettable = accommodations.exclude(
        status__in=(UnitStatus.MAINTENANCE, UnitStatus.UNAVAILABLE)
    )
    lettable_count = lettable.count()
    occupied_lettable_count = (
        Booking.objects.filter(
            accommodation__in=lettable,
            status=BookingStatus.CONFIRMED,
            start_date__lte=as_of,
            end_date__gt=as_of,
        )
        .values("accommodation_id")
        .distinct()
        .count()
    )
    occupancy_rate = (
        round(100 * occupied_lettable_count / lettable_count, 1)
        if lettable_count
        else None
    )
    return {
        "lettable_count": lettable_count,
        "occupied_lettable_count": occupied_lettable_count,
        "occupancy_rate": occupancy_rate,
    }


def is_available(accommodation, start_date, end_date, *, exclude_booking_id=None) -> bool:
    """Return True if accommodation has no blocker during ``[start_date, end_date)``.

    Read-only: expired offers are ignored without modifying booking state.
    """
    available_ids = available_accommodation_ids(
        Accommodation.objects.filter(pk=accommodation.pk),
        start_date,
        end_date,
        exclude_booking_id=exclude_booking_id,
    )
    return accommodation.pk in available_ids


def select_rate(accommodation, start_date, end_date, *, academic_period=None) -> Rate | None:
    """Select the single deterministic Rate covering every occupied night of [start_date, end_date).

    Returns None when no single rate covers the full stay.
    """
    _validate_stay_dates(start_date, end_date)
    last_night = end_date - timedelta(days=1)

    rates = Rate.objects.filter(
        residence=accommodation.floor.building.residence,
        type=accommodation.type,
        valid_from__lte=start_date,
        valid_to__gte=last_night,
    )

    if academic_period is not None:
        rates = rates.filter(
            Q(academic_period=academic_period) | Q(academic_period__isnull=True)
        )
        candidates = list(rates.annotate(span=F("valid_to") - F("valid_from")))
        candidates.sort(
            key=lambda r: (
                0 if r.academic_period_id == academic_period.id else 1,
                r.span,
                -r.valid_from.toordinal(),
                -r.id,
            )
        )
    else:
        candidates = list(rates.annotate(span=F("valid_to") - F("valid_from")))
        candidates.sort(
            key=lambda r: (
                0 if r.academic_period_id is None else 1,
                r.span,
                -r.valid_from.toordinal(),
                -r.id,
            )
        )

    return candidates[0] if candidates else None


def estimate_cost(
    accommodation_or_rate,
    start_date,
    end_date,
    *,
    academic_period=None,
) -> Decimal:
    """Estimate stay cost using the same billing periods as invoice generation.

    Full week/month periods charge the full rate. A short final period is
    prorated by actual days over the calendar period's length. Each invoice
    period is rounded half-up to cents, matching finance billing behavior.
    """
    _validate_stay_dates(start_date, end_date)

    if isinstance(accommodation_or_rate, Rate):
        rate = accommodation_or_rate
        last_night = end_date - timedelta(days=1)
        if rate.valid_from > start_date or rate.valid_to < last_night:
            raise ValidationError("Selected rate does not cover the full stay.")
    else:
        rate = select_rate(
            accommodation_or_rate,
            start_date,
            end_date,
            academic_period=academic_period,
        )
        if rate is None:
            raise ValidationError("No single rate covers the requested stay.")

    if rate.unit not in (PeriodUnit.WEEK, PeriodUnit.MONTH):
        raise ValidationError(f"Unsupported billing unit: {rate.unit}")

    def advance_period(value):
        if rate.unit == PeriodUnit.WEEK:
            return value + timedelta(days=7)
        month_index = value.month - 1 + 1
        year = value.year + month_index // 12
        month = month_index % 12 + 1
        day = min(value.day, calendar.monthrange(year, month)[1])
        return value.replace(year=year, month=month, day=day)

    discount_factor = Decimal("1")
    if rate.discount_percent is not None:
        discount_factor = (Decimal("100") - rate.discount_percent) / Decimal("100")

    total = Decimal("0.00")
    period_start = start_date
    while period_start < end_date:
        full_end = advance_period(period_start)
        period_end = min(full_end, end_date)
        full_days = Decimal((full_end - period_start).days)
        actual_days = Decimal((period_end - period_start).days)
        period_amount = rate.amount
        if actual_days < full_days:
            period_amount = period_amount * actual_days / full_days
        total += (period_amount * discount_factor).quantize(
            MONEY_QUANT, rounding=ROUND_HALF_UP
        )
        period_start = full_end

    return total.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)



def _validate_accommodation_invariants(*, floor, flat, capacity, area, reference_weekly_rate):
    if flat is not None and flat.floor_id != floor.id:
        raise ValidationError("Selected flat must belong to the selected floor.")
    if capacity < 1:
        raise ValidationError("Capacity must be at least 1.")
    if area is not None and area < 0:
        raise ValidationError("Area cannot be negative.")
    if reference_weekly_rate is not None and reference_weekly_rate < 0:
        raise ValidationError("Reference weekly rate cannot be negative.")


@transaction.atomic
def create_residence(*, actor, **data):
    try:
        residence = Residence.objects.create(**data)
    except IntegrityError as exc:
        raise ValidationError("A residence with this code already exists.") from exc
    log_action(actor, "residence_created", residence)
    return residence


@transaction.atomic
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


@transaction.atomic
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


@transaction.atomic
def create_unavailability(*, actor, **data):
    end_date = data.get("end_date")
    if end_date is not None and end_date < data["start_date"]:
        raise ValidationError("End date cannot be before start date.")
    entry = Unavailability.objects.create(**data)
    log_action(actor, "unavailability_created", entry)
    return entry



@transaction.atomic
def set_maintenance_unavailability(
    accommodation,
    *,
    request,
    start_date,
    end_date=None,
    reason="",
    actor,
) -> Unavailability:
    """Create or update an active Unavailability linked to a MaintenanceRequest."""
    if end_date is not None and end_date < start_date:
        raise ValidationError("End date cannot be before start date.")

    existing = (
        Unavailability.objects.filter(
            accommodation=accommodation,
            request=request,
            end_date__isnull=True,
        )
        .order_by("-id")
        .first()
    )
    if existing:
        existing.start_date = start_date
        existing.end_date = end_date
        existing.reason = reason or existing.reason
        existing.save(update_fields=["start_date", "end_date", "reason"])
        log_action(actor, "unavailability_updated_for_maintenance", existing)
        return existing

    entry = Unavailability.objects.create(
        accommodation=accommodation,
        request=request,
        start_date=start_date,
        end_date=end_date,
        reason=reason,
    )
    log_action(actor, "unavailability_created_for_maintenance", entry)
    return entry


@transaction.atomic
def clear_maintenance_unavailability(
    request,
    *,
    end_date=None,
    actor,
) -> int:
    """Close any open Unavailability rows linked to a MaintenanceRequest."""
    close_date = end_date or timezone.localdate()
    open_entries = list(
        Unavailability.objects.filter(request=request, end_date__isnull=True)
    )
    for entry in open_entries:
        entry.end_date = max(close_date, entry.start_date)
        entry.save(update_fields=["end_date"])
        log_action(actor, "unavailability_closed_for_maintenance", entry)
    return len(open_entries)
