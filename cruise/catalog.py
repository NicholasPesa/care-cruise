"""Table-driven employee CRUD for the submitted catalog tables.

Every table and column name below is a constant from this module (never user input), so the
generated SQL only ever binds *values* through parameters. Composite primary keys are preserved.
"""
from datetime import datetime
from decimal import Decimal

from django import forms
from django.db import connection, transaction

from . import services


class Field:
    def __init__(self, name, kind, label=None, required=True, max_length=None, choices=None, fk=None,
                 min_value=None, max_value=None, help_text=""):
        self.name, self.kind, self.label = name, kind, label or name.replace("_", " ").title()
        self.required, self.max_length, self.choices, self.fk = required, max_length, choices, fk
        self.min_value, self.max_value, self.help_text = min_value, max_value, help_text

    def form_field(self, editable=True):
        common = {"label": self.label, "required": self.required, "help_text": self.help_text, "disabled": not editable}
        if self.fk:
            table, pk, label_col = self.fk
            with connection.cursor() as c:
                c.execute(f"SELECT `{pk}`, `{label_col}` FROM `{table}` ORDER BY `{pk}`")
                options = [(str(int(r[0])), f"{int(r[0])} · {r[1]}") for r in c.fetchall()]
            return forms.ChoiceField(choices=options, **common)
        if self.choices:
            return forms.ChoiceField(choices=[(c, c) for c in self.choices], **common)
        if self.kind == "int":
            return forms.IntegerField(min_value=self.min_value, max_value=self.max_value, **common)
        if self.kind == "decimal":
            return forms.DecimalField(max_digits=8, decimal_places=2, min_value=self.min_value, **common)
        if self.kind == "date":
            return forms.DateField(widget=forms.DateInput(attrs={"type": "date"}), **common)
        if self.kind == "datetime":
            return forms.DateTimeField(widget=forms.DateTimeInput(attrs={"type": "datetime-local"}), input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"], **common)
        if self.kind == "time":
            return forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}), **common)
        return forms.CharField(max_length=self.max_length, **common)


class TableSpec:
    def __init__(self, key, table, label, pk, fields, dependents=(), validate=None, lock_schedule=False, order=None):
        self.key, self.table, self.label, self.pk, self.fields = key, table, label, pk, fields
        self.dependents, self.validate, self.lock_schedule = dependents, validate, lock_schedule
        self.order = order or pk
        self.columns = [f.name for f in fields]

    def form_class(self, editing):
        attrs = {f.name: f.form_field(editable=not (editing and f.name in self.pk)) for f in self.fields}
        return type(f"{self.key.title()}Form", (forms.Form,), attrs)

    def list_rows(self, limit=500):
        cols = ", ".join(f"`{c}`" for c in self.columns)
        order = ", ".join(f"`{c}`" for c in self.order)
        with connection.cursor() as c:
            c.execute(f"SELECT {cols} FROM `{self.table}` ORDER BY {order} LIMIT %s", [limit])
            return [dict(zip(self.columns, r)) for r in c.fetchall()]

    def pk_where(self):
        return " AND ".join(f"`{c}`=%s" for c in self.pk)

    def get(self, pk_values):
        cols = ", ".join(f"`{c}`" for c in self.columns)
        with connection.cursor() as c:
            c.execute(f"SELECT {cols} FROM `{self.table}` WHERE {self.pk_where()}", pk_values)
            row = c.fetchone()
        return dict(zip(self.columns, row)) if row else None

    def create(self, data):
        def work(cursor):
            if self.lock_schedule:
                services.lock_schedule(cursor)
            if self.validate:
                self.validate(cursor, data, None)
            cols = ", ".join(f"`{c}`" for c in self.columns)
            marks = ", ".join(["%s"] * len(self.columns))
            cursor.execute(f"SELECT 1 FROM `{self.table}` WHERE {self.pk_where()}", [data[c] for c in self.pk])
            if cursor.fetchone():
                raise services.Conflict("A record with that key already exists.")
            cursor.execute(f"INSERT INTO `{self.table}` ({cols}) VALUES ({marks})", [data[c] for c in self.columns])
        services.run_with_retry(work)

    def update(self, pk_values, data):
        def work(cursor):
            if self.lock_schedule:
                services.lock_schedule(cursor)
            cursor.execute(f"SELECT 1 FROM `{self.table}` WHERE {self.pk_where()} FOR UPDATE", pk_values)
            if not cursor.fetchone():
                raise services.NotFound("Record not found.")
            if self.validate:
                self.validate(cursor, data, pk_values)
            non_pk = [c for c in self.columns if c not in self.pk]
            sets = ", ".join(f"`{c}`=%s" for c in non_pk)
            cursor.execute(f"UPDATE `{self.table}` SET {sets} WHERE {self.pk_where()}", [data[c] for c in non_pk] + list(pk_values))
        services.run_with_retry(work)

    def delete(self, pk_values):
        def work(cursor):
            if self.lock_schedule:
                services.lock_schedule(cursor)
            cursor.execute(f"SELECT 1 FROM `{self.table}` WHERE {self.pk_where()} FOR UPDATE", pk_values)
            if not cursor.fetchone():
                raise services.NotFound("Record not found.")
            blockers = []
            for dep_table, dep_cols, label in self.dependents:
                where = " AND ".join(f"`{c}`=%s" for c in dep_cols)
                cursor.execute(f"SELECT COUNT(*) FROM `{dep_table}` WHERE {where}", pk_values)
                n = cursor.fetchone()[0]
                if n:
                    blockers.append(f"{n} {label}")
            if blockers:
                raise services.ValidationFailed("Cannot delete: this record is still referenced by " + ", ".join(blockers) + ".")
            cursor.execute(f"DELETE FROM `{self.table}` WHERE {self.pk_where()}", pk_values)
        services.run_with_retry(work)


# ---- validation hooks (run inside the transaction; receive the cursor)

def _validate_port(cursor, d, pk_values):
    if (d["COUNTRY"] or "").strip().upper() == "USA" and not (d["STATE"] or "").strip():
        raise services.ValidationFailed("USA ports need a state (submitted CHECK constraint C_PORT_STATE).")


def _validate_trip(cursor, d, pk_values):
    if d["START_PORT_ID"] is None or d["END_PORT_ID"] is None:
        raise services.ValidationFailed("Choose both ports.")
    if pk_values:
        current = services.fetch_one(cursor, "SELECT START_DATETIME, END_DATETIME FROM NTN_TRIP WHERE TRIP_ID=%s", pk_values)
        if current and (current["START_DATETIME"] != d["START_DATETIME"] or current["END_DATETIME"] != d["END_DATETIME"]):
            cursor.execute("SELECT COUNT(*) FROM NTN_PAYMENT WHERE TRIP_ID=%s", pk_values)
            if cursor.fetchone()[0]:
                raise services.ValidationFailed("This trip has paid bookings; its dates are frozen because they change the bill.")
    services.validate_trip_window(cursor, d["TRIP_ID"], d["START_DATETIME"], d["END_DATETIME"], exclude_self=bool(pk_values))


def _validate_trip_port(cursor, d, pk_values):
    trip = services.fetch_one(cursor, "SELECT START_DATETIME, END_DATETIME FROM NTN_TRIP WHERE TRIP_ID=%s", [d["TRIP_ID"]])
    if trip is None:
        raise services.ValidationFailed("Unknown trip.")
    a, dep = d["ARRIVAL_DATETIME"], d["DEPARTURE_DATETIME"]
    if a >= dep:
        raise services.ValidationFailed("The ship must arrive before it departs the stop.")
    if a <= trip["START_DATETIME"] or dep >= trip["END_DATETIME"]:
        raise services.ValidationFailed("Port stops must lie strictly inside the trip window.")
    clash = services.fetch_one(cursor, """SELECT PORT_ID FROM NTN_TRIP_PORT WHERE TRIP_ID=%s AND PORT_ID<>%s
                                          AND ARRIVAL_DATETIME < %s AND DEPARTURE_DATETIME > %s LIMIT 1""",
                               [d["TRIP_ID"], d["PORT_ID"], dep, a])
    if clash:
        raise services.ValidationFailed(f'This stop overlaps the stop at port {int(clash["PORT_ID"])}.')


def _validate_rate(cursor, d, pk_values):
    if Decimal(d["PRICE_PER_NIGHT"]) <= 0:
        raise services.ValidationFailed("Price must be positive.")
    services.lock_trip(cursor, d["TRIP_ID"])
    services.validate_rate_ordering(cursor, d["TRIP_ID"], d["STATEROOM_NUMBER"], Decimal(d["PRICE_PER_NIGHT"]))


def _validate_restaurant(cursor, d, pk_values):
    if d["OPEN_TIME"] == d["CLOSE_TIME"]:
        raise services.ValidationFailed("Opening and closing time cannot be identical (use 00:00–23:59 for 24 hours).")


def _validate_package(cursor, d, pk_values):
    if Decimal(d["PACKAGE_PRICE"]) <= 0:
        raise services.ValidationFailed("Package price must be positive.")


TABLES = {}

def _register(spec):
    TABLES[spec.key] = spec
    return spec

_register(TableSpec("ports", "NTN_PORT", "Ports", ["PORT_ID"], [
    Field("PORT_ID", "int", min_value=1, max_value=999), Field("PORT_NAME", "str", max_length=50), Field("STREET", "str", max_length=50),
    Field("CITY", "str", max_length=30), Field("STATE", "str", max_length=30, required=False, help_text="Required for USA ports."),
    Field("POSTAL_CODE", "str", max_length=10, required=False), Field("COUNTRY", "str", max_length=30),
    Field("NEAREST_AIRPORT", "str", max_length=50), Field("PARKING_SPOTS", "int", min_value=0, max_value=99999)],
    dependents=[("NTN_TRIP", ["START_PORT_ID"], "trips starting here"), ("NTN_TRIP", ["END_PORT_ID"], "trips ending here"), ("NTN_TRIP_PORT", ["PORT_ID"], "itinerary stops")],
    validate=_validate_port))

_register(TableSpec("trips", "NTN_TRIP", "Trips", ["TRIP_ID"], [
    Field("TRIP_ID", "int", min_value=1, max_value=999999), Field("START_DATETIME", "datetime", label="Departs"), Field("END_DATETIME", "datetime", label="Arrives"),
    Field("START_PORT_ID", "int", label="Start port", fk=("NTN_PORT", "PORT_ID", "PORT_NAME")), Field("END_PORT_ID", "int", label="End port", fk=("NTN_PORT", "PORT_ID", "PORT_NAME"))],
    dependents=[("NTN_GROUP", ["TRIP_ID"], "bookings"), ("NTN_TRIP_PORT", ["TRIP_ID"], "itinerary stops"), ("NTN_TRIP_ROOM_RATE", ["TRIP_ID"], "room rates"),
                ("NTN_TRIP_ACTIVITY", ["TRIP_ID"], "activity links"), ("NTN_TRIP_RESTAURANT", ["TRIP_ID"], "restaurant links")],
    validate=_validate_trip, lock_schedule=True, order=["START_DATETIME"]))

_register(TableSpec("trip-ports", "NTN_TRIP_PORT", "Itinerary stops", ["TRIP_ID", "PORT_ID"], [
    Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("PORT_ID", "int", fk=("NTN_PORT", "PORT_ID", "PORT_NAME")),
    Field("ARRIVAL_DATETIME", "datetime"), Field("DEPARTURE_DATETIME", "datetime")], validate=_validate_trip_port, order=["TRIP_ID", "ARRIVAL_DATETIME"]))

_register(TableSpec("stateroom-types", "NTN_STATEROOM_TYPE", "Stateroom types", ["STATEROOM_TYPE_ID"], [
    Field("STATEROOM_TYPE_ID", "int", min_value=1, max_value=99), Field("TYPE_NAME", "str", max_length=30), Field("SIZE_SQFT", "int", min_value=1, max_value=9999),
    Field("NUM_BEDS", "int", min_value=1, max_value=6), Field("NUM_BATHROOMS", "decimal", min_value=Decimal("0.5")), Field("NUM_BALCONIES", "int", min_value=0, max_value=9)],
    dependents=[("NTN_STATEROOM", ["STATEROOM_TYPE_ID"], "staterooms")]))

_register(TableSpec("staterooms", "NTN_STATEROOM", "Staterooms", ["STATEROOM_NUMBER"], [
    Field("STATEROOM_NUMBER", "int", min_value=1, max_value=9999), Field("LOCATION", "str", choices=services.LOCATION_ORDER),
    Field("STATEROOM_TYPE_ID", "int", fk=("NTN_STATEROOM_TYPE", "STATEROOM_TYPE_ID", "TYPE_NAME"))],
    dependents=[("NTN_GROUP_STATEROOM", ["STATEROOM_NUMBER"], "bookings"), ("NTN_TRIP_ROOM_RATE", ["STATEROOM_NUMBER"], "trip rates")]))

_register(TableSpec("rates", "NTN_TRIP_ROOM_RATE", "Trip room rates", ["TRIP_ID", "STATEROOM_NUMBER"], [
    Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("STATEROOM_NUMBER", "int", fk=("NTN_STATEROOM", "STATEROOM_NUMBER", "LOCATION")),
    Field("PRICE_PER_NIGHT", "decimal", min_value=Decimal("0.01"), help_text="USD per fare-paying passenger per night. Forward ≤ Aft ≤ Left ≤ Right within a type.")],
    validate=_validate_rate))

_register(TableSpec("packages", "NTN_PACKAGE", "Packages", ["PACKAGE_ID"], [
    Field("PACKAGE_ID", "int", min_value=1, max_value=99), Field("PACKAGE_NAME", "str", max_length=40), Field("PACKAGE_PRICE", "decimal", min_value=Decimal("0.01")),
    Field("PRICE_BASIS", "str", choices=["PER_NIGHT", "PER_TRIP"]), Field("MIN_AGE", "int", min_value=0, max_value=99)],
    dependents=[("NTN_PASSENGER_PACKAGE", ["PACKAGE_ID"], "passenger purchases")], validate=_validate_package))

_register(TableSpec("restaurants", "NTN_RESTAURANT", "Restaurants", ["RESTAURANT_ID"], [
    Field("RESTAURANT_ID", "int", min_value=1, max_value=99), Field("RESTAURANT_NAME", "str", max_length=30), Field("OPEN_TIME", "time"), Field("CLOSE_TIME", "time"),
    Field("FLOOR", "int", min_value=1, max_value=99), Field("IN_SPECIALTY_PKG", "str", label="In specialty dining package", choices=["Y", "N"])],
    dependents=[("NTN_RESTAURANT_MEAL", ["RESTAURANT_ID"], "meal links"), ("NTN_TRIP_RESTAURANT", ["RESTAURANT_ID"], "trip links")], validate=_validate_restaurant))

_register(TableSpec("meals", "NTN_MEAL", "Meals", ["MEAL_ID"], [Field("MEAL_ID", "int", min_value=1, max_value=99), Field("MEAL_NAME", "str", max_length=20)],
    dependents=[("NTN_RESTAURANT_MEAL", ["MEAL_ID"], "restaurant links")]))

_register(TableSpec("restaurant-meals", "NTN_RESTAURANT_MEAL", "Restaurant meals", ["RESTAURANT_ID", "MEAL_ID"], [
    Field("RESTAURANT_ID", "int", fk=("NTN_RESTAURANT", "RESTAURANT_ID", "RESTAURANT_NAME")), Field("MEAL_ID", "int", fk=("NTN_MEAL", "MEAL_ID", "MEAL_NAME"))]))

_register(TableSpec("trip-restaurants", "NTN_TRIP_RESTAURANT", "Trip restaurants", ["TRIP_ID", "RESTAURANT_ID"], [
    Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("RESTAURANT_ID", "int", fk=("NTN_RESTAURANT", "RESTAURANT_ID", "RESTAURANT_NAME"))]))

_register(TableSpec("activities", "NTN_ACTIVITY", "Activities", ["ACTIVITY_ID"], [
    Field("ACTIVITY_ID", "int", min_value=1, max_value=99), Field("ACTIVITY_NAME", "str", max_length=30), Field("MIN_AGE", "int", required=False, min_value=0, max_value=99)],
    dependents=[("NTN_ACTIVITY_UNIT", ["ACTIVITY_ID"], "units"), ("NTN_TRIP_ACTIVITY", ["ACTIVITY_ID"], "trip links")]))

_register(TableSpec("activity-units", "NTN_ACTIVITY_UNIT", "Activity units", ["UNIT_ID"], [
    Field("UNIT_ID", "int", min_value=1, max_value=99), Field("FLOOR", "int", min_value=1, max_value=99), Field("ACTIVITY_ID", "int", fk=("NTN_ACTIVITY", "ACTIVITY_ID", "ACTIVITY_NAME"))]))

_register(TableSpec("trip-activities", "NTN_TRIP_ACTIVITY", "Trip activities", ["TRIP_ID", "ACTIVITY_ID"], [
    Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("ACTIVITY_ID", "int", fk=("NTN_ACTIVITY", "ACTIVITY_ID", "ACTIVITY_NAME"))]))


def coerce(spec, cleaned):
    """Normalise form values to DB values (FK choices arrive as strings; blanks become NULL)."""
    out = {}
    for f in spec.fields:
        v = cleaned.get(f.name)
        if v in ("", None):
            out[f.name] = None
        elif f.fk or f.kind == "int":
            out[f.name] = int(v)
        elif f.kind == "str":
            out[f.name] = str(v).strip()
        else:
            out[f.name] = v
    return out
