from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "full_name", "role", "phone_number", "is_superuser", "is_staff", "is_active")
    list_filter = ("role", "is_superuser", "is_staff", "is_active")
    search_fields = ("username", "full_name", "phone_number", "email")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "Smart Money Manager Profile",
            {
                "fields": (
                    "role",
                    "full_name",
                    "phone_number",
                    "business_name",
                    "high_exposure_threshold",
                    "max_active_loans_warning",
                    "must_change_password",
                )
            },
        ),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        (
            "Smart Money Manager Profile",
            {
                "fields": (
                    "role",
                    "full_name",
                    "phone_number",
                    "email",
                    "is_superuser",
                    "is_staff",
                )
            },
        ),
    )
