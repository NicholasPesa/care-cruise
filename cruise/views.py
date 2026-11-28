"""Public catalog and customer booking pages. Staff pages live in staff_views.py."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import forms, repository, services


def home(request):
    """Timetable home page: the next departure leads, the other upcoming sailings follow."""
    upcoming = repository.list_trips(upcoming_only=True)
    return render(request, "cruise/home.html", {"lead": upcoming[0] if upcoming else None, "others": upcoming[1:9]})


def room_groups(rooms, selected=()):
    """Group a trip's priced rooms by stateroom type for scanning; flags selected/booked rooms."""
    selected = {int(s) for s in selected}
    groups, index = [], {}
    for r in rooms:
        number = int(r["number"])
        room = {**r, "number": number, "selected": number in selected, "available": bool(r["available"])}
        key = r["type_name"]
        if key not in index:
            index[key] = {"type_name": key, "sqft": r["sqft"], "beds": int(r["beds"]), "bathrooms": r["bathrooms"],
                          "balconies": r["balconies"], "rooms": [], "free": 0}
            groups.append(index[key])
        index[key]["rooms"].append(room)
        index[key]["free"] += 1 if room["available"] else 0
    return groups


def trips(request):
    query = request.GET.get("q", "").strip()[:100]
    upcoming = request.GET.get("when", "upcoming") != "all"
    return render(request, "cruise/trips.html", {"trips": repository.list_trips(query, upcoming_only=upcoming), "query": query, "upcoming": upcoming})


def trip_detail(request, trip_id):
    trip = repository.get_trip(trip_id)
    if trip is None:
        raise Http404("Trip not found.")
    rooms = repository.trip_rooms(trip_id)
    return render(request, "cruise/trip_detail.html", {
        "trip": trip, "stops": repository.itinerary(trip_id), "restaurants": repository.trip_restaurants(trip_id),
        "activities": repository.trip_activities(trip_id), "rooms": rooms, "room_groups": room_groups(rooms),
        "packages": repository.packages()})


def catalog(request):
    return render(request, "cruise/catalog.html", {"types": repository.stateroom_types(), "packages": repository.packages()})


def _service_error(request, exc):
    messages.error(request, exc.message)


# ----------------------------------------------------------------- booking creation

@login_required
@require_http_methods(["GET", "POST"])
def book_trip(request, trip_id):
    trip = repository.get_trip(trip_id)
    if trip is None:
        raise Http404("Trip not found.")
    if not trip["bookable"]:
        messages.error(request, "This trip has already departed.")
        return redirect("trip_detail", trip_id=trip_id)
    rooms = repository.trip_rooms(trip_id)
    available = [r for r in rooms if r["available"]]
    form = forms.BookingForm(request.POST or None, rooms=rooms)
    formset = forms.PassengerFormSet(request.POST or None, rooms=rooms, prefix="p")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        passengers = [f.cleaned_data for f in formset.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        try:
            t, g, replayed = services.create_booking(request.user, trip_id, form.cleaned_data["group_type"],
                                                     form.cleaned_data["rooms"], passengers, form.cleaned_data["request_id"])
        except services.ServiceError as exc:
            _service_error(request, exc)
        else:
            messages.success(request, "Booking already recorded." if replayed else f"Booking created: trip {t}, group {g}.")
            return redirect("booking_detail", trip_id=t, group_number=g)
    selected = [v for v in (form["rooms"].value() or []) if str(v).isdigit()] if form.is_bound else []
    return render(request, "cruise/book.html", {"trip": trip, "form": form, "formset": formset, "available": available,
                                                "room_groups": room_groups(rooms, selected),
                                                "fare_min_age": services.settings.CARE_FARE_MIN_AGE})


# ----------------------------------------------------------------- owned bookings

def _load_booking(request, trip_id, group_number):
    group = repository.get_group(trip_id, group_number)
    if group is None:
        raise Http404("Booking not found.")
    try:
        services.require_access(request.user, {"OWNER_USER_ID": group["owner_id"]})
    except services.NotFound:
        raise Http404("Booking not found.")
    return group


@login_required
def my_bookings(request):
    return render(request, "cruise/my_bookings.html", {"bookings": repository.my_bookings(request.user.pk)})


@login_required
def booking_detail(request, trip_id, group_number):
    group = _load_booking(request, trip_id, group_number)
    trip = repository.get_trip(trip_id)
    passengers = repository.group_passengers(trip_id, group_number)
    with services.connection.cursor() as cursor:
        bill = services.compute_bill(cursor, {"TRIP_ID": trip_id, "START_DATETIME": trip["starts"], "END_DATETIME": trip["ends"]}, group_number)
    context = {
        "group": group, "trip": trip, "passengers": passengers, "rooms": repository.group_rooms(trip_id, group_number),
        "payments": repository.group_payments(trip_id, group_number), "bill": bill, "locked": bill["payment_count"] > 0,
        "history": repository.passenger_history(trip_id, group_number),
        "payment_form": forms.PaymentForm(initial={"amount": bill["balance"] if bill["balance"] > 0 else None}),
        "package_form": forms.PackagePurchaseForm(passengers=passengers, packages=repository.packages()),
        "room_form": forms.AddRoomForm(rooms=repository.trip_rooms(trip_id)),
    }
    return render(request, "cruise/booking_detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def passenger_form(request, trip_id, group_number, passenger_id=None):
    _load_booking(request, trip_id, group_number)
    rooms = repository.group_rooms(trip_id, group_number)
    initial = None
    if passenger_id is not None:
        initial = repository.get_passenger(trip_id, group_number, passenger_id)
        if initial is None:
            raise Http404("Passenger not found.")
        initial["stateroom_number"] = int(initial["stateroom_number"]) if initial["stateroom_number"] is not None else None
    form = forms.PassengerForm(request.POST or None, initial=initial, rooms=rooms)
    if request.method == "POST" and form.is_valid():
        try:
            if passenger_id is None:
                services.add_passenger(request.user, trip_id, group_number, form.cleaned_data)
                messages.success(request, "Passenger added.")
            else:
                services.update_passenger(request.user, trip_id, group_number, passenger_id, form.cleaned_data)
                messages.success(request, "Passenger updated.")
            return redirect("booking_detail", trip_id=trip_id, group_number=group_number)
        except services.ServiceError as exc:
            _service_error(request, exc)
    locked = bool(repository.group_payments(trip_id, group_number))
    return render(request, "cruise/passenger_form.html", {"form": form, "trip_id": trip_id, "group_number": group_number,
                                                          "editing": passenger_id is not None, "locked": locked,
                                                          "trip": repository.get_trip(trip_id)})


def _action(request, trip_id, group_number, call, success):
    _load_booking(request, trip_id, group_number)
    try:
        call()
        messages.success(request, success)
    except services.ServiceError as exc:
        _service_error(request, exc)
    return redirect("booking_detail", trip_id=trip_id, group_number=group_number)


@login_required
@require_POST
def delete_passenger(request, trip_id, group_number, passenger_id):
    return _action(request, trip_id, group_number, lambda: services.delete_passenger(request.user, trip_id, group_number, passenger_id), "Passenger removed.")


@login_required
@require_POST
def add_room(request, trip_id, group_number):
    form = forms.AddRoomForm(request.POST, rooms=repository.trip_rooms(trip_id))
    if not form.is_valid():
        messages.error(request, "Choose an available stateroom.")
        return redirect("booking_detail", trip_id=trip_id, group_number=group_number)
    return _action(request, trip_id, group_number, lambda: services.add_room(request.user, trip_id, group_number, form.cleaned_data["stateroom_number"]), "Stateroom added.")


@login_required
@require_POST
def remove_room(request, trip_id, group_number, stateroom_number):
    return _action(request, trip_id, group_number, lambda: services.remove_room(request.user, trip_id, group_number, stateroom_number), "Stateroom removed.")


@login_required
@require_POST
def buy_package(request, trip_id, group_number):
    form = forms.PackagePurchaseForm(request.POST, passengers=repository.group_passengers(trip_id, group_number), packages=repository.packages())
    if not form.is_valid():
        messages.error(request, "Choose a passenger and a package.")
        return redirect("booking_detail", trip_id=trip_id, group_number=group_number)
    return _action(request, trip_id, group_number, lambda: services.purchase_package(request.user, trip_id, group_number, form.cleaned_data["passenger_id"], form.cleaned_data["package_id"]), "Package added.")


@login_required
@require_POST
def remove_package(request, trip_id, group_number, passenger_id, package_id):
    return _action(request, trip_id, group_number, lambda: services.remove_package(request.user, trip_id, group_number, passenger_id, package_id), "Package removed.")


@login_required
@require_POST
def pay(request, trip_id, group_number):
    _load_booking(request, trip_id, group_number)
    form = forms.PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a positive amount and a payment method.")
        return redirect("booking_detail", trip_id=trip_id, group_number=group_number)
    try:
        pid, replayed = services.record_payment(request.user, trip_id, group_number, form.cleaned_data["amount"], form.cleaned_data["method"], form.cleaned_data["request_id"])
        messages.success(request, f"Payment #{pid} {'was already recorded' if replayed else 'recorded'} (simulated, no card was charged).")
    except services.ServiceError as exc:
        _service_error(request, exc)
    return redirect("booking_detail", trip_id=trip_id, group_number=group_number)


@login_required
@require_POST
def delete_booking(request, trip_id, group_number):
    _load_booking(request, trip_id, group_number)
    try:
        services.delete_booking(request.user, trip_id, group_number)
        messages.success(request, f"Booking trip {trip_id} group {group_number} was deleted and its staterooms released.")
    except services.ServiceError as exc:
        _service_error(request, exc)
        return redirect("booking_detail", trip_id=trip_id, group_number=group_number)
    return redirect("staff_bookings" if request.user.is_staff and request.POST.get("from") == "staff" else "my_bookings")
