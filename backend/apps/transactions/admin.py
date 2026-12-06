from django.contrib import admin

from .models import FinancialTransaction


@admin.register(FinancialTransaction)
class FinancialTransactionAdmin(admin.ModelAdmin):
    list_display = ("transaction_code", "transaction_date", "transaction_type", "loan", "customer", "debit_amount", "credit_amount")
    list_filter = ("transaction_type", "payment_mode", "is_reversal")
    search_fields = ("transaction_code", "description", "loan__loan_code", "customer__full_name")
