from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import (
    Application,
    ApplicationChoice,
    ApplicationStatus,
    CheckStatus,
    DocumentType,
    Guarantor,
    Student,
)
from .services import (
    REASON_REQUIRED_STATUSES,
    STAFF_DECISION_STATUSES,
    allowed_transitions,
)


User = get_user_model()


class StudentSignUpForm(forms.Form):
    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=30, required=False)
    password1 = forms.CharField(label="Password", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Confirm password", widget=forms.PasswordInput)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned_data = super().clean()
        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "The two password fields do not match.")
        elif password1:
            validate_password(password1)
        return cleaned_data


class UserContactForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "phone")


class StudentProfileForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = (
            "university",
            "academic_period",
            "current_address",
            "student_number",
            "course",
            "study_level",
            "course_start_date",
            "intended_arrival_date",
            "emergency_name",
            "emergency_phone",
            "emergency_relation",
        )
        widgets = {
            "course_start_date": forms.DateInput(attrs={"type": "date"}),
            "intended_arrival_date": forms.DateInput(attrs={"type": "date"}),
        }


class GuarantorForm(forms.ModelForm):
    class Meta:
        model = Guarantor
        fields = (
            "full_name",
            "relationship",
            "address",
            "email",
            "phone",
        )


class ApplicationForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = (
            "academic_period",
            "arrival_date",
            "end_date",
            "max_budget",
            "preferences",
        )
        widgets = {
            "arrival_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        arrival = cleaned_data.get("arrival_date")
        end = cleaned_data.get("end_date")
        if arrival and end and end <= arrival:
            self.add_error("end_date", "End date must be after arrival date.")
        return cleaned_data


class ApplicationChoiceForm(forms.ModelForm):
    class Meta:
        model = ApplicationChoice
        fields = ("choice_rank", "type", "residence", "borough")


class ApplicationGuarantorForm(forms.Form):
    guarantor = forms.ModelChoiceField(queryset=Guarantor.objects.none())

    def __init__(self, *args, student=None, **kwargs):
        super().__init__(*args, **kwargs)
        if student is not None:
            self.fields["guarantor"].queryset = student.guarantors.order_by("full_name")


class DocumentUploadForm(forms.Form):
    doc_type = forms.ChoiceField(
        choices=DocumentType.choices,
        help_text="The completeness check looks for a passport and a proof of enrolment.",
    )
    file = forms.FileField()
    guarantor = forms.ModelChoiceField(
        queryset=Guarantor.objects.none(),
        required=False,
        help_text="Select a linked guarantor only when uploading their identity document.",
    )

    def __init__(self, *args, application=None, **kwargs):
        super().__init__(*args, **kwargs)
        if application is not None:
            self.fields["guarantor"].queryset = Guarantor.objects.filter(
                application_checks__application=application
            ).order_by("full_name")

    def clean(self):
        cleaned_data = super().clean()
        doc_type = cleaned_data.get("doc_type")
        guarantor = cleaned_data.get("guarantor")
        if guarantor and doc_type != DocumentType.GUARANTOR_ID:
            self.add_error(
                "doc_type",
                "A guarantor can only be selected for an identity document.",
            )
        elif doc_type == DocumentType.GUARANTOR_ID and not guarantor:
            self.add_error(
                "guarantor",
                "Select the guarantor this identity document belongs to.",
            )
        return cleaned_data


class ApplicationDecisionForm(forms.Form):
    status = forms.ChoiceField(choices=())
    decision_reason = forms.CharField(widget=forms.Textarea, required=False)
    officer_notes = forms.CharField(widget=forms.Textarea, required=False)

    def __init__(self, *args, application=None, **kwargs):
        """Offer only the outcomes the transition table allows right now.

        The service rejects an illegal transition either way; narrowing the
        field here stops the page offering an officer a button that can only
        fail, and keeps the form and `APPLICATION_TRANSITIONS` from drifting
        apart as two separate lists of statuses.
        """
        super().__init__(*args, **kwargs)
        self.application = application
        if application is None:
            available = STAFF_DECISION_STATUSES
        else:
            available = [
                status
                for status in allowed_transitions(application)
                if status in STAFF_DECISION_STATUSES
            ]
        self.fields["status"].choices = [
            (status, ApplicationStatus(status).label) for status in available
        ]

    def clean(self):
        cleaned_data = super().clean()
        status = cleaned_data.get("status")
        reason = (cleaned_data.get("decision_reason") or "").strip()
        if "decision_reason" in cleaned_data:
            cleaned_data["decision_reason"] = reason
        if status in REASON_REQUIRED_STATUSES and not reason:
            self.add_error(
                "decision_reason",
                f"A reason is required when marking an application "
                f"{ApplicationStatus(status).label.lower()}.",
            )
        return cleaned_data

class CheckStatusReviewForm(forms.Form):
    status = forms.ChoiceField(choices=CheckStatus.choices)
    note = forms.CharField(widget=forms.Textarea, required=False)
