from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import (
    Application,
    ApplicationChoice,
    ApplicationStatus,
    CheckStatus,
    Guarantor,
    Student,
)


User = get_user_model()


from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import (
    Application,
    ApplicationChoice,
    ApplicationStatus,
    CheckStatus,
    Guarantor,
    Student,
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
    doc_type = forms.CharField(
        max_length=100,
        help_text="e.g. Passport, Student ID, Proof of Enrolment, Guarantor ID",
    )
    file = forms.FileField()


class ApplicationDecisionForm(forms.Form):
    status = forms.ChoiceField(
        choices=[
            (ApplicationStatus.UNDER_REVIEW, "Under review"),
            (ApplicationStatus.INCOMPLETE, "Incomplete"),
            (ApplicationStatus.ACCEPTED, "Accepted"),
            (ApplicationStatus.REJECTED, "Rejected"),
            (ApplicationStatus.WAIT_LISTED, "Wait-listed"),
        ]
    )
    decision_reason = forms.CharField(widget=forms.Textarea, required=False)
    officer_notes = forms.CharField(widget=forms.Textarea, required=False)


class CheckStatusReviewForm(forms.Form):
    status = forms.ChoiceField(choices=CheckStatus.choices)
    note = forms.CharField(widget=forms.Textarea, required=False)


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
    doc_type = forms.CharField(
        max_length=100,
        help_text="e.g. Passport, Student ID, Proof of Enrolment, Guarantor ID",
    )
    file = forms.FileField()


class ApplicationDecisionForm(forms.Form):
    status = forms.ChoiceField(
        choices=[
            (ApplicationStatus.UNDER_REVIEW, "Under review"),
            (ApplicationStatus.INCOMPLETE, "Incomplete"),
            (ApplicationStatus.ACCEPTED, "Accepted"),
            (ApplicationStatus.REJECTED, "Rejected"),
            (ApplicationStatus.WAIT_LISTED, "Wait-listed"),
        ]
    )
    decision_reason = forms.CharField(widget=forms.Textarea, required=False)
    officer_notes = forms.CharField(widget=forms.Textarea, required=False)


class CheckStatusReviewForm(forms.Form):
    status = forms.ChoiceField(choices=CheckStatus.choices)
    note = forms.CharField(widget=forms.Textarea, required=False)
