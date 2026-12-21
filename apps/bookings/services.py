from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError, transaction
from django.utils import timezone

from apps.accounts.services import log_action, notify
from apps.agreements.models import AgreementStatus
from apps.properties.services import is_available
from apps.students.models import Application, ApplicationStatus

from .models import Booking, BookingStatus


DEFAULT_OFFER_EXPIRY_DAYS = 7


@transaction.atomic
def expire_offers(*, now=None, accommodation=None):
    """Close expired offers while retaining their booking rows for history."""
    now = now or timezone.now()
    expired = Booking.objects.filter(
        status=BookingStatus.OFFERED,
        offer_expires_at__isnull=False,
        offer_expires_at__lte=now,
    )
    if accommodation is not None:
        expired = expired.filter(accommodation=accommodation)
    expired = expired.order_by("pk").select_for_update(skip_locked=True)
    count = 0
    for booking in expired:
        booking.status = BookingStatus.EXPIRED
        booking.closed_at = now
        booking.save(update_fields=["status", "closed_at"])
        log_action(
            None,
            "booking_offer_expired",
            booking,
            details={"actor": "system", "source": "offer_expiry"},
        )
        count += 1
    return count


def create_offer(
    application,
    room,
    *,
    start_date=None,
    end_date=None,
    expires_in_days=DEFAULT_OFFER_EXPIRY_DAYS,
    actor,
):
    now = timezone.now()
    # Only this room can block the new offer; the scheduled command sweeps all rooms.
    expire_offers(now=now, accommodation=room)
    start_date = start_date or application.arrival_date
    end_date = end_date or application.end_date
    if end_date <= start_date:
        raise ValidationError("End date must be after start date.")
    if expires_in_days <= 0:
        raise ValidationError("Offer expiry must be at least 1 day.")

    for attempt in range(2):
        try:
            with transaction.atomic():
                locked_application = Application.objects.select_for_update().get(
                    pk=application.pk
                )
                if locked_application.status != ApplicationStatus.ACCEPTED:
                    raise ValidationError(
                        "Offers can only be created for accepted applications."
                    )
                if not is_available(room, start_date, end_date):
                    raise ValidationError(
                        "This accommodation is not available for the selected dates."
                    )
                booking = Booking.objects.create(
                    application=locked_application,
                    student=locked_application.student,
                    accommodation=room,
                    start_date=start_date,
                    end_date=end_date,
                    status=BookingStatus.OFFERED,
                    offer_expires_at=now + timedelta(days=expires_in_days),
                )
                log_action(
                    actor,
                    "booking_offer_created",
                    booking,
                )
            break
        except IntegrityError as exc:
            # The exclusion constraint is the final guard when two requests race.
            raise ValidationError(
                "This accommodation is already offered or confirmed for overlapping dates."
            ) from exc
        except OperationalError as exc:
            # PostgreSQL may deadlock while both transactions check the exclusion
            # constraint. Retry once; the committed winner is then visible to the
            # availability check above.
            sqlstate = getattr(getattr(exc, "__cause__", None), "sqlstate", None)
            if sqlstate not in {"40P01", "40001"} or attempt:
                if sqlstate in {"40P01", "40001"}:
                    raise ValidationError(
                        "This accommodation is already offered or confirmed for overlapping dates."
                    ) from exc
                raise

    notify(
        locked_application.student.user,
        "Accommodation offer received",
        f"You have a new offer for {room} ({start_date} to {end_date}).",
    )
    return booking


def confirm(booking, *, actor):
    expired = False
    with transaction.atomic():
        current = Booking.objects.select_for_update().select_related(
            "student__user", "accommodation"
        ).get(pk=booking.pk)
        if current.status != BookingStatus.OFFERED:
            raise ValidationError("Only offered bookings can be confirmed.")
        now = timezone.now()
        if current.offer_expires_at and current.offer_expires_at <= now:
            current.status = BookingStatus.EXPIRED
            current.closed_at = now
            current.save(update_fields=["status", "closed_at"])
            expired = True
            log_action(
                None,
                "booking_offer_expired",
                current,
                details={"actor": "system", "source": "offer_confirmation"},
            )
        else:
            if not is_available(
                current.accommodation,
                current.start_date,
                current.end_date,
                exclude_booking_id=current.pk,
            ):
                raise ValidationError(
                    "This accommodation is no longer available for the offered dates."
                )
            current.status = BookingStatus.CONFIRMED
            current.confirmed_at = now
            current.save(update_fields=["status", "confirmed_at"])
            log_action(actor, "booking_confirmed", current)

    if expired:
        raise ValidationError("This offer has expired.")
    booking.status = current.status
    booking.confirmed_at = current.confirmed_at
    notify(
        current.student.user,
        "Booking confirmed",
        f"Your booking for {current.accommodation} is confirmed.",
    )
    return current


def decline(booking, *, actor):
    with transaction.atomic():
        current = Booking.objects.select_for_update().select_related(
            "student__user"
        ).get(pk=booking.pk)
        if current.status != BookingStatus.OFFERED:
            raise ValidationError("Only offered bookings can be declined.")
        current.status = BookingStatus.DECLINED
        current.closed_at = timezone.now()
        current.save(update_fields=["status", "closed_at"])
        log_action(actor, "booking_declined", current)

    booking.status = current.status
    booking.closed_at = current.closed_at
    return current


def cancel(booking, *, actor):
    with transaction.atomic():
        current = Booking.objects.select_for_update().select_related(
            "student__user", "accommodation"
        ).get(pk=booking.pk)
        if current.status not in (BookingStatus.OFFERED, BookingStatus.CONFIRMED):
            raise ValidationError("Only offered or confirmed bookings can be cancelled.")
        if current.status == BookingStatus.CONFIRMED and current.agreements.exclude(
            status__in=(AgreementStatus.CANCELLED, AgreementStatus.COMPLETED)
        ).exists():
            raise ValidationError(
                "Cancel or complete the agreement before cancelling this booking."
            )
        current.status = BookingStatus.CANCELLED
        current.closed_at = timezone.now()
        current.save(update_fields=["status", "closed_at"])
        log_action(actor, "booking_cancelled", current)

    booking.status = current.status
    booking.closed_at = current.closed_at
    notify(
        current.student.user,
        "Booking cancelled",
        f"Your booking for {current.accommodation} has been cancelled.",
    )
    return current
