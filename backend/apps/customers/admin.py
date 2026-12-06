from django.contrib import admin

from apps.loans.services import delete_loan
from .models import Customer, CustomerContact


@admin.register(Customer)
class CustomerAdmin(admin.ModelAdmin):
    list_display = ("customer_code", "full_name", "primary_mobile", "status", "joining_date")
    list_filter = ("status",)
    search_fields = ("customer_code", "full_name", "primary_mobile")

    def delete_model(self, request, obj):
        for loan in list(obj.loans.all()):
            delete_loan(loan=loan, user=request.user, request=request)
        obj.delete()

    def delete_queryset(self, request, queryset):
        for cust in queryset:
            self.delete_model(request, cust)


@admin.register(CustomerContact)
class CustomerContactAdmin(admin.ModelAdmin):
    list_display = ("customer", "mobile_number", "label", "is_primary")
    list_filter = ("label", "is_primary")
    search_fields = ("mobile_number", "customer__full_name", "customer__customer_code")
