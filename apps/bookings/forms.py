from django import forms

from apps.properties.models import Accommodation


class OfferForm(forms.Form):
    accommodation = forms.ModelChoiceField(
        queryset=Accommodation.objects.select_related(
            "floor__building__residence", "type"
        ).order_by("code")
    )
    start_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    end_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    expires_in_days = forms.IntegerField(min_value=1, max_value=90, initial=7)

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get("start_date")
        end = cleaned_data.get("end_date")
        if start and end and end <= start:
            self.add_error("end_date", "End date must be after start date.")
        return cleaned_data
