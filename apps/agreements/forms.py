from django import forms

from apps.students.models import Document, Student

from .models import Inspection, InspectionItem, InspectionKind, ItemCondition, RightToRentCheck


class AgreementCreateForm(forms.Form):
    occupants = forms.ModelMultipleChoiceField(
        queryset=Student.objects.select_related("user").order_by("user__email"),
        required=False,
        help_text="The booking student is always included.",
        widget=forms.CheckboxSelectMultiple,
    )


class InspectionForm(forms.ModelForm):
    class Meta:
        model = Inspection
        fields = ("inspected_at", "keys_count", "access_card_ref", "instructions", "comments")
        widgets = {
            "inspected_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "instructions": forms.Textarea(attrs={"rows": 3}),
            "comments": forms.Textarea(attrs={"rows": 4}),
        }


class InspectionItemForm(forms.Form):
    item_name = forms.CharField(max_length=100, required=False)
    item_condition = forms.ChoiceField(choices=(("", "---------"), *ItemCondition.choices), required=False)
    comment = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    photo_path = forms.CharField(max_length=500, required=False)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("item_name") and not cleaned.get("item_condition"):
            self.add_error("item_condition", "Select a condition for this item.")
        if cleaned.get("item_condition") and not cleaned.get("item_name"):
            self.add_error("item_name", "Enter a name for this item.")
        return cleaned


class InspectionKindForm(forms.Form):
    kind = forms.ChoiceField(choices=InspectionKind.choices)


class RightToRentCheckForm(forms.ModelForm):
    class Meta:
        model = RightToRentCheck
        fields = ("student", "check_date", "method", "result", "evidence")
        widgets = {"check_date": forms.DateInput(attrs={"type": "date"})}

    def __init__(self, *args, agreement=None, **kwargs):
        super().__init__(*args, **kwargs)
        if agreement is not None:
            occupant_ids = agreement.occupants.values_list("student_id", flat=True)
            self.fields["student"].queryset = Student.objects.filter(
                pk__in=occupant_ids
            ).select_related("user")
            self.fields["evidence"].queryset = Document.objects.filter(
                student_id__in=occupant_ids
            ).order_by("-uploaded_at")
        self.fields["evidence"].required = False
