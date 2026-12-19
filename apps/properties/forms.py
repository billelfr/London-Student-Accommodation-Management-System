from decimal import Decimal

from django import forms

from .models import (
    Accommodation,
    AccommodationType,
    Building,
    Facility,
    FacilityBooking,
    Flat,
    Floor,
    Rate,
    Residence,
    SharedFacility,
    Unavailability,
    UnitStatus,
)


class ResidenceForm(forms.ModelForm):
    class Meta:
        model = Residence
        fields = (
            "code",
            "name",
            "address",
            "borough",
            "postcode",
            "latitude",
            "longitude",
            "phone",
            "email",
            "manager",
            "is_active",
        )


class BuildingForm(forms.ModelForm):
    class Meta:
        model = Building
        fields = ("residence", "name")

    def clean(self):
        cleaned = super().clean()
        residence = cleaned.get("residence")
        name = cleaned.get("name")
        if residence and name:
            qs = Building.objects.filter(residence=residence, name__iexact=name.strip())
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error("name", "A building with this name already exists in this residence.")
        return cleaned


class FloorForm(forms.ModelForm):
    class Meta:
        model = Floor
        fields = ("building", "floor_number")


class FlatForm(forms.ModelForm):
    class Meta:
        model = Flat
        fields = ("floor", "flat_number")

    def clean(self):
        cleaned = super().clean()
        floor = cleaned.get("floor")
        flat_number = cleaned.get("flat_number")
        if floor and flat_number:
            qs = Flat.objects.filter(floor=floor, flat_number__iexact=flat_number.strip())
            if self.instance.pk:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error("flat_number", "A flat with this number already exists on this floor.")
        return cleaned


class AccommodationTypeForm(forms.ModelForm):
    class Meta:
        model = AccommodationType
        fields = (
            "name",
            "capacity",
            "indicative_area",
            "private_bathroom",
            "furniture",
            "is_accessible",
            "included_services",
            "guarantor_rule",
        )

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if capacity < 1:
            raise forms.ValidationError("Capacity must be at least 1.")
        return capacity

    def clean_indicative_area(self):
        area = self.cleaned_data.get("indicative_area")
        if area is not None and area < Decimal("0"):
            raise forms.ValidationError("Indicative area cannot be negative.")
        return area


class AccommodationForm(forms.ModelForm):
    facilities = forms.ModelMultipleChoiceField(
        queryset=Facility.objects.order_by("name"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Accommodation
        fields = (
            "code",
            "floor",
            "flat",
            "type",
            "room_number",
            "capacity",
            "area",
            "private_bathroom",
            "furniture",
            "is_accessible",
            "description",
            "reference_weekly_rate",
            "available_from",
            "status",
            "facilities",
        )
        widgets = {
            "available_from": forms.DateInput(attrs={"type": "date"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["floor"].queryset = Floor.objects.select_related(
            "building__residence"
        ).order_by("building__residence__name", "building__name", "floor_number")
        self.fields["flat"].queryset = Flat.objects.select_related(
            "floor__building__residence"
        ).order_by("floor__building__residence__name", "flat_number")

    def clean_capacity(self):
        capacity = self.cleaned_data["capacity"]
        if capacity < 1:
            raise forms.ValidationError("Capacity must be at least 1.")
        return capacity

    def clean_area(self):
        area = self.cleaned_data.get("area")
        if area is not None and area < Decimal("0"):
            raise forms.ValidationError("Area cannot be negative.")
        return area

    def clean_reference_weekly_rate(self):
        rate = self.cleaned_data.get("reference_weekly_rate")
        if rate is not None and rate < Decimal("0"):
            raise forms.ValidationError("Reference weekly rate cannot be negative.")
        return rate

    def clean(self):
        cleaned = super().clean()
        floor = cleaned.get("floor")
        flat = cleaned.get("flat")
        if floor and flat and flat.floor_id != floor.id:
            self.add_error("flat", "Selected flat must belong to the selected floor.")
        return cleaned


class AccommodationStatusForm(forms.Form):
    status = forms.ChoiceField(choices=UnitStatus.choices)


class RateForm(forms.ModelForm):
    class Meta:
        model = Rate
        fields = (
            "residence",
            "type",
            "academic_period",
            "unit",
            "amount",
            "deposit_amount",
            "valid_from",
            "valid_to",
            "bills_included",
            "included_bills",
            "discount_percent",
            "conditions",
        )
        widgets = {
            "valid_from": forms.DateInput(attrs={"type": "date"}),
            "valid_to": forms.DateInput(attrs={"type": "date"}),
        }

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount < Decimal("0"):
            raise forms.ValidationError("Rate amount cannot be negative.")
        return amount

    def clean_deposit_amount(self):
        deposit = self.cleaned_data.get("deposit_amount")
        if deposit is not None and deposit < Decimal("0"):
            raise forms.ValidationError("Deposit amount cannot be negative.")
        return deposit

    def clean_discount_percent(self):
        discount = self.cleaned_data.get("discount_percent")
        if discount is not None and (discount < Decimal("0") or discount > Decimal("100")):
            raise forms.ValidationError("Discount percent must be between 0 and 100.")
        return discount

    def clean(self):
        cleaned = super().clean()
        valid_from = cleaned.get("valid_from")
        valid_to = cleaned.get("valid_to")
        if valid_from and valid_to and valid_to < valid_from:
            self.add_error("valid_to", "Valid-to date cannot be before valid-from date.")
        return cleaned


class UnavailabilityForm(forms.ModelForm):
    class Meta:
        model = Unavailability
        fields = ("accommodation", "start_date", "end_date", "reason")
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_date")
        end = cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "End date cannot be before start date.")
        return cleaned


class SharedFacilityForm(forms.ModelForm):
    class Meta:
        model = SharedFacility
        fields = ("residence", "facility", "name", "is_bookable")


class FacilityBookingForm(forms.ModelForm):
    class Meta:
        model = FacilityBooking
        fields = ("shared_facility", "starts_at", "ends_at")
        widgets = {
            "starts_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "ends_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shared_facility"].queryset = SharedFacility.objects.filter(
            is_bookable=True
        ).select_related("residence", "facility").order_by("residence__name", "name")

    def clean(self):
        cleaned = super().clean()
        starts_at = cleaned.get("starts_at")
        ends_at = cleaned.get("ends_at")
        if starts_at and ends_at and ends_at <= starts_at:
            self.add_error("ends_at", "End time must be after start time.")
        return cleaned
