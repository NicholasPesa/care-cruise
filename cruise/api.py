"""Small REST-style JSON endpoints that reuse the same services and authorization as the HTML pages."""
import json
from decimal import Decimal
from datetime import date, datetime

from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import analytics, repository, reports, services


def _json(data, status=200):
    def default(o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        return str(o)
    return JsonResponse(data, status=status, safe=False, json_dumps_params={"default": default})


def _auth(request, staff=False):
    if not request.user.is_authenticated:
        return _json({"error": "Authentication required."}, 401)
    if staff and not request.user.is_staff:
        return _json({"error": "Employee access required."}, 403)
    return None


@require_GET
def trips(request):
    query = request.GET.get("q", "").strip()[:100]
    return _json({"trips": repository.list_trips(query)})


@require_GET
def trip(request, trip_id):
    found = repository.get_trip(trip_id)
    if found is None:
        return _json({"error": "Trip not found."}, 404)
    return _json({"trip": found, "stops": repository.itinerary(trip_id), "rooms": repository.trip_rooms(trip_id)})


@require_GET
def my_bookings(request):
    denied = _auth(request)
    if denied:
        return denied
    return _json({"bookings": repository.my_bookings(request.user.pk)})


@require_GET
def booking(request, trip_id, group_number):
    denied = _auth(request)
    if denied:
        return denied
    group = repository.get_group(trip_id, group_number)
    if group is None:
        return _json({"error": "Booking not found."}, 404)
    try:
        services.require_access(request.user, {"OWNER_USER_ID": group["owner_id"]})
    except services.ServiceError as exc:
        return _json({"error": exc.message}, exc.status)
    trip = repository.get_trip(trip_id)
    with services.connection.cursor() as cursor:
        bill = services.compute_bill(cursor, {"TRIP_ID": trip_id, "START_DATETIME": trip["starts"], "END_DATETIME": trip["ends"]}, group_number)
    return _json({"booking": group, "passengers": repository.group_passengers(trip_id, group_number),
                  "rooms": repository.group_rooms(trip_id, group_number), "payments": repository.group_payments(trip_id, group_number), "bill": bill})


@require_POST
def payments(request, trip_id, group_number):
    """POST {"amount": "100.00", "method": "Credit card", "request_id": "<32 hex>"}; CSRF token required."""
    denied = _auth(request)
    if denied:
        return denied
    try:
        body = json.loads(request.body or b"{}")
    except ValueError:
        return _json({"error": "Invalid JSON."}, 400)
    try:
        pid, replayed = services.record_payment(request.user, trip_id, group_number, body.get("amount"), body.get("method"), str(body.get("request_id") or "")[:64])
    except services.ServiceError as exc:
        return _json({"error": exc.message}, exc.status)
    return _json({"payment_id": pid, "replayed": replayed}, 200 if replayed else 201)


@require_GET
def report(request, key):
    denied = _auth(request, staff=True)
    if denied:
        return denied
    if key not in reports.REPORTS:
        return _json({"error": "Unknown report."}, 404)
    result = reports.run(key)
    return _json({"key": key, "title": result["title"], "question": result["question"], "columns": result["columns"], "rows": [list(r) for r in result["rows"]]})


@require_GET
def analytics_data(request):
    # data for the Dashboard page, only staff can access it for auth aiming
    denied = _auth(request, staff=True)
    if denied:
        return denied
    return _json(analytics.dashboard())
