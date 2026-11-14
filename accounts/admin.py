from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import EmployeeApplication, User

@admin.register(User)
class AccountAdmin(UserAdmin):
    ordering = ("email",)
    list_display = ("email", "first_name", "last_name", "is_staff", "is_superuser")
    search_fields = ("email", "first_name", "last_name")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("first_name", "last_name")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("email", "password1", "password2")}),)

@admin.register(EmployeeApplication)
class EmployeeApplicationAdmin(admin.ModelAdmin):
    list_display = ("user", "job_title", "employee_code", "status", "submitted_at", "reviewed_by")
    list_filter = ("status",)
    readonly_fields = ("submitted_at",)
