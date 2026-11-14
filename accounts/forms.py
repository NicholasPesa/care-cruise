from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import EmployeeApplication, User


class RegistrationForm(UserCreationForm):
    """Public registration always creates a customer; no role field is exposed or honoured."""
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email", "first_name", "last_name")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError("An account already uses this email address.")
        return email


class EmployeeRegistrationForm(RegistrationForm):
    job_title = forms.CharField(max_length=60)
    employee_code = forms.CharField(max_length=20, help_text="Reference supplied by CARE HR; verified by an administrator.")
    justification = forms.CharField(max_length=300, required=False, widget=forms.Textarea(attrs={"rows": 3}))


class ApplicationReviewForm(forms.Form):
    decision = forms.ChoiceField(choices=[(EmployeeApplication.APPROVED, "Approve"), (EmployeeApplication.REJECTED, "Reject")])
    review_note = forms.CharField(max_length=200, required=False)
