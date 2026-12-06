from django.contrib import admin

from .models import Loan, LoanAgreement, LoanRenewal, LoanScheduleItem
from .services import delete_loan


@admin.register(Loan)
class LoanAdmin(admin.ModelAdmin):
    list_display = ("loan_code", "customer", "loan_type", "principal_amount", "status", "loan_start_date", "due_date")
    list_filter = ("loan_type", "status", "repayment_schedule")
    search_fields = ("loan_code", "customer__full_name", "customer__customer_code")

    def delete_model(self, request, obj):
        delete_loan(loan=obj, user=request.user, request=request)

    def delete_queryset(self, request, queryset):
        for loan in queryset:
            delete_loan(loan=loan, user=request.user, request=request)


admin.site.register(LoanAgreement)
admin.site.register(LoanRenewal)
admin.site.register(LoanScheduleItem)
