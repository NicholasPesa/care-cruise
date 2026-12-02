# Staff pages for adding / editing / deleting rows in the catalog tables (ports, trips, rooms, ...).
#
# Instead of writing 14 almost identical CRUD pages, each table is described once at the bottom
# of this file (TableSpec) and the same code handles all of them.
#
# SQL injection: table and column names in the SQL below only come from the TableSpec list in this
# file (never from the user). Every value typed by the user is passed as a %s parameter.
from datetime import datetime
from decimal import Decimal

from django import forms
from django.db import connection

from . import services


class Field:
    # one column of a table and how it should look in the form
    def __init__(self, name, kind, label=None, required=True, max_length=None, choices=None, fk=None,
                 min_value=None, max_value=None, help_text=""):
        self.name = name
        self.kind = kind            # "int", "str", "decimal", "date", "datetime" or "time"
        self.label = label or name.replace("_", " ").title()   # PORT_NAME -> "Port Name"
        self.required = required
        self.max_length = max_length
        self.choices = choices      # list of allowed values -> dropdown
        self.fk = fk                # (other table, its key column, column to show) -> dropdown of rows
        self.min_value = min_value
        self.max_value = max_value
        self.help_text = help_text

    def form_field(self, editable=True):
        # make the Django form field for this column
        common = {"label": self.label, "required": self.required, "help_text": self.help_text,
                  "disabled": not editable}
        if self.fk:
            table, pk, label_col = self.fk
            with connection.cursor() as c:
                c.execute(f"SELECT `{pk}`, `{label_col}` FROM `{table}` ORDER BY `{pk}`")
                options = []
                for row in c.fetchall():
                    options.append((str(int(row[0])), f"{int(row[0])} · {row[1]}"))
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
            return forms.DateTimeField(widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
                                       input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
                                       **common)
        if self.kind == "time":
            return forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}), **common)
        return forms.CharField(max_length=self.max_length, **common)


class TableSpec:
    # one catalog table
    def __init__(self, key, table, label, pk, fields, dependents=(), validate=None, lock_schedule=False, order=None):
        self.key = key                  # used in the URL, e.g. /staff/tables/ports/
        self.table = table              # real table name, e.g. NTN_PORT
        self.label = label              # shown on the page
        self.pk = pk                    # list of primary key columns
        self.fields = fields            # list of Field
        self.dependents = dependents    # tables that point to this one: (table, columns, label)
        self.validate = validate        # extra check function, or None
        self.lock_schedule = lock_schedule
        self.order = order or pk
        self.columns = [f.name for f in fields]

    def make_form(self, editing, data=None, initial=None):
        # build a form with one field per column (primary key can't be changed when editing)
        form = forms.Form(data, initial=initial)
        for f in self.fields:
            editable = not (editing and f.name in self.pk)
            form.fields[f.name] = f.form_field(editable=editable)
        return form

    def column_list(self):
        # "`COL1`, `COL2`, ..."
        return ", ".join(f"`{c}`" for c in self.columns)

    def pk_where(self):
        # "`PK1`=%s AND `PK2`=%s"
        return " AND ".join(f"`{c}`=%s" for c in self.pk)

    def list_rows(self, limit=500):
        order = ", ".join(f"`{c}`" for c in self.order)
        with connection.cursor() as c:
            c.execute(f"SELECT {self.column_list()} FROM `{self.table}` ORDER BY {order} LIMIT %s", [limit])
            return [dict(zip(self.columns, row)) for row in c.fetchall()]

    def get(self, pk_values):
        with connection.cursor() as c:
            c.execute(f"SELECT {self.column_list()} FROM `{self.table}` WHERE {self.pk_where()}", pk_values)
            row = c.fetchone()
        if row is None:
            return None
        return dict(zip(self.columns, row))

    # create / update / delete all run in a transaction through services.run_with_retry

    def create(self, data):
        def work(cursor):
            if self.lock_schedule:
                services.lock_schedule(cursor)
            if self.validate:
                self.validate(cursor, data, None)
            pk_values = [data[c] for c in self.pk]
            cursor.execute(f"SELECT 1 FROM `{self.table}` WHERE {self.pk_where()}", pk_values)
            if cursor.fetchone():
                raise services.Conflict("A record with that key already exists.")
            marks = ", ".join(["%s"] * len(self.columns))
            values = [data[c] for c in self.columns]
            cursor.execute(f"INSERT INTO `{self.table}` ({self.column_list()}) VALUES ({marks})", values)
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
            values = [data[c] for c in non_pk] + list(pk_values)
            cursor.execute(f"UPDATE `{self.table}` SET {sets} WHERE {self.pk_where()}", values)
        services.run_with_retry(work)

    def delete(self, pk_values):
        def work(cursor):
            if self.lock_schedule:
                services.lock_schedule(cursor)
            cursor.execute(f"SELECT 1 FROM `{self.table}` WHERE {self.pk_where()} FOR UPDATE", pk_values)
            if not cursor.fetchone():
                raise services.NotFound("Record not found.")
            # don't delete a row that other tables still use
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


# ---------------- extra checks for some tables (run inside the transaction)

def _validate_port(cursor, d, pk_values):
    if (d["COUNTRY"] or "").strip().upper() == "USA" and not (d["STATE"] or "").strip():
        raise services.ValidationFailed("USA ports need a state.")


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


# ---------------- the tables staff can edit

TABLE_LIST = [
    TableSpec("ports", "NTN_PORT", "Ports", ["PORT_ID"], [
        Field("PORT_ID", "int", min_value=1, max_value=999), Field("PORT_NAME", "str", max_length=50), Field("STREET", "str", max_length=50),
        Field("CITY", "str", max_length=30), Field("STATE", "str", max_length=30, required=False, help_text="Required for USA ports."),
        Field("POSTAL_CODE", "str", max_length=10, required=False), Field("COUNTRY", "str", max_length=30),
        Field("NEAREST_AIRPORT", "str", max_length=50), Field("PARKING_SPOTS", "int", min_value=0, max_value=99999)],
        dependents=[("NTN_TRIP", ["START_PORT_ID"], "trips starting here"), ("NTN_TRIP", ["END_PORT_ID"], "trips ending here"), ("NTN_TRIP_PORT", ["PORT_ID"], "itinerary stops")],
        validate=_validate_port),

    TableSpec("trips", "NTN_TRIP", "Trips", ["TRIP_ID"], [
        Field("TRIP_ID", "int", min_value=1, max_value=999999), Field("START_DATETIME", "datetime", label="Departs"), Field("END_DATETIME", "datetime", label="Arrives"),
        Field("START_PORT_ID", "int", label="Start port", fk=("NTN_PORT", "PORT_ID", "PORT_NAME")), Field("END_PORT_ID", "int", label="End port", fk=("NTN_PORT", "PORT_ID", "PORT_NAME"))],
        dependents=[("NTN_GROUP", ["TRIP_ID"], "bookings"), ("NTN_TRIP_PORT", ["TRIP_ID"], "itinerary stops"), ("NTN_TRIP_ROOM_RATE", ["TRIP_ID"], "room rates"),
                    ("NTN_TRIP_ACTIVITY", ["TRIP_ID"], "activity links"), ("NTN_TRIP_RESTAURANT", ["TRIP_ID"], "restaurant links")],
        validate=_validate_trip, lock_schedule=True, order=["START_DATETIME"]),

    TableSpec("trip-ports", "NTN_TRIP_PORT", "Itinerary stops", ["TRIP_ID", "PORT_ID"], [
        Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("PORT_ID", "int", fk=("NTN_PORT", "PORT_ID", "PORT_NAME")),
        Field("ARRIVAL_DATETIME", "datetime"), Field("DEPARTURE_DATETIME", "datetime")], validate=_validate_trip_port, order=["TRIP_ID", "ARRIVAL_DATETIME"]),

    TableSpec("stateroom-types", "NTN_STATEROOM_TYPE", "Stateroom types", ["STATEROOM_TYPE_ID"], [
        Field("STATEROOM_TYPE_ID", "int", min_value=1, max_value=99), Field("TYPE_NAME", "str", max_length=30), Field("SIZE_SQFT", "int", min_value=1, max_value=9999),
        Field("NUM_BEDS", "int", min_value=1, max_value=6), Field("NUM_BATHROOMS", "decimal", min_value=Decimal("0.5")), Field("NUM_BALCONIES", "int", min_value=0, max_value=9)],
        dependents=[("NTN_STATEROOM", ["STATEROOM_TYPE_ID"], "staterooms")]),

    TableSpec("staterooms", "NTN_STATEROOM", "Staterooms", ["STATEROOM_NUMBER"], [
        Field("STATEROOM_NUMBER", "int", min_value=1, max_value=9999), Field("LOCATION", "str", choices=services.LOCATION_ORDER),
        Field("STATEROOM_TYPE_ID", "int", fk=("NTN_STATEROOM_TYPE", "STATEROOM_TYPE_ID", "TYPE_NAME"))],
        dependents=[("NTN_GROUP_STATEROOM", ["STATEROOM_NUMBER"], "bookings"), ("NTN_TRIP_ROOM_RATE", ["STATEROOM_NUMBER"], "trip rates")]),

    TableSpec("rates", "NTN_TRIP_ROOM_RATE", "Trip room rates", ["TRIP_ID", "STATEROOM_NUMBER"], [
        Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("STATEROOM_NUMBER", "int", fk=("NTN_STATEROOM", "STATEROOM_NUMBER", "LOCATION")),
        Field("PRICE_PER_NIGHT", "decimal", min_value=Decimal("0.01"), help_text="USD per fare-paying passenger per night. Forward ≤ Aft ≤ Left ≤ Right within a type.")],
        validate=_validate_rate),

    TableSpec("packages", "NTN_PACKAGE", "Packages", ["PACKAGE_ID"], [
        Field("PACKAGE_ID", "int", min_value=1, max_value=99), Field("PACKAGE_NAME", "str", max_length=40), Field("PACKAGE_PRICE", "decimal", min_value=Decimal("0.01")),
        Field("PRICE_BASIS", "str", choices=["PER_NIGHT", "PER_TRIP"]), Field("MIN_AGE", "int", min_value=0, max_value=99)],
        dependents=[("NTN_PASSENGER_PACKAGE", ["PACKAGE_ID"], "passenger purchases")], validate=_validate_package),

    TableSpec("restaurants", "NTN_RESTAURANT", "Restaurants", ["RESTAURANT_ID"], [
        Field("RESTAURANT_ID", "int", min_value=1, max_value=99), Field("RESTAURANT_NAME", "str", max_length=30), Field("OPEN_TIME", "time"), Field("CLOSE_TIME", "time"),
        Field("FLOOR", "int", min_value=1, max_value=99), Field("IN_SPECIALTY_PKG", "str", label="In specialty dining package", choices=["Y", "N"])],
        dependents=[("NTN_RESTAURANT_MEAL", ["RESTAURANT_ID"], "meal links"), ("NTN_TRIP_RESTAURANT", ["RESTAURANT_ID"], "trip links")], validate=_validate_restaurant),

    TableSpec("meals", "NTN_MEAL", "Meals", ["MEAL_ID"], [Field("MEAL_ID", "int", min_value=1, max_value=99), Field("MEAL_NAME", "str", max_length=20)],
        dependents=[("NTN_RESTAURANT_MEAL", ["MEAL_ID"], "restaurant links")]),

    TableSpec("restaurant-meals", "NTN_RESTAURANT_MEAL", "Restaurant meals", ["RESTAURANT_ID", "MEAL_ID"], [
        Field("RESTAURANT_ID", "int", fk=("NTN_RESTAURANT", "RESTAURANT_ID", "RESTAURANT_NAME")), Field("MEAL_ID", "int", fk=("NTN_MEAL", "MEAL_ID", "MEAL_NAME"))]),

    TableSpec("trip-restaurants", "NTN_TRIP_RESTAURANT", "Trip restaurants", ["TRIP_ID", "RESTAURANT_ID"], [
        Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("RESTAURANT_ID", "int", fk=("NTN_RESTAURANT", "RESTAURANT_ID", "RESTAURANT_NAME"))]),

    TableSpec("activities", "NTN_ACTIVITY", "Activities", ["ACTIVITY_ID"], [
        Field("ACTIVITY_ID", "int", min_value=1, max_value=99), Field("ACTIVITY_NAME", "str", max_length=30), Field("MIN_AGE", "int", required=False, min_value=0, max_value=99)],
        dependents=[("NTN_ACTIVITY_UNIT", ["ACTIVITY_ID"], "units"), ("NTN_TRIP_ACTIVITY", ["ACTIVITY_ID"], "trip links")]),

    TableSpec("activity-units", "NTN_ACTIVITY_UNIT", "Activity units", ["UNIT_ID"], [
        Field("UNIT_ID", "int", min_value=1, max_value=99), Field("FLOOR", "int", min_value=1, max_value=99), Field("ACTIVITY_ID", "int", fk=("NTN_ACTIVITY", "ACTIVITY_ID", "ACTIVITY_NAME"))]),

    TableSpec("trip-activities", "NTN_TRIP_ACTIVITY", "Trip activities", ["TRIP_ID", "ACTIVITY_ID"], [
        Field("TRIP_ID", "int", fk=("NTN_TRIP", "TRIP_ID", "START_DATETIME")), Field("ACTIVITY_ID", "int", fk=("NTN_ACTIVITY", "ACTIVITY_ID", "ACTIVITY_NAME"))]),
]

# key -> TableSpec, e.g. TABLES["ports"]
TABLES = {}
for spec in TABLE_LIST:
    TABLES[spec.key] = spec


def coerce(spec, cleaned):
    # turn the cleaned form values into database values (dropdown ids come as strings, empty -> NULL)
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
