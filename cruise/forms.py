"""Validated Django forms for the customer booking workflow. Services re-validate everything."""
import uuid
from datetime import date
from decimal import Decimal

from django import forms
from django.conf import settings

GENDERS = [("Male", "Male"), ("Female", "Female"), ("Unknown", "Prefer not to say")]


class PassengerForm(forms.Form):
    first_name = forms.CharField(max_length=30)
    last_name = forms.CharField(max_length=30)
    birth_date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    gender = forms.ChoiceField(choices=GENDERS)
    nationality = forms.CharField(max_length=30)
    email = forms.EmailField(max_length=50, required=False)
    phone = forms.CharField(max_length=20, required=False)
    street = forms.CharField(max_length=50)
    city = forms.CharField(max_length=30)
    state = forms.CharField(max_length=30, required=False)
    postal_code = forms.CharField(max_length=10, required=False)
    country = forms.CharField(max_length=30)
    stateroom_number = forms.TypedChoiceField(coerce=int, choices=[], label="Stateroom")

    def __init__(self, *args, rooms=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stateroom_number"].choices = [(int(r["number"]), f'Room {int(r["number"])} · {r["type_name"]} · {r["location"]}') for r in rooms]

    def has_changed(self):
        """A blank extra row (only default select values) counts as empty and is skipped."""
        return any((self.data.get(self.add_prefix(name)) or "").strip() for name in ("first_name", "last_name", "birth_date", "email", "street"))

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if value > date.today():
            raise forms.ValidationError("Birth date cannot be in the future.")
        if value.year < 1900:
            raise forms.ValidationError("Enter a plausible birth date.")
        return value


class BasePassengerFormSet(forms.BaseFormSet):
    def __init__(self, *args, rooms=(), **kwargs):
        self.rooms = rooms
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        return {"rooms": self.rooms}


PassengerFormSet = forms.formset_factory(PassengerForm, formset=BasePassengerFormSet, extra=1, min_num=1,
                                         validate_min=True, max_num=settings.CARE_MAX_PASSENGERS_PER_BOOKING, validate_max=True)


class RoomCheckboxes(forms.CheckboxSelectMultiple):
    """Booked rooms stay in the choice list (so a duplicate submission can be replayed by the
    service instead of failing validation) but are rendered disabled."""
    def __init__(self, *args, taken=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.taken = set(taken)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value in self.taken:
            option["attrs"]["disabled"] = True
        return option


def room_label(r):
    return f'Room {int(r["number"])} · {r["type_name"]} · {r["location"]} · {int(r["beds"])} beds · ${r["rate"]}/person/night' + ("" if r["available"] else " · booked")


class BookingForm(forms.Form):
    group_type = forms.ChoiceField(choices=[(g, g) for g in settings.CARE_GROUP_TYPES])
    rooms = forms.TypedMultipleChoiceField(coerce=int, choices=[], label="Staterooms")
    request_id = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, rooms=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rooms"].choices = [(int(r["number"]), room_label(r)) for r in rooms]
        self.fields["rooms"].widget = RoomCheckboxes(taken=[int(r["number"]) for r in rooms if not r["available"]])
        self.fields["rooms"].widget.choices = self.fields["rooms"].choices
        if not self.is_bound:
            self.fields["request_id"].initial = uuid.uuid4().hex

    def clean_request_id(self):
        value = self.cleaned_data["request_id"]
        if not value.isalnum() or len(value) != 32:
            raise forms.ValidationError("Invalid request identifier; reload the page.")
        return value


class PaymentForm(forms.Form):
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_digits=8, decimal_places=2)
    method = forms.ChoiceField(choices=[(m, m) for m in settings.CARE_PAYMENT_METHODS])
    request_id = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["request_id"].initial = uuid.uuid4().hex

    clean_request_id = BookingForm.clean_request_id


class PackagePurchaseForm(forms.Form):
    passenger_id = forms.TypedChoiceField(coerce=int, choices=[])
    package_id = forms.TypedChoiceField(coerce=int, choices=[])

    def __init__(self, *args, passengers=(), packages=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["passenger_id"].choices = [(int(p["id"]), f'{p["first_name"]} {p["last_name"]}') for p in passengers]
        self.fields["package_id"].choices = [(int(p["id"]), f'{p["name"]} · ${p["price"]} {"per night" if p["basis"] == "PER_NIGHT" else "per trip"} · age {int(p["min_age"])}+') for p in packages]


class AddRoomForm(forms.Form):
    stateroom_number = forms.TypedChoiceField(coerce=int, choices=[], label="Stateroom")

    def __init__(self, *args, rooms=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stateroom_number"].choices = [
            (int(r["number"]), f'Room {int(r["number"])} · {r["type_name"]} · {r["location"]} · {int(r["beds"])} beds · ${r["rate"]}/person/night')
            for r in rooms if r["available"]]


class BookingSearchForm(forms.Form):
    trip_id = forms.IntegerField(required=False, min_value=1, max_value=999999)
    group_number = forms.IntegerField(required=False, min_value=1, max_value=9999)
    name = forms.CharField(required=False, max_length=50, label="Passenger name or email")
