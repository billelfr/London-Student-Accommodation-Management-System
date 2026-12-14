from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.services import log_action, notify
from apps.students.models import ApplicationStatus

from .models import Booking, BookingStatus


DEFAULT_OFFER_EXPIRY_DAYS = 7


def create_offer(
    application,
    room,
    *,
    start_date=None,
    end_date=None,
    expires_in_days=DEFAULT_OFFER_EXPIRY_DAYS,
    actor=None,
):
    if application.status != ApplicationStatus.ACCEPTED:
        raise ValidationError("Offers can only be created for accepted applications.")
    start_date = start_date or application.arrival_date
    end_date = end_date or application.end_date
    if end_date <= start_date:
        raise ValidationError("End date must be after start date.")
    if expires_in_days <= 0:
        raise ValidationError("Offer expiry must be at least 1 day.")

    offer_expires_at = timezone.now() + timedelta(days=expires_in_days)

    try:
        with transaction.atomic():
            booking = Booking.objects.create(
                application=application,
                student=application.student,
                accommodation=room,
                start_date=start_date,
                end_date=end_date,
                status=BookingStatus.OFFERED,
                offer_expires_at=offer_expires_at,
            )
    except IntegrityError as exc:
        raise ValidationError(
            "This accommodation is already offered or confirmed for overlapping dates."
        ) from exc

    log_action(actor or application.student.user, "booking_offer_created", booking)
    notify(
        application.student.user,
        "Accommodation offer received",
        f"You have a new offer for {room} ({start_date} to {end_date}).",
    )
    return booking


def confirm(booking, *, actor=None):
    if booking.status != BookingStatus.OFFERED:
        raise ValidationError("Only offered bookings can be confirmed.")
    if booking.offer_expires_at and booking.offer_expires_at < timezone.now():
        booking.status = BookingStatus.EXPIRED
        booking.closed_at = timezone.now()
        booking.save(update_fields=["status", "closed_at"])
        raise ValidationError("This offer has expired.")

    booking.status = BookingStatus.CONFIRMED
    booking.confirmed_at = timezone.now()
    booking.save(update_fields=["status", "confirmed_at"])
    log_action(actor or booking.student.user, "booking_confirmed", booking)
    notify(
        booking.student.user,
        "Booking confirmed",
        f"Your booking for {booking.accommodation} is confirmed.",
    )
    return booking


def decline(booking, *, actor=None):
    if booking.status != BookingStatus.OFFERED:
        raise ValidationError("Only offered bookings can be declined.")
    booking.status = BookingStatus.DECLINED
    booking.closed_at = timezone.now()
    booking.save(update_fields=["status", "closed_at"])
    log_action(actor or booking.student.user, "booking_declined", booking)
    return booking


def cancel(booking, *, actor=None):
    if booking.status not in (BookingStatus.OFFERED, BookingStatus.CONFIRMED):
        raise ValidationError("Only offered or confirmed bookings can be cancelled.")
    booking.status = BookingStatus.CANCELLED
    booking.closed_at = timezone.now()
    booking.save(update_fields=["status", "closed_at"])
    log_action(actor or booking.student.user, "booking_cancelled", booking)
    notify(
        booking.student.user,
        "Booking cancelled",
        f"Your booking for {booking.accommodation} has been cancelled.",
    )
    return booking
