"""Employee pages: dashboard, booking management, catalog CRUD, payment ledger and reports."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from . import catalog, forms, repository, reports, services


def is_employee(user):
    return user.is_active and user.is_staff


staff_required = user_passes_test(is_employee)


@staff_required
def dashboard(request):
    return render(request, "staff/dashboard.html", {"counts": repository.table_counts(), "tables": catalog.TABLES.values(),
                                                    "recent": repository.search_bookings(limit=8)})


@staff_required
def bookings(request):
    form = forms.BookingSearchForm(request.GET or None)
    results = []
    if form.is_valid():
        results = repository.search_bookings(form.cleaned_data.get("trip_id"), form.cleaned_data.get("group_number"), form.cleaned_data.get("name") or "")
    return render(request, "staff/bookings.html", {"form": form, "results": results})


@staff_required
def payments(request):
    return render(request, "staff/payments.html", {"payments": repository.payment_ledger()})


@staff_required
def report(request, key):
    if key not in reports.REPORTS:
        raise Http404
    return render(request, "staff/report.html", {"report": reports.run(key), "all": reports.REPORTS})


@staff_required
def analytics(request):
    # (key, label, description)
    cards = [("total_revenue", "Total revenue", ""), ("total_bookings", "Total bookings", ""),
             ("total_passengers", "Total passengers", ""),
             ("package_adoption_percent", "Package adoption rate", "Passengers who purchased at least one package")]
    # (key, title, description), two per row
    charts = [
        ("monthly_revenue", "Monthly revenue", "Collected payments (USD) by the month they were paid"),
        ("destinations", "Revenue by destination", "Collected payments (USD) by the port where the trip ends"),
        ("packages", "Package popularity", "Passengers who bought each package"),
        ("trend", "Booking trend", "Bookings per month, by departure month (the schema has no booking date)"),
    ]
    return render(request, "staff/analytics.html", {"cards": cards, "charts": charts})


@staff_required
def report_index(request):
    return render(request, "staff/reports.html", {"all": reports.REPORTS})


# ----------------------------------------------------------------- generic catalog CRUD

def _spec(key):
    spec = catalog.TABLES.get(key)
    if spec is None:
        raise Http404
    return spec


def _pk_values(spec, pk):
    parts = pk.split("-")
    if len(parts) != len(spec.pk) or not all(p.isdigit() for p in parts):
        raise Http404
    return [int(p) for p in parts]


@staff_required
def table_list(request, key):
    spec = _spec(key)
    rows = spec.list_rows()
    for r in rows:
        r["pk_slug"] = "-".join(str(int(r[c])) for c in spec.pk)
    return render(request, "staff/table_list.html", {"spec": spec, "rows": rows, "columns": spec.columns, "tables": catalog.TABLES.values()})


@staff_required
@require_http_methods(["GET", "POST"])
def table_create(request, key):
    spec = _spec(key)
    form = spec.form_class(editing=False)(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            spec.create(catalog.coerce(spec, form.cleaned_data))
            messages.success(request, f"{spec.label}: record created.")
            return redirect("table_list", key=key)
        except services.ServiceError as exc:
            messages.error(request, exc.message)
    return render(request, "staff/table_form.html", {"spec": spec, "form": form, "editing": False})


@staff_required
@require_http_methods(["GET", "POST"])
def table_edit(request, key, pk):
    spec = _spec(key)
    pk_values = _pk_values(spec, pk)
    current = spec.get(pk_values)
    if current is None:
        raise Http404
    initial = {k: (int(v) if k in spec.pk or any(f.name == k and (f.fk or f.kind == "int") for f in spec.fields) else v) for k, v in current.items() if v is not None}
    form = spec.form_class(editing=True)(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = catalog.coerce(spec, form.cleaned_data)
        for c, v in zip(spec.pk, pk_values):
            data[c] = v
        try:
            spec.update(pk_values, data)
            messages.success(request, f"{spec.label}: record updated.")
            return redirect("table_list", key=key)
        except services.ServiceError as exc:
            messages.error(request, exc.message)
    return render(request, "staff/table_form.html", {"spec": spec, "form": form, "editing": True, "pk": pk})


@staff_required
@require_POST
def table_delete(request, key, pk):
    spec = _spec(key)
    try:
        spec.delete(_pk_values(spec, pk))
        messages.success(request, f"{spec.label}: record deleted.")
    except services.ServiceError as exc:
        messages.error(request, exc.message)
    return redirect("table_list", key=key)
