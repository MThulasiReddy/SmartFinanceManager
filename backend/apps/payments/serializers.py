from rest_framework import serializers

from apps.core.decimal_utils import ZERO
from apps.loans.models import Loan
from .models import Payment, PaymentAllocation, Receipt


class PaymentAllocationSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaymentAllocation
        fields = ["id", "allocation_type", "amount"]


class ReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Receipt
        fields = ["id", "receipt_number", "version", "is_latest", "snapshot_data", "created_at"]


class PaymentSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    customer_mobile = serializers.CharField(source="customer.primary_mobile", read_only=True)
    loan_code = serializers.CharField(source="loan.loan_code", read_only=True)
    loan_type = serializers.CharField(source="loan.loan_type", read_only=True)
    payment_mode_display = serializers.CharField(source="get_payment_mode_display", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)
    payment_category = serializers.SerializerMethodField()
    target_schedule_items = serializers.PrimaryKeyRelatedField(many=True, read_only=True)
    allocations = PaymentAllocationSerializer(many=True, read_only=True)
    latest_receipt = serializers.SerializerMethodField()
    receipts = ReceiptSerializer(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = [
            "id",
            "payment_reference",
            "idempotency_key",
            "customer",
            "customer_code",
            "customer_name",
            "customer_mobile",
            "loan",
            "loan_code",
            "loan_type",
            "payment_category",
            "target_schedule_items",
            "for_months_label",
            "payment_date",
            "total_amount",
            "principal_component",
            "interest_component",
            "other_charges_component",
            "payment_mode",
            "payment_mode_display",
            "reference_number",
            "notes",
            "status",
            "status_display",
            "parent_payment",
            "reversal_reason",
            "is_imported",
            "allocations",
            "latest_receipt",
            "receipts",
            "created_at",
        ]

    def get_payment_category(self, obj):
        if obj.loan.loan_type == Loan.LoanType.FINANCE:
            return "Finance Installment"
        if obj.loan.loan_type == Loan.LoanType.INTEREST_BASED:
            if obj.interest_component > ZERO and obj.principal_component == ZERO:
                return "Interest Payment"
            if obj.principal_component > ZERO and obj.interest_component == ZERO:
                return "Principal Repayment"
        return "Payment"

    def get_latest_receipt(self, obj):
        rec = obj.receipts.order_by("-version").first()
        return ReceiptSerializer(rec).data if rec else None


class PaymentCreateSerializer(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(
        queryset=Payment._meta.get_field("customer").related_model.objects.all()
    )
    loan = serializers.PrimaryKeyRelatedField(
        queryset=Payment._meta.get_field("loan").related_model.objects.all()
    )
    payment_date = serializers.DateField()
    total_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    payment_category = serializers.ChoiceField(
        choices=["INTEREST", "PRINCIPAL", "INSTALLMENT"],
        required=False,
        allow_null=True,
    )
    principal_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    interest_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    other_charges_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    payment_mode = serializers.ChoiceField(choices=Payment.PaymentMode.choices, default=Payment.PaymentMode.CASH)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    idempotency_key = serializers.CharField(max_length=120, required=False, allow_blank=True, allow_null=True)
    target_schedule_items = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )
    for_months_label = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    record_in_cashbook = serializers.BooleanField(required=False, default=True)

    def validate(self, attrs):
        total = attrs["total_amount"]
        if total <= ZERO:
            raise serializers.ValidationError({"total_amount": "Total amount must be positive."})
        loan = attrs["loan"]
        if loan.customer_id != attrs["customer"].id:
            raise serializers.ValidationError({"loan": "Selected loan does not belong to the selected customer."})

        if loan.loan_type == Loan.LoanType.FINANCE:
            # Finance loan allocates installment amount automatically in backend
            return attrs

        cat = attrs.get("payment_category")
        if loan.loan_type == Loan.LoanType.INTEREST_BASED:
            if cat == "INTEREST":
                attrs["interest_component"] = total
                attrs["principal_component"] = ZERO
                attrs["other_charges_component"] = ZERO
                return attrs
            if cat == "PRINCIPAL":
                attrs["principal_component"] = total
                attrs["interest_component"] = ZERO
                attrs["other_charges_component"] = ZERO
                return attrs

            p = attrs.get("principal_component", ZERO)
            i = attrs.get("interest_component", ZERO)
            o = attrs.get("other_charges_component", ZERO)
            if p + i + o != total:
                raise serializers.ValidationError("Components must equal total_amount.")
            if p > ZERO and i > ZERO:
                raise serializers.ValidationError(
                    "Interest-Based Loans require separate Interest Payments and Principal Repayments."
                )
            return attrs

        comp_sum = (
            attrs.get("principal_component", ZERO)
            + attrs.get("interest_component", ZERO)
            + attrs.get("other_charges_component", ZERO)
        )
        if comp_sum != total:
            raise serializers.ValidationError(
                {
                    "non_field_errors": [
                        f"Principal ({attrs.get('principal_component', ZERO)}) + "
                        f"Interest ({attrs.get('interest_component', ZERO)}) + "
                        f"Other Charges ({attrs.get('other_charges_component', ZERO)}) must equal Total ({total})."
                    ]
                }
            )
        return attrs


class PaymentCorrectionSerializer(serializers.Serializer):
    reason = serializers.CharField(min_length=3)
    create_corrected_payment = serializers.BooleanField(default=False)
    payment_date = serializers.DateField(required=False)
    total_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)
    payment_category = serializers.ChoiceField(
        choices=["INTEREST", "PRINCIPAL", "INSTALLMENT"],
        required=False,
        allow_null=True,
    )
    principal_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    interest_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    other_charges_component = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    payment_mode = serializers.ChoiceField(choices=Payment.PaymentMode.choices, required=False)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True)
    notes = serializers.CharField(required=False, allow_blank=True)
    target_schedule_items = serializers.ListField(
        child=serializers.UUIDField(),
        required=False,
        default=list,
    )
    for_months_label = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs.get("create_corrected_payment"):
            if attrs.get("total_amount") is None or attrs["total_amount"] <= ZERO:
                raise serializers.ValidationError({"total_amount": "Provide corrected total amount."})
        return attrs
