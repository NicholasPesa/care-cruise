# Public pages (trips, catalog) and the customer booking pages. Staff pages are in staff_views.py.
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import forms, repository, services


def home(request):
    # the next departure is shown big, then up to 8 more upcoming trips
    upcoming = repository.list_trips(upcoming_only=True)
    lead = upcoming[0] if upcoming else None
    return render(request, "cruise/home.html", {"lead": lead, "others": upcoming[1:9]})


def room_groups(rooms, selected=()):
    # Group the rooms of a trip by stateroom type, for the room list on the page.
    # Also marks which rooms are selected and which are still available.
    selected_numbers = [int(s) for s in selected]
    groups = []
    by_type = {}   # type name -> group
    for r in rooms:
        number = int(r["number"])
        room = dict(r)
        room["number"] = number
        room["selected"] = number in selected_numbers
        room["available"] = bool(r["available"])

        type_name = r["type_name"]
        if type_name not in by_type:
            group = {"type_name": type_name, "sqft": r["sqft"], "beds": int(r["beds"]), "bathrooms": r["bathrooms"],
                     "balconies": r["balconies"], "rooms": [], "free": 0}
            by_type[type_name] = group
            groups.append(group)
        by_type[type_name]["rooms"].append(room)
        if room["available"]:
            by_type[type_name]["free"] += 1
    return groups


def trips(request):
    query = request.GET.get("q", "").strip()[:100]
    upcoming = request.GET.get("when", "upcoming") != "all"
    trip_list = repository.list_trips(query, upcoming_only=upcoming)
    return render(request, "cruise/trips.html", {"trips": trip_list, "query": query, "upcoming": upcoming})


def trip_detail(request, trip_id):
    trip = repository.get_trip(trip_id)
    if trip is None:
        raise Http404("Trip not found.")
    rooms = repository.trip_rooms(trip_id)
    return render(request, "cruise/trip_detail.html", {
        "trip": trip,
        "stops": repository.itinerary(trip_id),
        "restaurants": repository.trip_restaurants(trip_id),
        "activities": repository.trip_activities(trip_id),
        "rooms": rooms,
        "room_groups": room_groups(rooms),
        "packages": repository.packages(),
    })


def catalog(request):
    return render(request, "cruise/catalog.html", {"types": repository.stateroom_types(), "packages": repository.packages()})


# ----------------------------------------------------------------- create a booking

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
    formset = forms.PassengerFormSet(request.POST or None, form_kwargs={"rooms": rooms}, prefix="p")

    if request.method == "POST" and form.is_valid() and formset.is_valid():
        # skip empty / deleted passenger rows
        passengers = []
        for f in formset.forms:
            if f.cleaned_data and not f.cleaned_data.get("DELETE"):
                passengers.append(f.cleaned_data)
        try:
            t, g, replayed = services.create_booking(request.user, trip_id, form.cleaned_data["group_type"],
                                                     form.cleaned_data["rooms"], passengers,
                                                     form.cleaned_data["request_id"])
        except services.ServiceError as exc:
            messages.error(request, exc.message)
        else:
            if replayed:
                messages.success(request, "Booking already recorded.")
            else:
                messages.success(request, f"Booking created: trip {t}, group {g}.")
            return redirect("booking_detail", trip_id=t, group_number=g)

    # keep the rooms the user ticked when the form is shown again with errors
    selected = []
    if form.is_bound:
        for v in form["rooms"].value() or []:
            if str(v).isdigit():
                selected.append(v)
    return render(request, "cruise/book.html", {
        "trip": trip, "form": form, "formset": formset, "available": available,
        "room_groups": room_groups(rooms, selected),
        "fare_min_age": services.settings.CARE_FARE_MIN_AGE,
    })


# ----------------------------------------------------------------- the customer's own bookings

def _load_booking(request, trip_id, group_number):
    # get the booking, or 404 if it doesn't exist or belongs to someone else
    group = repository.get_group(trip_id, group_number)
    if group is None:
        raise Http404("Booking not found.")
    try:
        services.require_access(request.user, {"OWNER_USER_ID": group["owner_id"]})
    except services.NotFound:
        raise Http404("Booking not found.")
    return group


def _back_to_booking(trip_id, group_number):
    return redirect("booking_detail", trip_id=trip_id, group_number=group_number)


@login_required
def my_bookings(request):
    return render(request, "cruise/my_bookings.html", {"bookings": repository.my_bookings(request.user.pk)})


@login_required
def booking_detail(request, trip_id, group_number):
    group = _load_booking(request, trip_id, group_number)
    trip = repository.get_trip(trip_id)
    passengers = repository.group_passengers(trip_id, group_number)
    with services.connection.cursor() as cursor:
        trip_row = {"TRIP_ID": trip_id, "START_DATETIME": trip["starts"], "END_DATETIME": trip["ends"]}
        bill = services.compute_bill(cursor, trip_row, group_number)

    # suggest paying the remaining balance
    amount = None
    if bill["balance"] > 0:
        amount = bill["balance"]

    context = {
        "group": group,
        "trip": trip,
        "passengers": passengers,
        "rooms": repository.group_rooms(trip_id, group_number),
        "payments": repository.group_payments(trip_id, group_number),
        "bill": bill,
        "locked": bill["payment_count"] > 0,
        "history": repository.passenger_history(trip_id, group_number),
        "payment_form": forms.PaymentForm(initial={"amount": amount}),
        "package_form": forms.PackagePurchaseForm(passengers=passengers, packages=repository.packages()),
        "room_form": forms.AddRoomForm(rooms=repository.trip_rooms(trip_id)),
    }
    return render(request, "cruise/booking_detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def passenger_form(request, trip_id, group_number, passenger_id=None):
    # add a passenger (passenger_id is None) or edit one
    _load_booking(request, trip_id, group_number)
    rooms = repository.group_rooms(trip_id, group_number)
    initial = None
    if passenger_id is not None:
        initial = repository.get_passenger(trip_id, group_number, passenger_id)
        if initial is None:
            raise Http404("Passenger not found.")
        if initial["stateroom_number"] is not None:
            initial["stateroom_number"] = int(initial["stateroom_number"])

    form = forms.PassengerForm(request.POST or None, initial=initial, rooms=rooms)
    if request.method == "POST" and form.is_valid():
        try:
            if passenger_id is None:
                services.add_passenger(request.user, trip_id, group_number, form.cleaned_data)
                messages.success(request, "Passenger added.")
            else:
                services.update_passenger(request.user, trip_id, group_number, passenger_id, form.cleaned_data)
                messages.success(request, "Passenger updated.")
            return _back_to_booking(trip_id, group_number)
        except services.ServiceError as exc:
            messages.error(request, exc.message)

    locked = len(repository.group_payments(trip_id, group_number)) > 0
    return render(request, "cruise/passenger_form.html", {
        "form": form, "trip_id": trip_id, "group_number": group_number,
        "editing": passenger_id is not None, "locked": locked, "trip": repository.get_trip(trip_id),
    })


# The views below are the buttons on the booking page (all POST).
# Each one checks access, calls the service and goes back to the booking page with a message.

@login_required
@require_POST
def delete_passenger(request, trip_id, group_number, passenger_id):
    _load_booking(request, trip_id, group_number)
    try:
        services.delete_passenger(request.user, trip_id, group_number, passenger_id)
        messages.success(request, "Passenger removed.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def add_room(request, trip_id, group_number):
    form = forms.AddRoomForm(request.POST, rooms=repository.trip_rooms(trip_id))
    if not form.is_valid():
        messages.error(request, "Choose an available stateroom.")
        return _back_to_booking(trip_id, group_number)
    _load_booking(request, trip_id, group_number)
    try:
        services.add_room(request.user, trip_id, group_number, form.cleaned_data["stateroom_number"])
        messages.success(request, "Stateroom added.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def remove_room(request, trip_id, group_number, stateroom_number):
    _load_booking(request, trip_id, group_number)
    try:
        services.remove_room(request.user, trip_id, group_number, stateroom_number)
        messages.success(request, "Stateroom removed.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def buy_package(request, trip_id, group_number):
    form = forms.PackagePurchaseForm(request.POST, passengers=repository.group_passengers(trip_id, group_number),
                                     packages=repository.packages())
    if not form.is_valid():
        messages.error(request, "Choose a passenger and a package.")
        return _back_to_booking(trip_id, group_number)
    _load_booking(request, trip_id, group_number)
    try:
        services.purchase_package(request.user, trip_id, group_number,
                                  form.cleaned_data["passenger_id"], form.cleaned_data["package_id"])
        messages.success(request, "Package added.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def remove_package(request, trip_id, group_number, passenger_id, package_id):
    _load_booking(request, trip_id, group_number)
    try:
        services.remove_package(request.user, trip_id, group_number, passenger_id, package_id)
        messages.success(request, "Package removed.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def pay(request, trip_id, group_number):
    _load_booking(request, trip_id, group_number)
    form = forms.PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a positive amount and a payment method.")
        return _back_to_booking(trip_id, group_number)
    try:
        pid, replayed = services.record_payment(request.user, trip_id, group_number, form.cleaned_data["amount"],
                                                form.cleaned_data["method"], form.cleaned_data["request_id"])
        if replayed:
            messages.success(request, f"Payment #{pid} was already recorded (simulated, no card was charged).")
        else:
            messages.success(request, f"Payment #{pid} recorded (simulated, no card was charged).")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return _back_to_booking(trip_id, group_number)


@login_required
@require_POST
def delete_booking(request, trip_id, group_number):
    _load_booking(request, trip_id, group_number)
    try:
        services.delete_booking(request.user, trip_id, group_number)
        messages.success(request, f"Booking trip {trip_id} group {group_number} was deleted and its staterooms released.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
        return _back_to_booking(trip_id, group_number)
    # staff who deleted it from the staff page go back to the staff booking list
    if request.user.is_staff and request.POST.get("from") == "staff":
        return redirect("staff_bookings")
    return redirect("my_bookings")
