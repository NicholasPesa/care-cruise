from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth.views import LoginView
from django.core.cache import cache
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .forms import ApplicationReviewForm, EmployeeRegistrationForm, RegistrationForm
from .models import EmployeeApplication

LOGIN_FAILURE_LIMIT = 8
LOGIN_FAILURE_WINDOW = 15 * 60


def _create_customer(form):
    user = form.save(commit=False)
    user.is_staff = False          # server decides roles; the form never carries them
    user.is_superuser = False
    user.save()
    return user


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = RegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        login(request, _create_customer(form))
        return redirect("dashboard")
    return render(request, "accounts/register.html", {"form": form})


@require_http_methods(["GET", "POST"])
def register_employee(request):
    """Creates a normal (non-staff) account plus a pending application an administrator must approve."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = EmployeeRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = _create_customer(form)
        EmployeeApplication.objects.create(user=user, job_title=form.cleaned_data["job_title"],
                                           employee_code=form.cleaned_data["employee_code"],
                                           justification=form.cleaned_data["justification"])
        login(request, user)
        messages.info(request, "Your employee access request was submitted. An administrator must approve it before staff pages open.")
        return redirect("dashboard")
    return render(request, "accounts/register_employee.html", {"form": form})


class ThrottledLoginView(LoginView):
    """Simple server-side throttle: after repeated failures for one email the login is paused."""
    template_name = "accounts/login.html"

    def _key(self):
        email = (self.request.POST.get("username") or "").strip().lower()[:254]
        return "login-fail:" + email

    def post(self, request, *args, **kwargs):
        if cache.get(self._key(), 0) >= LOGIN_FAILURE_LIMIT:
            form = self.get_form()
            form.add_error(None, "Too many failed sign-in attempts. Wait 15 minutes and try again.")
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)

    def form_invalid(self, form):
        key = self._key()
        cache.set(key, cache.get(key, 0) + 1, LOGIN_FAILURE_WINDOW)
        return super().form_invalid(form)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)


@login_required
def dashboard(request):
    from cruise import repository
    application = getattr(request.user, "employee_application", None)
    bookings = repository.my_bookings(request.user.pk)
    return render(request, "accounts/dashboard.html", {"bookings": bookings, "application": application})


def is_admin(user):
    return user.is_active and user.is_superuser


@user_passes_test(is_admin)
def applications(request):
    pending = EmployeeApplication.objects.filter(status=EmployeeApplication.PENDING).select_related("user")
    decided = EmployeeApplication.objects.exclude(status=EmployeeApplication.PENDING).select_related("user", "reviewed_by")[:50]
    return render(request, "accounts/applications.html", {"pending": pending, "decided": decided, "form": ApplicationReviewForm()})


@user_passes_test(is_admin)
@require_http_methods(["POST"])
def review_application(request, application_id):
    application = get_object_or_404(EmployeeApplication, pk=application_id, status=EmployeeApplication.PENDING)
    form = ApplicationReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose approve or reject.")
        return redirect("applications")
    application.status = form.cleaned_data["decision"]
    application.review_note = form.cleaned_data["review_note"]
    application.reviewed_by = request.user
    application.reviewed_at = timezone.now()
    application.save()
    if application.status == EmployeeApplication.APPROVED:
        application.user.is_staff = True
        application.user.save(update_fields=["is_staff"])
        messages.success(request, f"{application.user.email} now has employee access.")
    else:
        messages.info(request, f"Application from {application.user.email} was rejected.")
    return redirect("applications")
