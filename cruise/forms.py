# Django forms for the customer booking pages.
# The forms check the input first; services.py checks everything again before saving.
import uuid
from datetime import date
from decimal import Decimal

from django import forms
from django.conf import settings

GENDERS = [("Male", "Male"), ("Female", "Female"), ("Unknown", "Prefer not to say")]


def room_label(r):
    # e.g. "Room 101 · Suite · Forward · 2 beds · $150/person/night"
    label = f'Room {int(r["number"])} · {r["type_name"]} · {r["location"]} · {int(r["beds"])} beds · ${r["rate"]}/person/night'
    if not r["available"]:
        label += " · booked"
    return label


def new_request_id():
    # random id put in a hidden field, used to detect a form that is submitted twice
    return uuid.uuid4().hex


def check_request_id(value):
    # a request id from new_request_id() is always 32 letters/digits
    if not value.isalnum() or len(value) != 32:
        raise forms.ValidationError("Invalid request identifier; reload the page.")
    return value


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
        choices = []
        for r in rooms:
            choices.append((int(r["number"]), f'Room {int(r["number"])} · {r["type_name"]} · {r["location"]}'))
        self.fields["stateroom_number"].choices = choices

    def has_changed(self):
        # An extra passenger row where the user typed nothing is treated as empty and skipped.
        # (Only these text fields count - the dropdowns always have a default value.)
        for name in ("first_name", "last_name", "birth_date", "email", "street"):
            value = self.data.get(self.add_prefix(name)) or ""
            if value.strip():
                return True
        return False

    def clean_birth_date(self):
        value = self.cleaned_data["birth_date"]
        if value > date.today():
            raise forms.ValidationError("Birth date cannot be in the future.")
        if value.year < 1900:
            raise forms.ValidationError("Enter a plausible birth date.")
        return value


# several PassengerForms on one page (the booking page).
# Create it with form_kwargs={"rooms": rooms} so every passenger form gets the room list.
PassengerFormSet = forms.formset_factory(PassengerForm, extra=1, min_num=1, validate_min=True,
                                         max_num=settings.CARE_MAX_PASSENGERS_PER_BOOKING, validate_max=True)


class RoomCheckboxes(forms.CheckboxSelectMultiple):
    # Checkboxes for the rooms where already booked rooms are shown but disabled.
    # (Booked rooms stay valid choices so a double-submitted form can still be recognised by services.py.)
    def __init__(self, *args, taken=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.taken = set(taken)

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value in self.taken:
            option["attrs"]["disabled"] = True
        return option


class BookingForm(forms.Form):
    group_type = forms.ChoiceField(choices=[(g, g) for g in settings.CARE_GROUP_TYPES])
    rooms = forms.TypedMultipleChoiceField(coerce=int, choices=[], label="Staterooms")
    request_id = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, rooms=(), **kwargs):
        super().__init__(*args, **kwargs)
        choices = [(int(r["number"]), room_label(r)) for r in rooms]
        taken = [int(r["number"]) for r in rooms if not r["available"]]
        self.fields["rooms"].choices = choices
        self.fields["rooms"].widget = RoomCheckboxes(taken=taken)
        self.fields["rooms"].widget.choices = choices
        if not self.is_bound:   # new empty form -> new request id
            self.fields["request_id"].initial = new_request_id()

    def clean_request_id(self):
        return check_request_id(self.cleaned_data["request_id"])


class PaymentForm(forms.Form):
    amount = forms.DecimalField(min_value=Decimal("0.01"), max_digits=8, decimal_places=2)
    method = forms.ChoiceField(choices=[(m, m) for m in settings.CARE_PAYMENT_METHODS])
    request_id = forms.CharField(widget=forms.HiddenInput, max_length=64)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["request_id"].initial = new_request_id()

    def clean_request_id(self):
        return check_request_id(self.cleaned_data["request_id"])


class PackagePurchaseForm(forms.Form):
    passenger_id = forms.TypedChoiceField(coerce=int, choices=[])
    package_id = forms.TypedChoiceField(coerce=int, choices=[])

    def __init__(self, *args, passengers=(), packages=(), **kwargs):
        super().__init__(*args, **kwargs)
        passenger_choices = []
        for p in passengers:
            passenger_choices.append((int(p["id"]), f'{p["first_name"]} {p["last_name"]}'))
        package_choices = []
        for p in packages:
            basis = "per night" if p["basis"] == "PER_NIGHT" else "per trip"
            package_choices.append((int(p["id"]), f'{p["name"]} · ${p["price"]} {basis} · age {int(p["min_age"])}+'))
        self.fields["passenger_id"].choices = passenger_choices
        self.fields["package_id"].choices = package_choices


class AddRoomForm(forms.Form):
    stateroom_number = forms.TypedChoiceField(coerce=int, choices=[], label="Stateroom")

    def __init__(self, *args, rooms=(), **kwargs):
        super().__init__(*args, **kwargs)
        # only rooms that are still free
        self.fields["stateroom_number"].choices = [(int(r["number"]), room_label(r)) for r in rooms if r["available"]]


class BookingSearchForm(forms.Form):
    trip_id = forms.IntegerField(required=False, min_value=1, max_value=999999)
    group_number = forms.IntegerField(required=False, min_value=1, max_value=9999)
    name = forms.CharField(required=False, max_length=50, label="Passenger name or email")
