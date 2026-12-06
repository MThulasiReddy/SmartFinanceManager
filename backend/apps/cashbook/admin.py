from django.contrib import admin
from django.db import transaction

from .models import CashbookEntry


@admin.register(CashbookEntry)
class CashbookEntryAdmin(admin.ModelAdmin):
    list_display = ("entry_date", "entry_type", "flow_direction", "amount", "payment_mode", "loan", "is_reversed")
    list_filter = ("entry_type", "flow_direction", "payment_mode", "is_reversed")
    search_fields = ("description", "reference_number", "loan__loan_code", "customer__full_name")

    def delete_model(self, request, obj):
        with transaction.atomic():
            CashbookEntry.objects.filter(reversed_by_entry=obj).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(pk=obj.pk).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(pk=obj.pk).delete()

    def delete_queryset(self, request, queryset):
        ids = list(queryset.values_list("id", flat=True))
        if ids:
            with transaction.atomic():
                CashbookEntry.objects.filter(reversed_by_entry_id__in=ids).update(reversed_by_entry=None)
                CashbookEntry.objects.filter(id__in=ids).update(reversed_by_entry=None)
                CashbookEntry.objects.filter(id__in=ids).delete()
