from django_filters import rest_framework as df_filters
from rest_framework import viewsets

from apps.core.permissions import IsAdminOrStaff
from .models import FinancialTransaction
from .serializers import FinancialTransactionSerializer


class FinancialTransactionFilter(df_filters.FilterSet):
    date_from = df_filters.DateFilter(field_name="transaction_date", lookup_expr="gte")
    date_to = df_filters.DateFilter(field_name="transaction_date", lookup_expr="lte")

    class Meta:
        model = FinancialTransaction
        fields = ["customer", "loan", "transaction_type", "payment_mode", "is_reversal", "is_imported", "date_from", "date_to"]


class FinancialTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = FinancialTransaction.objects.select_related("customer", "loan", "payment").order_by(
        "-transaction_date", "-created_at"
    )
    serializer_class = FinancialTransactionSerializer
    permission_classes = [IsAdminOrStaff]
    filterset_class = FinancialTransactionFilter
    search_fields = [
        "transaction_code",
        "description",
        "reference_number",
        "customer__full_name",
        "customer__customer_code",
        "loan__loan_code",
    ]
    ordering_fields = ["transaction_date", "debit_amount", "credit_amount", "created_at"]
