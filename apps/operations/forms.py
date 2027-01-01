from uuid import uuid4

from django import forms
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Complaint, MaintenanceRequest, RequestStatus, WorkOrder
from .services import COMPLAINT_TRANSITIONS


User = get_user_model()

# Matches `manage.py seed_roles`; WorkOrderForm uses it to list assignable staff.
TECHNICIAN_ROLE = "maintenance"


def request_number():
    return f"MR-{timezone.now():%Y%m%d}-{uuid4().hex[:6].upper()}"


class MaintenanceRequestForm(forms.ModelForm):
    """Used by students to report a problem, and by staff to log one on their behalf."""

    class Meta:
        model = MaintenanceRequest
        fields = (
            "residence",
            "accommodation",
            "shared_facility",
            "category",
            "description",
            "urgency",
            "photo_path",
        )
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}
        labels = {"photo_path": "Photo reference"}
        help_texts = {
            "accommodation": "Leave blank if the problem is in a shared area.",
            "shared_facility": "Leave blank if the problem is in your room.",
            "photo_path": "Path or link to a photo (file uploads arrive with O-04).",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["accommodation"].required = False
        self.fields["shared_facility"].required = False
        self.fields["accommodation"].queryset = self.fields[
            "accommodation"
        ].queryset.select_related("floor__building__residence")
        self.fields["shared_facility"].queryset = self.fields[
            "shared_facility"
        ].queryset.select_related("residence")

    def clean(self):
        """Enforces finding O-01 at the form boundary.

        The database allows a request that names no location or both; the agreed
        constraint is still pending, so the rule lives here in the meantime.
        """
        cleaned_data = super().clean()
        residence = cleaned_data.get("residence")
        accommodation = cleaned_data.get("accommodation")
        shared_facility = cleaned_data.get("shared_facility")

        if accommodation and shared_facility:
            raise forms.ValidationError(
                "Choose either a room or a shared facility, not both."
            )
        if not accommodation and not shared_facility:
            raise forms.ValidationError(
                "Say where the problem is: choose a room or a shared facility."
            )

        if residence and accommodation:
            if accommodation.floor.building.residence_id != residence.pk:
                self.add_error(
                    "accommodation", "That room is not in the selected residence."
                )
        if residence and shared_facility:
            if shared_facility.residence_id != residence.pk:
                self.add_error(
                    "shared_facility",
                    "That shared facility is not in the selected residence.",
                )
        return cleaned_data


class MaintenanceTriageForm(forms.ModelForm):
    """Staff edits to an existing request.

    Status is a plain field here; the allowed-transition table is P3-05's work.

    `description` is deliberately not editable (BE-FE-05): it is the resident's
    own account of the fault, and triage observations now belong in
    `internal_triage_note`. `category` stays, because the SLA deadline is
    derived from its target hours -- without it a misfiled request would be
    stuck against the wrong target for good.
    """

    class Meta:
        model = MaintenanceRequest
        fields = ("category", "status", "urgency", "internal_triage_note")
        widgets = {
            "internal_triage_note": forms.Textarea(
                attrs={
                    "rows": 3,
                    "placeholder": "Record contractor access details or resident update...",
                }
            )
        }


class WorkOrderForm(forms.ModelForm):
    class Meta:
        model = WorkOrder
        fields = (
            "technician",
            "external_provider",
            "scheduled_at",
            "diagnosis",
            "work_done",
            "duration_minutes",
            "observations",
        )
        widgets = {
            "scheduled_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "diagnosis": forms.Textarea(attrs={"rows": 3}),
            "work_done": forms.Textarea(attrs={"rows": 3}),
            "observations": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["technician"].queryset = User.objects.filter(
            role__name=TECHNICIAN_ROLE
        ).order_by("email")
        self.fields["technician"].required = False

    def clean(self):
        cleaned_data = super().clean()
        technician = cleaned_data.get("technician")
        provider = (cleaned_data.get("external_provider") or "").strip()

        if bool(technician) == bool(provider):
            raise forms.ValidationError(
                "Assign exactly one technician or external provider."
            )
        return cleaned_data


class ComplaintForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("residence", "type", "description")
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class ComplaintResponseForm(forms.ModelForm):
    class Meta:
        model = Complaint
        fields = ("status", "response")
        widgets = {"response": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        current_status = self.instance.status or RequestStatus.NEW
        valid_statuses = {current_status, *COMPLAINT_TRANSITIONS.get(current_status, set())}
        self.fields["status"].choices = [
            (value, label)
            for value, label in self.fields["status"].choices
            if value in valid_statuses or value == ""
        ]

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get("status")
        response = (cleaned_data.get("response") or "").strip()

        if status in (RequestStatus.RESOLVED, RequestStatus.CLOSED) and not response:
            self.add_error(
                "response", "Write a response before resolving or closing a complaint."
            )
        return cleaned_data


class MaintenanceFeedbackForm(forms.ModelForm):
    """Student confirmation and 1-5 rating once a maintenance request is resolved."""

    student_confirmed = forms.TypedChoiceField(
        choices=((True, "Yes, issue is resolved"), (False, "No, still not resolved")),
        coerce=lambda value: str(value).lower() in ("true", "1", "yes"),
        label="Confirm resolution",
    )
    rating = forms.IntegerField(min_value=1, max_value=5, required=False)

    class Meta:
        model = MaintenanceRequest
        fields = ("student_confirmed", "rating", "feedback")
        widgets = {"feedback": forms.Textarea(attrs={"rows": 3})}


class ComplaintRatingForm(forms.ModelForm):
    rating = forms.IntegerField(min_value=1, max_value=5, required=True)

    class Meta:
        model = Complaint
        fields = ("rating",)
