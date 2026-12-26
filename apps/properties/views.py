from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError

from django.db.models import Avg, Count, Max, Min, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import role_required
from apps.bookings.models import Booking, BookingStatus

from .forms import (
    AccommodationForm,
    AccommodationStatusForm,
    RateForm,
    ResidenceForm,
    UnavailabilityForm,
)
from .models import (
    Accommodation,
    AccommodationType,
    Rate,
    Residence,
    Unavailability,
    UnitStatus,
)
from .services import (
    available_accommodation_ids,
    change_accommodation_status,
    create_accommodation,
    create_rate,
    create_residence,
    create_unavailability,
    occupancy_summary,
    update_accommodation,
    update_residence,
)


STAFF_ROLES = ("accommodation_officer", "residence_manager", "manager")


@login_required
@role_required(*STAFF_ROLES)
def property_report(request):
    residence_id = request.GET.get("residence", "").strip()
    type_id = request.GET.get("type", "").strip()
    as_of_text = request.GET.get("as_of", "").strip()

    try:
        as_of = date.fromisoformat(as_of_text) if as_of_text else timezone.localdate()
    except ValueError:
        as_of = timezone.localdate()

    accommodations = Accommodation.objects.select_related(
        "floor__building__residence",
        "type",
    ).order_by("floor__building__residence__name", "code")
    if residence_id.isdigit():
        accommodations = accommodations.filter(
            floor__building__residence_id=int(residence_id)
        )
    if type_id.isdigit():
        accommodations = accommodations.filter(type_id=int(type_id))

    inventory_count = accommodations.count()
    inventory_status_counts = (
        accommodations.values("status")
        .annotate(count=Count("pk"))
        .order_by("status")
    )
    status_labels = dict(UnitStatus.choices)
    inventory_by_status = [
        {"label": status_labels.get(row["status"], row["status"]), "count": row["count"]}
        for row in inventory_status_counts
    ]

    occupied_count = (
        Booking.objects.filter(
            accommodation__in=accommodations,
            status=BookingStatus.CONFIRMED,
            start_date__lte=as_of,
            end_date__gt=as_of,
        )
        .values("accommodation_id")
        .distinct()
        .count()
    )
    available_count = len(
        available_accommodation_ids(
            accommodations, as_of, as_of + timedelta(days=1)
        )
    )

    active_rates = Rate.objects.select_related(
        "residence",
        "type",
        "academic_period",
    ).filter(valid_from__lte=as_of, valid_to__gte=as_of)
    if residence_id.isdigit():
        active_rates = active_rates.filter(residence_id=int(residence_id))
    if type_id.isdigit():
        active_rates = active_rates.filter(type_id=int(type_id))
    active_rates = active_rates.order_by("residence__name", "type__name", "-valid_from")

    rate_summary = active_rates.aggregate(
        count=Count("pk"),
        minimum=Min("amount"),
        average=Avg("amount"),
        maximum=Max("amount"),
    )
    neither_available_nor_occupied_count = (
        inventory_count - available_count - occupied_count
    )
    occupancy = occupancy_summary(accommodations, as_of)
    occupancy_rate = occupancy["occupancy_rate"]
    for row in inventory_by_status:
        row["percent"] = (
            round(100 * row["count"] / inventory_count) if inventory_count else 0
        )
    occupancy_rows = [
        {
            "label": "Occupied (confirmed bookings)",
            "count": occupied_count,
            "percent": round(100 * occupied_count / inventory_count) if inventory_count else 0,
            "color": "#37b",
        },
        {
            "label": "Available (1-day stay)",
            "count": available_count,
            "percent": round(100 * available_count / inventory_count) if inventory_count else 0,
            "color": "#3b7",
        },
        {
            "label": "Neither available nor occupied",
            "count": neither_available_nor_occupied_count,
            "percent": (
                round(100 * neither_available_nor_occupied_count / inventory_count)
                if inventory_count
                else 0
            ),
            "color": "#b73",
        },
    ]

    return render(
        request,
        "properties/property_report.html",
        {
            "as_of": as_of,
            "as_of_text": as_of.isoformat(),
            "invalid_as_of": bool(as_of_text and as_of_text != as_of.isoformat()),
            "residences": Residence.objects.order_by("name"),
            "types": AccommodationType.objects.order_by("name"),
            "selected_residence": residence_id,
            "selected_type": type_id,
            "inventory_count": inventory_count,
            "inventory_by_status": inventory_by_status,
            "available_count": available_count,
            "occupied_count": occupied_count,
            "neither_available_nor_occupied_count": neither_available_nor_occupied_count,
            "occupancy_rate": occupancy_rate,
            "lettable_count": occupancy["lettable_count"],
            "occupied_lettable_count": occupancy["occupied_lettable_count"],
            "occupancy_rows": occupancy_rows,
            "rate_summary": rate_summary,
            "active_rates": active_rates,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def residence_list(request):
    query = request.GET.get("q", "").strip()
    borough = request.GET.get("borough", "").strip()
    is_active = request.GET.get("is_active", "").strip()

    residences = Residence.objects.select_related("manager").order_by("name")
    if query:
        residences = residences.filter(
            Q(code__icontains=query)
            | Q(name__icontains=query)
            | Q(address__icontains=query)
            | Q(postcode__icontains=query)
        )
    if borough:
        residences = residences.filter(borough__iexact=borough)
    if is_active == "true":
        residences = residences.filter(is_active=True)
    elif is_active == "false":
        residences = residences.filter(is_active=False)

    boroughs = Residence.objects.order_by("borough").values_list("borough", flat=True).distinct()
    return render(
        request,
        "properties/residence_list.html",
        {
            "residences": residences,
            "boroughs": boroughs,
            "query": query,
            "selected_borough": borough,
            "selected_active": is_active,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def residence_create(request):
    if request.method == "POST":
        form = ResidenceForm(request.POST)
        if form.is_valid():
            try:
                residence = create_residence(actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, f"Residence '{residence.name}' created.")
                return redirect("properties:residence_list")
    else:
        form = ResidenceForm()
    return render(
        request,
        "properties/residence_form.html",
        {"form": form, "title": "Add Residence"},
    )


@login_required
@role_required(*STAFF_ROLES)
def residence_edit(request, pk):
    residence = get_object_or_404(Residence, pk=pk)
    if request.method == "POST":
        form = ResidenceForm(request.POST, instance=residence)
        if form.is_valid():
            try:
                update_residence(residence, actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, f"Residence '{residence.name}' updated.")
                return redirect("properties:residence_list")
    else:
        form = ResidenceForm(instance=residence)
    return render(
        request,
        "properties/residence_form.html",
        {"form": form, "title": f"Edit Residence: {residence.name}"},
    )


@login_required
@role_required(*STAFF_ROLES)
def accommodation_list(request):
    query = request.GET.get("q", "").strip()
    residence_id = request.GET.get("residence", "").strip()
    type_id = request.GET.get("type", "").strip()
    status_filter = request.GET.get("status", "").strip()
    accessible = request.GET.get("is_accessible", "").strip()
    private_bath = request.GET.get("private_bathroom", "").strip()

    accommodations = (
        Accommodation.objects.select_related(
            "floor__building__residence",
            "flat",
            "type",
        )
        .prefetch_related("facilities")
        .order_by("code")
    )

    if query:
        accommodations = accommodations.filter(
            Q(code__icontains=query)
            | Q(room_number__icontains=query)
            | Q(floor__building__name__icontains=query)
            | Q(floor__building__residence__name__icontains=query)
            | Q(floor__building__residence__borough__icontains=query)
        )
    if residence_id.isdigit():
        accommodations = accommodations.filter(floor__building__residence_id=int(residence_id))
    if type_id.isdigit():
        accommodations = accommodations.filter(type_id=int(type_id))
    if status_filter in UnitStatus.values:
        accommodations = accommodations.filter(status=status_filter)
    if accessible == "true":
        accommodations = accommodations.filter(is_accessible=True)
    if private_bath == "true":
        accommodations = accommodations.filter(private_bathroom=True)

    return render(
        request,
        "properties/accommodation_list.html",
        {
            "accommodations": accommodations,
            "residences": Residence.objects.order_by("name"),
            "types": AccommodationType.objects.order_by("name"),
            "statuses": UnitStatus.choices,
            "query": query,
            "selected_residence": residence_id,
            "selected_type": type_id,
            "selected_status": status_filter,
            "selected_accessible": accessible,
            "selected_private_bath": private_bath,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def accommodation_detail(request, pk):
    accommodation = get_object_or_404(
        Accommodation.objects.select_related(
            "floor__building__residence", "flat", "type"
        ).prefetch_related("facilities", "photos", "unavailabilities", "status_history__changed_by"),
        pk=pk,
    )
    return render(
        request,
        "properties/accommodation_detail.html",
        {
            "accommodation": accommodation,
            "status_form": AccommodationStatusForm(initial={"status": accommodation.status}),
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def accommodation_create(request):
    if request.method == "POST":
        form = AccommodationForm(request.POST)
        if form.is_valid():
            data = dict(form.cleaned_data)
            facilities = data.pop("facilities", None)
            try:
                unit = create_accommodation(actor=request.user, facilities=facilities, **data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, f"Accommodation '{unit.code}' created.")
                return redirect("properties:accommodation_detail", pk=unit.pk)
    else:
        form = AccommodationForm()
    return render(
        request,
        "properties/accommodation_form.html",
        {"form": form, "title": "Add Accommodation"},
    )


@login_required
@role_required(*STAFF_ROLES)
def accommodation_edit(request, pk):
    accommodation = get_object_or_404(Accommodation, pk=pk)
    if request.method == "POST":
        form = AccommodationForm(request.POST, instance=accommodation)
        if form.is_valid():
            data = dict(form.cleaned_data)
            facilities = data.pop("facilities", None)
            try:
                update_accommodation(
                    accommodation, actor=request.user, facilities=facilities, **data
                )
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, f"Accommodation '{accommodation.code}' updated.")
                return redirect("properties:accommodation_detail", pk=accommodation.pk)
    else:
        form = AccommodationForm(instance=accommodation)
    return render(
        request,
        "properties/accommodation_form.html",
        {"form": form, "title": f"Edit Accommodation: {accommodation.code}"},
    )


@login_required
@role_required(*STAFF_ROLES)
def accommodation_change_status(request, pk):
    accommodation = get_object_or_404(Accommodation, pk=pk)
    if request.method == "POST":
        form = AccommodationStatusForm(request.POST)
        if form.is_valid():
            try:
                change_accommodation_status(
                    accommodation,
                    status=form.cleaned_data["status"],
                    actor=request.user,
                )
            except ValidationError as exc:
                messages.error(request, exc.message)
            else:
                messages.success(request, f"Status updated to {accommodation.get_status_display()}.")
        else:
            messages.error(request, "Invalid status selected.")
    return redirect("properties:accommodation_detail", pk=accommodation.pk)


@login_required
@role_required(*STAFF_ROLES)
def rate_list(request):
    residence_id = request.GET.get("residence", "").strip()
    type_id = request.GET.get("type", "").strip()
    rates = Rate.objects.select_related("residence", "type", "academic_period").order_by(
        "residence__name", "type__name", "-valid_from"
    )
    if residence_id.isdigit():
        rates = rates.filter(residence_id=int(residence_id))
    if type_id.isdigit():
        rates = rates.filter(type_id=int(type_id))

    return render(
        request,
        "properties/rate_list.html",
        {
            "rates": rates,
            "residences": Residence.objects.order_by("name"),
            "types": AccommodationType.objects.order_by("name"),
            "selected_residence": residence_id,
            "selected_type": type_id,
        },
    )


@login_required
@role_required(*STAFF_ROLES)
def rate_create(request):
    if request.method == "POST":
        form = RateForm(request.POST)
        if form.is_valid():
            try:
                create_rate(actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Rate created.")
                return redirect("properties:rate_list")
    else:
        form = RateForm()
    return render(request, "properties/rate_form.html", {"form": form, "title": "Add Rate"})


@login_required
@role_required(*STAFF_ROLES)
def unavailability_create(request):
    if request.method == "POST":
        form = UnavailabilityForm(request.POST)
        if form.is_valid():
            try:
                entry = create_unavailability(actor=request.user, **form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, exc.message)
            else:
                messages.success(request, "Unavailability window recorded.")
                return redirect("properties:accommodation_detail", pk=entry.accommodation_id)
    else:
        initial = {}
        acc_id = request.GET.get("accommodation", "").strip()
        if acc_id.isdigit():
            initial["accommodation"] = int(acc_id)
        form = UnavailabilityForm(initial=initial)
    return render(
        request,
        "properties/unavailability_form.html",
        {"form": form, "title": "Record Unavailability"},
    )
