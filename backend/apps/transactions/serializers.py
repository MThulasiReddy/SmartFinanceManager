from rest_framework import serializers

from .models import FinancialTransaction


class FinancialTransactionSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    loan_code = serializers.CharField(source="loan.loan_code", read_only=True, default="")
    transaction_type_display = serializers.CharField(source="get_transaction_type_display", read_only=True)

    class Meta:
        model = FinancialTransaction
        fields = [
            "id",
            "transaction_code",
            "customer",
            "customer_code",
            "customer_name",
            "loan",
            "loan_code",
            "payment",
            "transaction_date",
            "transaction_type",
            "transaction_type_display",
            "debit_amount",
            "credit_amount",
            "principal_delta",
            "interest_delta",
            "payment_mode",
            "description",
            "reference_number",
            "is_reversal",
            "reverses_transaction",
            "is_imported",
            "created_at",
        ]
