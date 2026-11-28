from django import template
from django.middleware.csrf import get_token
from django.urls import reverse
from django.utils.html import format_html, json_script

register = template.Library()


@register.filter
def get_item(mapping, key):
    return mapping.get(key)


@register.filter
def colname(value):
    """Turn a SQL column alias into a readable header with units: collected_usd -> Collected (USD)."""
    text = str(value).replace("_", " ")
    if text.endswith(" usd"):
        text = text[:-4] + " (USD)"
    if text.endswith(" percent"):
        text = text[:-8] + " (%)"
    return text[:1].upper() + text[1:]


def _plain(value):
    """Decimal identifiers from MySQL render as integers."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return value


@register.simple_tag
def confirm_submit(form_id, label, title, description, confirm, size="sm", a="", b=""):
    """Mount point for the ConfirmSubmit island (a shadcn/ui AlertDialog guarding a POST form).

    Without JavaScript the plain submit button inside the mount submits the form directly."""
    a, b = _plain(a), _plain(b)
    form_id, title, description = form_id.format(a=a, b=b), title.format(a=a, b=b), description.format(a=a, b=b)
    props = {"form": form_id, "label": label, "title": title, "description": description, "confirm": confirm, "size": size}
    script_id = f"props-{form_id}"
    return format_html(
        '<span class="inline-block align-middle" data-island="confirm-submit" data-props-id="{}">'
        '<button type="submit" form="{}" class="btn btn-sm">{}</button></span>{}',
        script_id, form_id, label, json_script(props, script_id))


@register.inclusion_tag("staff/_nav.html", takes_context=True)
def staff_nav(context):
    from cruise import catalog
    request = context.get("request")
    path = request.path if request else ""
    sections = [("Overview", reverse("staff")), ("Bookings", reverse("staff_bookings")),
                ("Payment ledger", reverse("staff_payments")), ("Reports", reverse("reports"))]
    tables = [(t.label, reverse("table_list", args=[t.key])) for t in catalog.TABLES.values()]
    return {"sections": sections, "tables": tables, "path": path}


@register.simple_tag(takes_context=True)
def nav_props(context):
    """Props for the mobile navigation Sheet, rendered with json_script in base.html."""
    request = context["request"]
    user = request.user
    links = [("Trips", reverse("trips")), ("Rooms and packages", reverse("catalog"))]
    if user.is_authenticated:
        links += [("My bookings", reverse("my_bookings")), ("My account", reverse("dashboard"))]
        if user.is_staff:
            links.append(("Dashboard", reverse("analytics")))
            links.append(("Staff", reverse("staff")))
        if user.is_superuser:
            links.append(("Approvals", reverse("applications")))
    else:
        links += [("Log in", reverse("login")), ("Create account", reverse("register"))]
    return json_script({
        "links": [{"label": label, "href": href, "current": request.path == href} for label, href in links],
        "email": user.email if user.is_authenticated else None,
        "logoutUrl": reverse("logout"),
        "csrfToken": get_token(request),
    }, "mobile-nav-props")
