from django.db.models import Count, Exists, OuterRef, Q, Value
from django.db.models.functions import Coalesce, NullIf

from apps.bookings.models import Booking, BookingStatus

from .models import Application, ApplicationChoice, ApplicationStatus

# A complete application is one the student has submitted: it has left
# "draft" and "incomplete". Withdrawn applications are not counted.
COMPLETE_STATUSES = (
    ApplicationStatus.SUBMITTED,
    ApplicationStatus.UNDER_REVIEW,
    ApplicationStatus.ACCEPTED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.WAIT_LISTED,
)

# An application is converted when it has a booking the student kept.
CONVERTED_BOOKING_STATUSES = (BookingStatus.CONFIRMED, BookingStatus.COMPLETED)


def filter_applications(
    *,
    academic_period=None,
    status=None,
    borough=None,
    residence=None,
    accommodation_type=None,
):
    """Applications matching the report filters.

    Borough, residence and type are read from the student's choices, so an
    application matches when any of its choices matches.
    """
    applications = Application.objects.all()
    if academic_period:
        applications = applications.filter(academic_period=academic_period)
    if status:
        applications = applications.filter(status=status)

    choices = ApplicationChoice.objects.all()
    uses_choices = False
    if borough:
        choices = choices.filter(
            Q(borough__iexact=borough) | Q(residence__borough__iexact=borough)
        )
        uses_choices = True
    if residence:
        choices = choices.filter(residence=residence)
        uses_choices = True
    if accommodation_type:
        choices = choices.filter(type=accommodation_type)
        uses_choices = True
    if uses_choices:
        applications = applications.filter(
            pk__in=choices.values("application_id")
        )
    return applications


def status_counts(applications):
    """(status, label, count) for every status, including those with zero."""
    counts = {
        row["status"]: row["n"]
        for row in applications.values("status").annotate(n=Count("id"))
    }
    return [
        (value, label, counts.get(value, 0))
        for value, label in ApplicationStatus.choices
    ]


def conversion(applications):
    """Complete applications and how many of them became a kept booking."""
    complete = applications.filter(status__in=COMPLETE_STATUSES)
    kept_booking = Booking.objects.filter(
        application=OuterRef("pk"), status__in=CONVERTED_BOOKING_STATUSES
    )
    complete_count = complete.count()
    converted_count = complete.filter(Exists(kept_booking)).count()
    rate = (
        round(100 * converted_count / complete_count, 1) if complete_count else None
    )
    return {"complete": complete_count, "converted": converted_count, "rate": rate}


def _first_choice_counts(applications, label):
    """Count applications by one label of their first-ranked choice."""
    rows = (
        ApplicationChoice.objects.filter(choice_rank=1, application__in=applications)
        .annotate(label=label)
        .values("label")
        .annotate(n=Count("application", distinct=True))
        .order_by("-n", "label")
    )
    return [(row["label"], row["n"]) for row in rows]


def breakdown_by_borough(applications):
    label = Coalesce(
        NullIf("borough", Value("")), "residence__borough", Value("Not specified")
    )
    return _first_choice_counts(applications, label)


def breakdown_by_residence(applications):
    label = Coalesce("residence__name", Value("No preference"))
    return _first_choice_counts(applications, label)


def breakdown_by_type(applications):
    return _first_choice_counts(applications, Coalesce("type__name", Value("")))


def application_report(**filters):
    """Everything the staff report page needs, for the given filters."""
    applications = filter_applications(**filters)
    return {
        "total": applications.count(),
        "by_status": status_counts(applications),
        "conversion": conversion(applications),
        "by_borough": breakdown_by_borough(applications),
        "by_residence": breakdown_by_residence(applications),
        "by_type": breakdown_by_type(applications),
    }


def student_status_summary(student):
    """The student's own applications with their state, newest first."""
    applications = (
        Application.objects.filter(student=student)
        .prefetch_related("bookings")
        .order_by("-id")
    )
    summary = []
    for application in applications:
        bookings = list(application.bookings.all())
        summary.append(
            {
                "application": application,
                "status_label": application.get_status_display(),
                "decision_reason": application.decision_reason,
                "bookings": [
                    (booking, booking.get_status_display()) for booking in bookings
                ],
            }
        )
    return summary
