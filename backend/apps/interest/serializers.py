from rest_framework import serializers

from apps.core.decimal_utils import ZERO
from apps.loans.models import Loan
from .models import InterestAccrual


class InterestAccrualSerializer(serializers.ModelSerializer):
    loan_code = serializers.CharField(source="loan.loan_code", read_only=True)

    class Meta:
        model = InterestAccrual
        fields = [
            "id",
            "loan",
            "loan_code",
            "period_start",
            "period_end",
            "principal_basis",
            "rate_applied",
            "accrued_amount",
            "is_adjustment",
            "is_locked",
            "notes",
            "calculation_snapshot",
            "created_at",
        ]


class InterestPreviewSerializer(serializers.Serializer):
    loan_type = serializers.ChoiceField(
        choices=["INTEREST_BASED", "FINANCE"],
        required=False,
        default="INTEREST_BASED",
    )
    principal = serializers.DecimalField(max_digits=14, decimal_places=2)
    monthly_interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    total_repayment_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    duration_months = serializers.DecimalField(max_digits=8, decimal_places=2, required=False, allow_null=True)
    interest_rate = serializers.DecimalField(max_digits=8, decimal_places=4, required=False, allow_null=True)
    fixed_interest_amount = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    interest_calculation_method = serializers.ChoiceField(
        choices=Loan.InterestMethod.choices,
        required=False,
        default=Loan.InterestMethod.MONTHLY_PERCENTAGE,
    )
    interest_period = serializers.ChoiceField(
        choices=Loan.InterestPeriod.choices,
        required=False,
        default=Loan.InterestPeriod.MONTHLY,
    )
    day_count_convention = serializers.ChoiceField(
        choices=Loan.DayCountConvention.choices,
        required=False,
        default=Loan.DayCountConvention.CALENDAR_MONTH,
    )
    rounding_mode = serializers.ChoiceField(
        choices=Loan.RoundingMode.choices,
        required=False,
        default=Loan.RoundingMode.ROUND_HALF_UP,
    )
    custom_period_days = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    compounding_enabled = serializers.BooleanField(default=False)
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)


class InterestAdjustmentCreateSerializer(serializers.Serializer):
    loan = serializers.PrimaryKeyRelatedField(queryset=Loan.objects.all())
    adjustment_date = serializers.DateField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    notes = serializers.CharField(min_length=3)

    def validate_amount(self, value):
        if value == ZERO:
            raise serializers.ValidationError("Adjustment amount cannot be zero.")
        return value
