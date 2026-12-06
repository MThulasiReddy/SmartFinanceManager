from django.contrib import admin

from .models import Payment, PaymentAllocation, Receipt
from .services import delete_payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("payment_reference", "loan", "customer", "total_amount", "payment_date", "payment_mode", "status")
    list_filter = ("status", "payment_mode")
    search_fields = ("payment_reference", "loan__loan_code", "customer__full_name")

    def delete_model(self, request, obj):
        delete_payment(payment=obj, user=request.user, request=request)

    def delete_queryset(self, request, queryset):
        for payment in queryset:
            delete_payment(payment=payment, user=request.user, request=request)


admin.site.register(PaymentAllocation)
admin.site.register(Receipt)
