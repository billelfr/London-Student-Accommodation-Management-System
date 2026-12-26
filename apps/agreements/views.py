from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.forms import formset_factory
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.permissions import role_required
from apps.bookings.models import Booking

from .forms import (
    AgreementCreateForm,
    InspectionForm,
    InspectionItemForm,
    RightToRentCheckForm,
)
from .models import Agreement, AgreementStatus, InspectionKind
from .services import (
    accept_agreement,
    cancel_agreement,
    create_agreement,
    record_inspection,
    record_right_to_rent_check,
    send_agreement,
)


STAFF_ROLES = ("accommodation_officer", "residence_manager", "manager")
InspectionItemFormSet = formset_factory(InspectionItemForm, extra=3, can_delete=False)


def _staff_user(user):
    return user.is_superuser or bool(user.role and user.role.name in STAFF_ROLES)


@login_required
def agreement_list(request):
    if not _staff_user(request.user):
        raise PermissionDenied
    agreements = Agreement.objects.select_related(
        "booking__student__user", "booking__accommodation"
    ).order_by("booking_id", "-version")
    status = request.GET.get("status", "").strip()
    if status in AgreementStatus.values:
        agreements = agreements.filter(status=status)
    return render(
        request,
        "agreements/agreement_list.html",
        {"agreements": agreements, "statuses": AgreementStatus.choices, "selected_status": status},
    )


@login_required
@role_required(*STAFF_ROLES)
def agreement_create(request, booking_pk):
    booking = get_object_or_404(
        Booking.objects.select_related("student__user", "accommodation"), pk=booking_pk
    )
    if request.method == "POST":
        form = AgreementCreateForm(request.POST)
        if form.is_valid():
            try:
                agreement = create_agreement(
                    booking,
                    actor=request.user,
                    occupants=form.cleaned_data["occupants"],
                )
            except ValidationError as exc:
                for message in exc.messages:
                    form.add_error(None, message)
            else:
                messages.success(request, f"Agreement version {agreement.version} created.")
                return redirect("agreements:detail", pk=agreement.pk)
    else:
        form = AgreementCreateForm()
    return render(
        request,
        "agreements/agreement_create.html",
        {"form": form, "booking": booking},
    )


@login_required
def agreement_detail(request, pk):
    agreement = get_object_or_404(
        Agreement.objects.select_related("booking__student__user", "booking__accommodation"),
        pk=pk,
    )
    if not _staff_user(request.user) and not agreement.occupants.filter(
        student__user=request.user
    ).exists():
        raise PermissionDenied
    return render(
        request,
        "agreements/agreement_detail.html",
        {
            "agreement": agreement,
            "occupants": agreement.occupants.select_related("student__user"),
            "right_to_rent_checks": agreement.right_to_rent_checks.select_related(
                "student__user", "checked_by", "evidence"
            ).order_by("-check_date"),
            "inspections": agreement.booking.inspections.prefetch_related("items").order_by(
                "inspected_at"
            ),
            "is_staff": _staff_user(request.user),
            "is_occupant": agreement.occupants.filter(student__user=request.user).exists(),
            "latest": agreement.version
            == Agreement.objects.filter(booking=agreement.booking)
            .order_by("-version")
            .values_list("version", flat=True)
            .first(),
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def agreement_send(request, pk):
    agreement = get_object_or_404(Agreement, pk=pk)
    if request.method == "POST":
        try:
            send_agreement(agreement, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Agreement sent to the occupants.")
    return redirect("agreements:detail", pk=agreement.pk)


@login_required
def agreement_accept(request, pk):
    agreement = get_object_or_404(Agreement, pk=pk)
    if not request.user.role or request.user.role.name != "student":
        raise PermissionDenied
    if request.method == "POST":
        try:
            accept_agreement(agreement, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Agreement accepted.")
    return redirect("agreements:detail", pk=agreement.pk)


@login_required
@role_required(*STAFF_ROLES)
def agreement_cancel(request, pk):
    agreement = get_object_or_404(Agreement, pk=pk)
    if request.method == "POST":
        try:
            cancel_agreement(agreement, actor=request.user)
        except ValidationError as exc:
            messages.error(request, exc.message)
        else:
            messages.success(request, "Agreement cancelled; its version is retained.")
    return redirect("agreements:detail", pk=agreement.pk)


@login_required
@role_required(*STAFF_ROLES)
def inspection_create(request, booking_pk, kind):
    booking = get_object_or_404(Booking, pk=booking_pk)
    if kind not in InspectionKind.values:
        raise PermissionDenied
    if request.method == "POST":
        form = InspectionForm(request.POST)
        items_formset = InspectionItemFormSet(request.POST, prefix="items")
        if form.is_valid() and items_formset.is_valid():
            items = [
                {key: value for key, value in item.cleaned_data.items() if value not in (None, "")}
                for item in items_formset
                if item.cleaned_data.get("item_name")
            ]
            try:
                record_inspection(
                    booking,
                    kind=kind,
                    actor=request.user,
                    items=items,
                    **form.cleaned_data,
                )
            except ValidationError as exc:
                for message in exc.messages:
                    form.add_error(None, message)
            else:
                messages.success(request, f"{kind.replace('_', '-').title()} inspection recorded.")
                return redirect("agreements:booking_agreements", booking_pk=booking.pk)
    else:
        form = InspectionForm()
        items_formset = InspectionItemFormSet(prefix="items")
    return render(
        request,
        "agreements/inspection_form.html",
        {"form": form, "items_formset": items_formset, "booking": booking, "kind": kind},
    )


@login_required
def booking_agreements(request, booking_pk):
    booking = get_object_or_404(Booking, pk=booking_pk)
    is_staff = _staff_user(request.user)
    is_booking_student = booking.student.user_id == request.user.pk
    is_occupant = booking.agreements.filter(occupants__student__user=request.user).exists()
    if not (is_staff or is_booking_student or is_occupant):
        raise PermissionDenied
    agreements = booking.agreements.order_by("-version")
    return render(
        request,
        "agreements/booking_agreements.html",
        {
            "booking": booking,
            "agreements": agreements,
            "is_staff": is_staff,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def right_to_rent_create(request, pk):
    agreement = get_object_or_404(
        Agreement.objects.select_related("booking__student__user", "booking__accommodation"),
        pk=pk,
    )
    if request.method == "POST":
        form = RightToRentCheckForm(request.POST, agreement=agreement)
        if form.is_valid():
            try:
                record_right_to_rent_check(
                    agreement,
                    actor=request.user,
                    **form.cleaned_data,
                )
            except ValidationError as exc:
                for message in exc.messages:
                    form.add_error(None, message)
            else:
                messages.success(request, "Right to Rent check recorded.")
                return redirect("agreements:detail", pk=agreement.pk)
    else:
        form = RightToRentCheckForm(agreement=agreement)
    return render(
        request,
        "agreements/right_to_rent_form.html",
        {"form": form, "agreement": agreement},
    )
