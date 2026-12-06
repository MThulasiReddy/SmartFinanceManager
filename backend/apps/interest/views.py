from decimal import Decimal
from django.db import transaction
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import HUNDRED, ZERO, round_money
from apps.core.permissions import IsAdminOrStaff, IsAdminRole
from apps.transactions.models import FinancialTransaction
from .engine import (
    calculate_loan_financial_summary,
    compute_simple_or_compound_interest,
    estimate_loan_returns,
)
from .models import InterestAccrual
from .serializers import (
    InterestAccrualSerializer,
    InterestAdjustmentCreateSerializer,
    InterestPreviewSerializer,
)


class InterestPreviewView(APIView):
    """Server-side interest & total returns estimator supporting Interest-Based and Finance loans."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        serializer = InterestPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        # Simplified estimator path for the two core loan types
        if "loan_type" in request.data or d.get("monthly_interest_amount") is not None or d.get("total_repayment_amount") is not None:
            monthly_amt = d.get("monthly_interest_amount")
            if monthly_amt is None and d.get("interest_rate") is not None:
                monthly_amt = round_money(d["principal"] * (d["interest_rate"] / HUNDRED))
            est = estimate_loan_returns(
                loan_type=d.get("loan_type", "INTEREST_BASED"),
                principal=d["principal"],
                monthly_interest_amount=monthly_amt,
                total_repayment_amount=d.get("total_repayment_amount"),
                duration_months=d.get("duration_months"),
                start_date=d.get("start_date"),
                end_date=d.get("end_date"),
            )
            return Response(
                {
                    "loan_type": est["loan_type"],
                    "principal": est["principal"],
                    "monthly_interest": est["monthly_interest"],
                    "calculated_interest": est["estimated_interest"],
                    "total_amount": est["total_return"],
                    "months_estimated": est["months_estimated"],
                }
            )

        # Fallback compatibility for explicit date-range legacy calculator calls
        interest = compute_simple_or_compound_interest(
            principal=d["principal"],
            rate_percent=d.get("interest_rate"),
            fixed_amount=d.get("fixed_interest_amount"),
            method=d["interest_calculation_method"],
            interest_period=d["interest_period"],
            day_count_convention=d["day_count_convention"],
            rounding_mode=d["rounding_mode"],
            start_date=d["start_date"],
            end_date=d["end_date"],
            custom_period_days=d.get("custom_period_days"),
            compounding_enabled=d["compounding_enabled"],
        )
        total = round_money(d["principal"] + interest, d["rounding_mode"])
        return Response(
            {
                "principal": f"{round_money(d['principal'], d['rounding_mode']):.2f}",
                "calculated_interest": f"{interest:.2f}",
                "total_amount": f"{total:.2f}",
            }
        )


class InterestAdjustmentView(APIView):
    permission_classes = [IsAdminRole]

    def post(self, request):
        serializer = InterestAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        loan = d["loan"]
        amount = round_money(d["amount"], loan.rounding_mode)

        with transaction.atomic():
            summary_before = calculate_loan_financial_summary(loan)
            accrual = InterestAccrual.objects.create(
                loan=loan,
                period_start=d["adjustment_date"],
                period_end=d["adjustment_date"],
                principal_basis=summary_before.outstanding_principal,
                rate_applied=loan.interest_rate,
                accrued_amount=amount,
                is_adjustment=True,
                is_locked=True,
                notes=d["notes"],
                calculation_snapshot={"manual_adjustment": str(amount)},
                created_by=request.user,
            )
            FinancialTransaction.objects.create(
                customer=loan.customer,
                loan=loan,
                transaction_date=d["adjustment_date"],
                transaction_type=FinancialTransaction.TransactionType.INTEREST_ADJUSTMENT,
                debit_amount=amount if amount > ZERO else ZERO,
                credit_amount=abs(amount) if amount < ZERO else ZERO,
                interest_delta=amount,
                description=f"Interest adjustment ({loan.loan_code}): {d['notes']}",
                created_by=request.user,
            )
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.ADJUST,
                entity_type="Loan",
                entity_id=str(loan.id),
                description=f"Interest adjustment of ₹{amount} on {loan.loan_code}: {d['notes']}",
                before_state={"accrued_interest": str(summary_before.accrued_interest)},
                after_state={"adjustment_id": str(accrual.id), "amount": str(amount)},
                request=request,
            )

        return Response(InterestAccrualSerializer(accrual).data, status=status.HTTP_201_CREATED)


class InterestAccrualListView(generics.ListAPIView):
    serializer_class = InterestAccrualSerializer
    permission_classes = [IsAdminOrStaff]
    filterset_fields = ["loan", "is_adjustment", "is_locked"]

    def get_queryset(self):
        return InterestAccrual.objects.select_related("loan").all()
