from decimal import Decimal
from rest_framework import serializers

from apps.core.decimal_utils import ZERO, round_money
from apps.interest.engine import calculate_loan_financial_summary
from .models import Loan, LoanAgreement, LoanRenewal, LoanScheduleItem


class LoanAgreementSerializer(serializers.ModelSerializer):
    changed_by_username = serializers.CharField(source="changed_by.username", read_only=True, default="System")

    class Meta:
        model = LoanAgreement
        fields = ["id", "version", "terms_snapshot", "effective_from", "change_reason", "changed_by_username", "created_at"]


class LoanScheduleItemSerializer(serializers.ModelSerializer):
    remaining_amount = serializers.SerializerMethodField()
    month_label = serializers.SerializerMethodField()

    class Meta:
        model = LoanScheduleItem
        fields = [
            "id",
            "installment_number",
            "period_start_date",
            "due_date",
            "month_label",
            "expected_principal",
            "expected_interest",
            "expected_total",
            "paid_amount",
            "remaining_amount",
            "status",
            "is_skipped",
            "skip_reason",
            "renewal",
            "settled_at",
        ]

    def get_remaining_amount(self, obj):
        rem = max(ZERO, obj.expected_total - obj.paid_amount)
        return f"{rem:.2f}"

    def get_month_label(self, obj):
        return obj.due_date.strftime("%b %Y") if obj.due_date else ""


class LoanSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    customer_mobile = serializers.CharField(source="customer.primary_mobile", read_only=True)
    loan_type_display = serializers.SerializerMethodField()
    status_display = serializers.SerializerMethodField()
    financial_summary = serializers.SerializerMethodField()

    class Meta:
        model = Loan
        fields = [
            "id",
            "loan_code",
            "customer",
            "customer_code",
            "customer_name",
            "customer_mobile",
            "loan_type",
            "loan_type_display",
            "principal_amount",
            "monthly_interest_amount",
            "total_repayment_amount",
            "interest_rate",
            "fixed_interest_amount",
            "interest_period",
            "custom_period_days",
            "loan_start_date",
            "original_due_date",
            "due_date",
            "repayment_schedule",
            "agreed_repayment_amount",
            "agreement_notes",
            "status",
            "status_display",
            "is_renewed",
            "renewal_count",
            "last_renewed_at",
            "closed_at",
            "is_imported",
            "source_reference",
            "needs_classification_review",
            "classification_review_note",
            "legacy_loan_type",
            "financial_summary",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "loan_code", "closed_at", "is_imported", "created_at", "updated_at"]

    def get_loan_type_display(self, obj):
        if obj.loan_type == Loan.LoanType.INTEREST_BASED:
            return "Interest-Based Loan"
        if obj.loan_type == Loan.LoanType.FINANCE:
            return "Finance Loan (Fixed Total Repayment)"
        return obj.get_loan_type_display()

    def get_status_display(self, obj):
        if obj.status == Loan.Status.CLOSED and obj.loan_type == Loan.LoanType.FINANCE:
            return "Completed"
        return obj.get_status_display()

    def get_financial_summary(self, obj):
        s = calculate_loan_financial_summary(obj)
        return {
            "original_principal": f"{s.original_principal:.2f}",
            "principal_repaid": f"{s.principal_repaid:.2f}",
            "outstanding_principal": f"{s.outstanding_principal:.2f}",
            "original_monthly_interest_amount": f"{s.original_monthly_interest_amount:.2f}",
            "monthly_interest_amount": f"{s.monthly_interest_amount:.2f}",
            "total_repayment_amount": f"{s.total_repayment_amount:.2f}",
            "agreed_interest_amount": f"{s.agreed_interest_amount:.2f}",
            "total_collected": f"{s.total_collected:.2f}",
            "remaining_payable": f"{s.remaining_payable:.2f}",
            "locked_accrued_interest": f"{s.locked_accrued_interest:.2f}",
            "dynamic_accrued_interest": f"{s.dynamic_accrued_interest:.2f}",
            "interest_adjustments": f"{s.interest_adjustments:.2f}",
            "accrued_interest": f"{s.accrued_interest:.2f}",
            "interest_received": f"{s.interest_received:.2f}",
            "outstanding_interest": f"{s.outstanding_interest:.2f}",
            "other_charges_received": f"{s.other_charges_received:.2f}",
            "total_contractual_due": f"{s.total_contractual_due:.2f}",
            "as_of_date": s.as_of_date.isoformat(),
        }


class LoanCreateSerializer(serializers.ModelSerializer):
    loan_type = serializers.ChoiceField(
        choices=[
            (Loan.LoanType.INTEREST_BASED, "Interest-Based Loan"),
            (Loan.LoanType.FINANCE, "Finance Loan (Fixed Total Repayment)"),
        ]
    )
    disbursement_mode = serializers.ChoiceField(
        choices=["CASH", "UPI", "BANK_TRANSFER", "CHEQUE", "OTHER"],
        default="CASH",
        write_only=True,
        required=False,
    )
    record_in_cashbook = serializers.BooleanField(default=True, write_only=True, required=False)
    duration_months = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=180, write_only=True)

    class Meta:
        model = Loan
        fields = [
            "customer",
            "loan_type",
            "principal_amount",
            "monthly_interest_amount",
            "total_repayment_amount",
            "interest_rate",
            "fixed_interest_amount",
            "custom_period_days",
            "loan_start_date",
            "due_date",
            "duration_months",
            "repayment_schedule",
            "agreed_repayment_amount",
            "agreement_notes",
            "disbursement_mode",
            "record_in_cashbook",
        ]

    def validate(self, attrs):
        principal = attrs.get("principal_amount")
        if principal is None or principal <= ZERO:
            raise serializers.ValidationError({"principal_amount": "Principal amount must be greater than zero."})

        if attrs.get("due_date") and attrs.get("loan_start_date") and attrs["due_date"] < attrs["loan_start_date"]:
            raise serializers.ValidationError({"due_date": "Due date cannot be earlier than start date."})

        ltype = attrs.get("loan_type")
        if ltype == Loan.LoanType.INTEREST_BASED:
            monthly_amt = attrs.get("monthly_interest_amount")
            rate = attrs.get("interest_rate")
            if (monthly_amt is None or monthly_amt <= ZERO) and (rate is None or rate <= ZERO):
                raise serializers.ValidationError(
                    {"monthly_interest_amount": "Enter the agreed monthly interest amount (₹)."}
                )
        elif ltype == Loan.LoanType.FINANCE:
            tot_repay = attrs.get("total_repayment_amount")
            fixed_int = attrs.get("fixed_interest_amount")
            if tot_repay is None and fixed_int is not None:
                tot_repay = round_money(principal + fixed_int)
                attrs["total_repayment_amount"] = tot_repay
            if tot_repay is None or tot_repay < principal:
                raise serializers.ValidationError(
                    {"total_repayment_amount": "Total repayment amount must be at least the principal amount."}
                )

        return attrs


class LoanUpdateSerializer(serializers.ModelSerializer):
    change_reason = serializers.CharField(required=False, allow_blank=True, default="", write_only=True)

    class Meta:
        model = Loan
        fields = [
            "customer",
            "principal_amount",
            "loan_start_date",
            "interest_rate",
            "monthly_interest_amount",
            "total_repayment_amount",
            "fixed_interest_amount",
            "due_date",
            "repayment_schedule",
            "custom_period_days",
            "agreed_repayment_amount",
            "agreement_notes",
            "status",
            "change_reason",
        ]

    def validate(self, attrs):
        request = self.context.get("request")
        is_super = bool(request and request.user and request.user.is_superuser)
        reason = (attrs.get("change_reason") or "").strip()
        if not is_super and len(reason) < 3:
            raise serializers.ValidationError({"change_reason": "Please provide a reason for the change (at least 3 characters)."})
        return attrs


class LoanRenewalSerializer(serializers.ModelSerializer):
    created_by_username = serializers.CharField(source="created_by.username", read_only=True, default="System")

    class Meta:
        model = LoanRenewal
        fields = [
            "id",
            "renewal_number",
            "renewal_date",
            "previous_maturity_date",
            "new_maturity_date",
            "extension_months",
            "extension_days",
            "extension_duration_label",
            "principal_outstanding_at_renewal",
            "pending_interest_at_renewal",
            "pending_interest_handling",
            "previous_interest_rate",
            "new_interest_rate",
            "previous_monthly_interest_amount",
            "new_monthly_interest_amount",
            "notes",
            "created_by_username",
            "created_at",
        ]


class LoanRenewSerializer(serializers.Serializer):
    renewal_date = serializers.DateField()
    extension_months = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=180)
    new_maturity_date = serializers.DateField(required=False, allow_null=True)
    new_interest_rate = serializers.DecimalField(max_digits=8, decimal_places=4, required=False, allow_null=True)
    pending_interest_handling = serializers.ChoiceField(
        choices=["CARRY_FORWARD", "SETTLED_SEPARATELY"],
        default="CARRY_FORWARD",
        required=False,
    )
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    idempotency_key = serializers.CharField(max_length=120, required=False, allow_blank=True, allow_null=True)

    def validate(self, attrs):
        if attrs.get("new_interest_rate") is not None and attrs["new_interest_rate"] < ZERO:
            raise serializers.ValidationError({"new_interest_rate": "Interest rate cannot be negative."})
        if not attrs.get("extension_months") and not attrs.get("new_maturity_date"):
            raise serializers.ValidationError(
                {"extension_months": "Select an extension duration or provide a new maturity date."}
            )
        if attrs.get("new_maturity_date") and attrs["new_maturity_date"] <= attrs["renewal_date"]:
            raise serializers.ValidationError(
                {"new_maturity_date": "New maturity date must be after the renewal date."}
            )
        return attrs


class LoanClassifySerializer(serializers.Serializer):
    loan_type = serializers.ChoiceField(
        choices=[
            (Loan.LoanType.INTEREST_BASED, "Interest-Based Loan"),
            (Loan.LoanType.FINANCE, "Finance Loan (Fixed Total Repayment)"),
        ]
    )
    monthly_interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    total_repayment_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    repayment_schedule = serializers.ChoiceField(choices=Loan.RepaymentSchedule.choices, required=False)
    custom_period_days = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    reason = serializers.CharField(required=False, allow_blank=True, default="")
