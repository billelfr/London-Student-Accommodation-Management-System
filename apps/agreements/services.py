from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.services import log_action
from apps.bookings.models import Booking, BookingStatus
from apps.operations.models import RequestStatus
from apps.properties.models import PeriodUnit, StatusHistory, Unavailability, UnitStatus
from apps.properties.services import select_rate

from .models import (
    Agreement,
    AgreementOccupant,
    AgreementStatus,
    BillingUnit,
    Inspection,
    InspectionItem,
    InspectionKind,
    ItemCondition,
    RightToRentCheck,
)

BILLING_UNIT_MAP = {
    PeriodUnit.WEEK: BillingUnit.WEEK,
    PeriodUnit.MONTH: BillingUnit.MONTH,
}


def _set_room_status(room, status, actor):
    if room.status == status:
        return
    room.status = status
    room.save(update_fields=["status"])
    StatusHistory.objects.create(
        accommodation=room,
        status=status,
        changed_by=actor,
    )
    log_action(actor, f"accommodation_status_{status}", room)


def create_agreement(booking, *, actor, occupants=()):
    """Create a new immutable agreement version using the rate valid for the stay."""
    with transaction.atomic():
        current_booking = Booking.objects.select_for_update(of=("self",)).select_related(
            "student__user",
            "application__academic_period",
            "accommodation__floor__building__residence",
            "accommodation__type",
        ).get(pk=booking.pk)
        if current_booking.status != BookingStatus.CONFIRMED:
            raise ValidationError("An agreement can only be created for a confirmed booking.")

        latest = (
            Agreement.objects.select_for_update()
            .filter(booking=current_booking)
            .order_by("-version")
            .first()
        )
        if latest and latest.status not in (
            AgreementStatus.CANCELLED,
            AgreementStatus.COMPLETED,
        ):
            raise ValidationError(
                "Close the current agreement before creating a replacement version."
            )

        rate = select_rate(
            current_booking.accommodation,
            current_booking.start_date,
            current_booking.end_date,
            academic_period=(
                current_booking.application.academic_period
                if current_booking.application_id
                else None
            ),
        )
        if rate is None:
            raise ValidationError(
                "No rate covers this booking; add a valid rate before creating an agreement."
            )
        rent_amount = rate.amount
        if rate.discount_percent is not None:
            rent_amount = (
                rent_amount
                * (Decimal("100") - rate.discount_percent)
                / Decimal("100")
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        try:
            billing_unit = BILLING_UNIT_MAP[rate.unit]
        except KeyError as exc:
            raise ValidationError(
                f"Unsupported rate billing unit: {rate.unit}"
            ) from exc
        deposit_amount = rate.deposit_amount
        included_services = rate.included_bills if rate.bills_included else ""

        version = latest.version + 1 if latest else 1
        agreement = Agreement.objects.create(
            booking=current_booking,
            version=version,
            rent_amount=rent_amount,
            billing_unit=billing_unit,
            deposit_amount=deposit_amount,
            included_services=included_services,
        )

        occupant_ids = {current_booking.student_id}
        occupant_ids.update(student.pk for student in occupants)
        if len(occupant_ids) > current_booking.accommodation.capacity:
            raise ValidationError("The occupants exceed the accommodation capacity.")
        AgreementOccupant.objects.bulk_create(
            [
                AgreementOccupant(agreement=agreement, student_id=student_id)
                for student_id in sorted(occupant_ids)
            ]
        )
        log_action(actor, "agreement_created", agreement)

    return agreement


def send_agreement(agreement, *, actor):
    with transaction.atomic():
        current = Agreement.objects.select_for_update().select_related(
            "booking__student__user"
        ).get(pk=agreement.pk)
        if current.status != AgreementStatus.DRAFT:
            raise ValidationError("Only draft agreements can be sent.")
        if current.version != Agreement.objects.filter(booking=current.booking).order_by(
            "-version"
        ).values_list("version", flat=True).first():
            raise ValidationError("Only the latest agreement version can be sent.")
        current.status = AgreementStatus.SENT
        current.sent_at = timezone.now()
        current.save(update_fields=["status", "sent_at"])
        log_action(actor, "agreement_sent", current)
    return current


def accept_agreement(agreement, *, actor):
    with transaction.atomic():
        current = Agreement.objects.select_for_update().select_related(
            "booking__student__user"
        ).get(pk=agreement.pk)
        if current.status != AgreementStatus.SENT:
            raise ValidationError("Only sent agreements can be accepted.")
        occupant_user_ids = current.occupants.values_list("student__user_id", flat=True)
        if actor.pk not in occupant_user_ids:
            raise ValidationError("Only an agreement occupant can accept this agreement.")
        current.status = AgreementStatus.ACCEPTED
        current.accepted_at = timezone.now()
        current.save(update_fields=["status", "accepted_at"])
        log_action(actor, "agreement_accepted", current)
    return current


def cancel_agreement(agreement, *, actor):
    with transaction.atomic():
        current = Agreement.objects.select_for_update().get(pk=agreement.pk)
        if current.status in (AgreementStatus.CANCELLED, AgreementStatus.COMPLETED):
            raise ValidationError("This agreement is already closed.")
        if current.status == AgreementStatus.ACTIVE:
            raise ValidationError("Active agreements must be closed through check-out.")
        current.status = AgreementStatus.CANCELLED
        current.save(update_fields=["status"])
        log_action(actor, "agreement_cancelled", current)
    return current


def record_right_to_rent_check(
    agreement,
    *,
    student,
    actor,
    check_date,
    method="",
    result="",
    evidence=None,
):
    if not agreement.occupants.filter(student=student).exists():
        raise ValidationError("Right-to-rent checks must belong to an agreement occupant.")
    if evidence is not None and evidence.student_id != student.pk:
        raise ValidationError("Evidence document must belong to the selected student.")
    with transaction.atomic():
        check = RightToRentCheck.objects.create(
            agreement=agreement,
            student=student,
            checked_by=actor,
            check_date=check_date,
            method=method,
            result=result,
            evidence=evidence,
        )
        log_action(actor, "right_to_rent_checked", check)
    return check


def record_inspection(
    booking,
    *,
    kind,
    actor,
    inspected_at=None,
    keys_count=None,
    access_card_ref="",
    instructions="",
    comments="",
    items=(),
):
    if kind not in InspectionKind.values:
        raise ValidationError("Choose a valid inspection kind.")

    with transaction.atomic():
        current_booking = Booking.objects.select_for_update().select_related(
            "accommodation", "student__user"
        ).get(pk=booking.pk)
        if current_booking.status != BookingStatus.CONFIRMED:
            raise ValidationError("Inspections require a confirmed booking.")

        agreement = (
            Agreement.objects.select_for_update()
            .filter(booking=current_booking)
            .order_by("-version")
            .first()
        )
        if agreement is None:
            raise ValidationError("Create an agreement before recording an inspection.")

        if kind == InspectionKind.CHECK_IN:
            if agreement.status != AgreementStatus.ACCEPTED:
                raise ValidationError("Check-in requires an accepted agreement.")
        else:
            if agreement.status != AgreementStatus.ACTIVE:
                raise ValidationError("Check-out requires an active agreement.")
            if not current_booking.inspections.filter(kind=InspectionKind.CHECK_IN).exists():
                raise ValidationError("Record check-in before check-out.")

        inspection_time = inspected_at or timezone.now()
        try:
            inspection = Inspection.objects.create(
                booking=current_booking,
                kind=kind,
                staff=actor,
                inspected_at=inspection_time,
                keys_count=keys_count,
                access_card_ref=access_card_ref,
                instructions=instructions,
                comments=comments,
            )
        except IntegrityError as exc:
            raise ValidationError(
                "An inspection of this kind is already recorded for this booking."
            ) from exc

        for item in items:
            condition = item.get("item_condition")
            if condition not in ItemCondition.values:
                raise ValidationError("Choose a valid condition for every inspection item.")
            InspectionItem.objects.create(inspection=inspection, **item)

        if kind == InspectionKind.CHECK_IN:
            agreement.status = AgreementStatus.ACTIVE
            agreement.save(update_fields=["status"])
            _set_room_status(current_booking.accommodation, UnitStatus.OCCUPIED, actor)
        else:
            current_booking.status = BookingStatus.COMPLETED
            current_booking.closed_at = timezone.now()
            current_booking.save(update_fields=["status", "closed_at"])
            agreement.status = AgreementStatus.COMPLETED
            agreement.save(update_fields=["status"])
            inspection_date = timezone.localtime(inspection_time).date()
            active_maintenance_statuses = (
                RequestStatus.NEW,
                RequestStatus.TO_ASSESS,
                RequestStatus.SCHEDULED,
                RequestStatus.IN_PROGRESS,
                RequestStatus.WAITING,
            )
            active_unavailability = Unavailability.objects.filter(
                accommodation=current_booking.accommodation,
                start_date__lte=inspection_date,
            ).filter(
                Q(end_date__isnull=True) | Q(end_date__gt=inspection_date)
            ).filter(
                Q(request__isnull=True)
                | Q(request__status__in=active_maintenance_statuses)
            ).exists()
            future_bookings = Booking.objects.filter(
                accommodation=current_booking.accommodation,
                start_date__gte=current_booking.end_date,
            ).filter(
                Q(status=BookingStatus.CONFIRMED)
                | Q(
                    status=BookingStatus.OFFERED,
                    offer_expires_at__isnull=True,
                )
                | Q(
                    status=BookingStatus.OFFERED,
                    offer_expires_at__gt=timezone.now(),
                )
            ).exists()
            if current_booking.accommodation.status == UnitStatus.UNAVAILABLE:
                next_status = UnitStatus.UNAVAILABLE
            elif active_unavailability:
                next_status = UnitStatus.MAINTENANCE
            elif future_bookings:
                next_status = UnitStatus.RESERVED
            else:
                next_status = UnitStatus.AVAILABLE
            _set_room_status(current_booking.accommodation, next_status, actor)

        log_action(actor, f"booking_{kind}_inspection_recorded", inspection)
    return inspection
