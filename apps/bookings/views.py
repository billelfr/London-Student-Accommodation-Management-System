from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import role_required
from apps.students.models import Application
from apps.students.services import get_or_create_student_profile

from .forms import OfferForm
from .models import Booking, BookingStatus
from .services import cancel, confirm, create_offer, decline, expire_offers


STAFF_ROLES = ("accommodation_officer", "residence_manager", "manager")


@login_required
@role_required("student")
def my_bookings(request):
    expire_offers()
    student = get_or_create_student_profile(request.user)
    status_filter = request.GET.get("status", "").strip()
    bookings = (
        student.bookings.select_related(
            "accommodation__floor__building__residence", "accommodation__type"
        )
        .order_by("-id")
    )
    if status_filter in BookingStatus.values:
        bookings = bookings.filter(status=status_filter)

    return render(
        request,
        "bookings/my_bookings.html",
        {
            "bookings": bookings,
            "statuses": BookingStatus.choices,
            "selected_status": status_filter,
        },
    )


@login_required
@role_required("student")
def booking_detail(request, pk):
    expire_offers()
    student = get_or_create_student_profile(request.user)
    booking = get_object_or_404(
        Booking.objects.select_related(
            "accommodation__floor__building__residence",
            "accommodation__type",
            "application",
        ),
        pk=pk,
        student=student,
    )
    return render(
        request,
        "bookings/booking_detail.html",
        {"booking": booking, "has_agreements": booking.agreements.exists()},
    )


@login_required
@role_required("student")
def offer_accept(request, pk):
    student = get_or_create_student_profile(request.user)
    booking = get_object_or_404(Booking, pk=pk, student=student)
    if request.method == "POST":
        try:
            confirm(booking, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Offer accepted and booking confirmed.")
    return redirect("bookings:booking_detail", pk=booking.pk)


@login_required
@role_required("student")
def offer_decline(request, pk):
    student = get_or_create_student_profile(request.user)
    booking = get_object_or_404(Booking, pk=pk, student=student)
    if request.method == "POST":
        try:
            decline(booking, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Offer declined.")
    return redirect("bookings:booking_detail", pk=booking.pk)


@login_required
@role_required("student")
def booking_cancel(request, pk):
    student = get_or_create_student_profile(request.user)
    booking = get_object_or_404(Booking, pk=pk, student=student)
    if request.method == "POST":
        try:
            cancel(booking, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Booking cancelled.")
    return redirect("bookings:booking_detail", pk=booking.pk)


@login_required
@role_required(*STAFF_ROLES)
def booking_list(request):
    expire_offers()
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip()

    bookings = Booking.objects.select_related(
        "student__user",
        "accommodation__floor__building__residence",
        "accommodation__type",
    ).order_by("-id")

    if query:
        bookings = bookings.filter(
            Q(student__user__first_name__icontains=query)
            | Q(student__user__last_name__icontains=query)
            | Q(student__user__email__icontains=query)
            | Q(accommodation__code__icontains=query)
            | Q(accommodation__room_number__icontains=query)
        )
    if status_filter in BookingStatus.values:
        bookings = bookings.filter(status=status_filter)

    return render(
        request,
        "bookings/booking_list.html",
        {
            "bookings": bookings,
            "statuses": BookingStatus.choices,
            "query": query,
            "selected_status": status_filter,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def offer_create(request, application_pk):
    application = get_object_or_404(
        Application.objects.select_related("student__user"), pk=application_pk
    )
    if request.method == "POST":
        form = OfferForm(request.POST)
        if form.is_valid():
            try:
                booking = create_offer(
                    application,
                    form.cleaned_data["accommodation"],
                    start_date=form.cleaned_data["start_date"],
                    end_date=form.cleaned_data["end_date"],
                    expires_in_days=form.cleaned_data["expires_in_days"],
                    actor=request.user,
                )
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(
                    request, f"Offer #{booking.pk} sent to {application.student.user.email}."
                )
                return redirect("bookings:booking_list")
    else:
        form = OfferForm(
            initial={
                "start_date": application.arrival_date,
                "end_date": application.end_date,
                "expires_in_days": 7,
            }
        )

    return render(
        request,
        "bookings/offer_form.html",
        {"form": form, "application": application},
    )


@login_required
@role_required(*STAFF_ROLES)
def staff_booking_cancel(request, pk):
    booking = get_object_or_404(Booking, pk=pk)
    if request.method == "POST":
        try:
            cancel(booking, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, f"Booking #{booking.pk} cancelled.")
    return redirect("bookings:booking_list")
