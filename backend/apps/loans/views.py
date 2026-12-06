import datetime
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters import rest_framework as df_filters
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO, to_decimal
from apps.core.permissions import IsAdminOrStaff, IsAdminOrStaffReadOnly, IsAdminRole
from apps.customers.models import Customer
from apps.interest.engine import calculate_loan_financial_summary, compute_interest_based_period_breakdown
from apps.payments.models import Payment
from apps.trust_score.models import TrustScoreHistory
from apps.trust_score.services import recalculate_customer_trust_score
from .models import Loan, LoanScheduleItem
from .serializers import (
    LoanAgreementSerializer,
    LoanClassifySerializer,
    LoanCreateSerializer,
    LoanRenewalSerializer,
    LoanRenewSerializer,
    LoanScheduleItemSerializer,
    LoanSerializer,
    LoanUpdateSerializer,
)
from .services import (
    build_loan_agreement_timeline,
    check_customer_exposure,
    classify_legacy_loan,
    create_loan,
    delete_loan,
    generate_loan_schedule,
    mark_loan_matured,
    refresh_loan_status,
    renew_interest_based_loan,
    update_loan_terms,
)


class LoanFilter(df_filters.FilterSet):
    date_from = df_filters.DateFilter(field_name="loan_start_date", lookup_expr="gte")
    date_to = df_filters.DateFilter(field_name="loan_start_date", lookup_expr="lte")
    status = df_filters.CharFilter(method="filter_status")

    class Meta:
        model = Loan
        fields = ["customer", "status", "loan_type", "is_imported", "is_renewed", "needs_classification_review", "date_from", "date_to"]

    def filter_status(self, queryset, name, value):
        if value == Loan.Status.RENEWED:
            return queryset.filter(Q(status=Loan.Status.RENEWED) | Q(is_renewed=True))
        return queryset.filter(status=value)


class LoanViewSet(viewsets.ModelViewSet):
    queryset = Loan.objects.select_related("customer").all()
    permission_classes = [IsAdminOrStaffReadOnly]
    filterset_class = LoanFilter
    search_fields = ["loan_code", "customer__full_name", "customer__customer_code", "customer__primary_mobile"]
    ordering_fields = ["loan_start_date", "due_date", "principal_amount", "created_at"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_serializer_class(self):
        if self.action == "create":
            return LoanCreateSerializer
        if self.action in ("update", "partial_update"):
            return LoanUpdateSerializer
        return LoanSerializer

    def create(self, request, *args, **kwargs):
        serializer = LoanCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        mode = d.pop("disbursement_mode", "CASH")
        record_cashbook = d.pop("record_in_cashbook", True)
        loan = create_loan(
            validated_data=d,
            user=request.user,
            disbursement_mode=mode,
            record_in_cashbook=record_cashbook,
            request=request,
        )
        return Response(LoanSerializer(loan).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        loan = self.get_object()
        if loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED) and not request.user.is_superuser:
            return Response(
                {"detail": "Closed or cancelled loans cannot have their terms modified."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = LoanUpdateSerializer(loan, data=request.data, partial=True, context={"request": request})
        serializer.is_valid(raise_exception=True)
        d = dict(serializer.validated_data)
        superuser_only_fields = {"customer", "principal_amount", "loan_start_date", "fixed_interest_amount", "status"}
        if not request.user.is_superuser and any(k in d for k in superuser_only_fields):
            return Response(
                {"detail": "Only a superuser can modify core loan fields (principal, start date, customer, or status)."},
                status=status.HTTP_403_FORBIDDEN,
            )
        reason = d.pop("change_reason", "")
        updated_loan = update_loan_terms(
            loan=loan,
            validated_data=d,
            change_reason=reason,
            user=request.user,
            request=request,
        )
        return Response(LoanSerializer(updated_loan).data)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return Response(
                {"detail": "Only a superuser can permanently delete loans."},
                status=status.HTTP_403_FORBIDDEN,
            )
        loan = self.get_object()
        summary = delete_loan(loan=loan, user=request.user, request=request)
        return Response(
            {"detail": f"Loan {summary['loan_code']} deleted successfully.", **summary},
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["get"])
    def details(self, request, pk=None):
        """Full loan 360: summary, agreement versions, schedule items, accruals, payments."""
        loan = self.get_object()
        refresh_loan_status(loan)
        from apps.interest.serializers import InterestAccrualSerializer
        from apps.payments.serializers import PaymentSerializer

        payments = loan.payments.select_related("customer").all()
        accruals = loan.interest_accruals.all()
        interest_breakdown = []
        if loan.loan_type == Loan.LoanType.INTEREST_BASED:
            latest_locked_end = (
                loan.interest_accruals.filter(is_locked=True, is_adjustment=False)
                .order_by("-period_end")
                .values_list("period_end", flat=True)
                .first()
            )
            accrual_start = latest_locked_end or loan.loan_start_date
            effective_as_of = timezone.localdate()
            if loan.status == Loan.Status.CLOSED and loan.closed_at:
                effective_as_of = min(effective_as_of, loan.closed_at)
            _, interest_breakdown = compute_interest_based_period_breakdown(loan, accrual_start, effective_as_of)
        return Response(
            {
                "loan": LoanSerializer(loan).data,
                "agreement_versions": LoanAgreementSerializer(loan.agreement_versions.all(), many=True).data,
                "renewals": LoanRenewalSerializer(loan.renewals.all(), many=True).data,
                "agreement_timeline": build_loan_agreement_timeline(loan),
                "schedule_items": LoanScheduleItemSerializer(loan.schedule_items.all(), many=True).data,
                "interest_accruals": InterestAccrualSerializer(accruals, many=True).data,
                "interest_breakdown": interest_breakdown,
                "payments": PaymentSerializer(payments, many=True).data,
            }
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="renew")
    def renew(self, request, pk=None):
        """Renew / extend an Interest-Based Loan keeping the same Loan ID & complete history."""
        loan = self.get_object()
        serializer = LoanRenewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        updated_loan, renewal, created = renew_interest_based_loan(
            loan=loan,
            renewal_date=d["renewal_date"],
            extension_months=d.get("extension_months"),
            new_maturity_date=d.get("new_maturity_date"),
            new_interest_rate=d.get("new_interest_rate"),
            pending_interest_handling=d.get("pending_interest_handling", "CARRY_FORWARD"),
            notes=d.get("notes", ""),
            idempotency_key=d.get("idempotency_key"),
            user=request.user,
            request=request,
        )
        return Response(
            {
                "loan": LoanSerializer(updated_loan).data,
                "renewal": LoanRenewalSerializer(renewal).data,
                "agreement_timeline": build_loan_agreement_timeline(updated_loan),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="mark-matured")
    def mark_matured(self, request, pk=None):
        loan = self.get_object()
        updated = mark_loan_matured(
            loan=loan,
            reason=request.data.get("reason", ""),
            user=request.user,
            request=request,
        )
        return Response(LoanSerializer(updated).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def classify(self, request, pk=None):
        """Explicitly classify a flagged legacy loan into Interest-Based or Finance Loan."""
        loan = self.get_object()
        serializer = LoanClassifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        updated = classify_legacy_loan(
            loan=loan,
            target_type=d["loan_type"],
            monthly_interest_amount=d.get("monthly_interest_amount"),
            total_repayment_amount=d.get("total_repayment_amount"),
            repayment_schedule=d.get("repayment_schedule"),
            custom_period_days=d.get("custom_period_days"),
            reason=d.get("reason", ""),
            user=request.user,
            request=request,
        )
        return Response(LoanSerializer(updated).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def close(self, request, pk=None):
        loan = self.get_object()
        if loan.status == Loan.Status.CLOSED:
            return Response(LoanSerializer(loan).data)
        summary = calculate_loan_financial_summary(loan)
        force_settle = bool(request.data.get("force_waive_remaining", False))
        notes = request.data.get("notes", "")
        if (summary.outstanding_principal > ZERO or summary.outstanding_interest > ZERO) and not force_settle:
            return Response(
                {
                    "detail": (
                        f"Loan still has ₹{summary.outstanding_principal} principal and "
                        f"₹{summary.outstanding_interest} interest outstanding. "
                        "Record remaining payment or confirm closure with force_waive_remaining=true."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            loan.status = Loan.Status.CLOSED
            loan.closed_at = timezone.localdate()
            loan.save(update_fields=["status", "closed_at", "updated_at"])
            loan.schedule_items.exclude(status=LoanScheduleItem.Status.PAID).update(
                status=LoanScheduleItem.Status.WAIVED
            )
            recalculate_customer_trust_score(
                loan.customer,
                trigger_event=TrustScoreHistory.TriggerEvent.LOAN_CLOSED,
                reason=f"Loan {loan.loan_code} closed. {notes}".strip(),
                changed_by=request.user,
            )
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.STATUS_CHANGE,
                entity_type="Loan",
                entity_id=str(loan.id),
                description=f"Closed loan {loan.loan_code}. {notes}".strip(),
                after_state={"status": "CLOSED", "closed_at": loan.closed_at.isoformat()},
                request=request,
            )
        return Response(LoanSerializer(loan).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole])
    def cancel(self, request, pk=None):
        loan = self.get_object()
        if loan.payments.filter(status=Payment.Status.CONFIRMED).exists():
            return Response(
                {"detail": "Cannot cancel a loan that already has confirmed payments. Reverse payments first."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        reason = request.data.get("reason", "Loan cancelled by administrator.")
        with transaction.atomic():
            loan.status = Loan.Status.CANCELLED
            loan.closed_at = timezone.localdate()
            loan.save(update_fields=["status", "closed_at", "updated_at"])
            loan.schedule_items.update(status=LoanScheduleItem.Status.WAIVED)
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.STATUS_CHANGE,
                entity_type="Loan",
                entity_id=str(loan.id),
                description=f"Cancelled loan {loan.loan_code}: {reason}",
                after_state={"status": "CANCELLED"},
                request=request,
            )
        return Response(LoanSerializer(loan).data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="skip-schedule-item")
    def skip_schedule_item(self, request, pk=None):
        """Allow administrator to skip/defer a scheduled monthly due (to pay with a later month) or unskip it."""
        from apps.payments.services import _reallocate_schedule_items_for_loan

        loan = self.get_object()
        item_id = request.data.get("schedule_item_id")
        if not item_id:
            return Response({"detail": "schedule_item_id is required."}, status=status.HTTP_400_BAD_REQUEST)
        item = get_object_or_404(LoanScheduleItem, pk=item_id, loan=loan)
        if item.status in (LoanScheduleItem.Status.PAID, LoanScheduleItem.Status.WAIVED):
            return Response(
                {"detail": "Paid or waived schedule items cannot be skipped."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        skip = bool(request.data.get("skip", True))
        reason = (request.data.get("reason") or "").strip()
        with transaction.atomic():
            item.is_skipped = skip
            item.skip_reason = (reason or "Skipped to collect with next month") if skip else ""
            item.save(update_fields=["is_skipped", "skip_reason", "updated_at"])
            _reallocate_schedule_items_for_loan(loan)
            refresh_loan_status(loan)
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.UPDATE,
                entity_type="LoanScheduleItem",
                entity_id=str(item.id),
                description=(
                    f"{'Skipped' if skip else 'Unskipped'} {item.due_date.strftime('%b %Y')} (#{item.installment_number}) on {loan.loan_code}."
                ),
                after_state={"is_skipped": item.is_skipped, "skip_reason": item.skip_reason},
                request=request,
            )
        item.refresh_from_db()
        return Response(
            {
                "schedule_item": LoanScheduleItemSerializer(item).data,
                "loan": LoanSerializer(loan).data,
            }
        )

    @action(detail=False, methods=["get"], url_path="exposure-warning")
    def exposure_warning(self, request):
        customer_id = request.query_params.get("customer")
        if not customer_id:
            return Response({"detail": "customer query parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        customer = get_object_or_404(Customer, pk=customer_id)
        proposed = to_decimal(request.query_params.get("proposed_principal"), ZERO) or ZERO
        return Response(check_customer_exposure(customer, proposed_principal=proposed, user=request.user))


class DeadlinesBoardView(APIView):
    """
    Upcoming Deadlines and Overdue Management page API.
    Sections: today, tomorrow, next_7_days, next_30_days, overdue, recently_collected.
    Never shows already settled payments as pending.
    """

    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        from apps.interest.engine import add_months
        from apps.payments.services import _reallocate_schedule_items_for_loan

        today = timezone.localdate()
        tomorrow = today + datetime.timedelta(days=1)
        in_7_days = today + datetime.timedelta(days=7)
        in_30_days = max(today + datetime.timedelta(days=30), add_months(today, 1))

        customer_id = request.query_params.get("customer")
        loan_id = request.query_params.get("loan")
        status_filter = request.query_params.get("status")
        date_from = request.query_params.get("date_from")
        date_to = request.query_params.get("date_to")

        open_loans = Loan.objects.select_related("customer").exclude(
            status__in=[Loan.Status.CLOSED, Loan.Status.CANCELLED]
        )
        if customer_id:
            open_loans = open_loans.filter(customer_id=customer_id)
        if loan_id:
            open_loans = open_loans.filter(id=loan_id)

        # Ensure every open loan has generated schedule items and up-to-date paid allocation & status
        for ln in open_loans:
            if not ln.schedule_items.exists() and not ln.is_imported:
                created_items = generate_loan_schedule(ln)
                if created_items:
                    _reallocate_schedule_items_for_loan(ln)
            refresh_loan_status(ln, as_of_date=today)

        items_qs = LoanScheduleItem.objects.select_related("loan", "loan__customer").filter(
            loan__in=open_loans
        ).exclude(status__in=[LoanScheduleItem.Status.PAID, LoanScheduleItem.Status.WAIVED])

        if date_from:
            items_qs = items_qs.filter(due_date__gte=date_from)
        if date_to:
            items_qs = items_qs.filter(due_date__lte=date_to)

        entries = []
        loans_with_open_schedule = set()
        for item in items_qs.order_by("due_date"):
            loans_with_open_schedule.add(item.loan_id)
            remaining = max(ZERO, item.expected_total - item.paid_amount)
            if remaining <= ZERO:
                continue
            delta = (item.due_date - today).days
            is_skipped = bool(item.is_skipped or item.status == LoanScheduleItem.Status.SKIPPED)
            if is_skipped:
                computed_status = "SKIPPED"
            else:
                computed_status = "OVERDUE" if delta < 0 else ("PARTIAL" if item.paid_amount > ZERO else "PENDING")
            if status_filter and computed_status != status_filter:
                continue
            entries.append(
                {
                    "id": str(item.id),
                    "schedule_item_id": str(item.id),
                    "loan_id": str(item.loan_id),
                    "loan_code": item.loan.loan_code,
                    "customer_id": str(item.loan.customer_id),
                    "customer_code": item.loan.customer.customer_code,
                    "customer_name": item.loan.customer.full_name,
                    "customer_mobile": item.loan.customer.primary_mobile,
                    "month_label": item.due_date.strftime("%b %Y"),
                    "installment_number": item.installment_number,
                    "expected_amount": f"{remaining:.2f}",
                    "due_date": item.due_date.isoformat(),
                    "days_remaining": max(0, delta),
                    "overdue_days": 0 if is_skipped else (abs(delta) if delta < 0 else 0),
                    "is_skipped": is_skipped,
                    "skip_reason": item.skip_reason,
                    "payment_status": computed_status,
                }
            )

        # Also include open loans that have a due_date directly on Loan without open schedule items
        for ln in open_loans:
            if ln.id in loans_with_open_schedule or not ln.due_date:
                continue
            if date_from and ln.due_date.isoformat() < date_from:
                continue
            if date_to and ln.due_date.isoformat() > date_to:
                continue
            summary = calculate_loan_financial_summary(ln, as_of_date=today)
            if summary.total_contractual_due <= ZERO:
                continue
            delta = (ln.due_date - today).days
            computed_status = "OVERDUE" if delta < 0 else ("PARTIAL" if summary.principal_repaid > ZERO else "PENDING")
            if status_filter and computed_status != status_filter:
                continue
            entries.append(
                {
                    "id": f"loan-{ln.id}",
                    "schedule_item_id": None,
                    "loan_id": str(ln.id),
                    "loan_code": ln.loan_code,
                    "customer_id": str(ln.customer_id),
                    "customer_code": ln.customer.customer_code,
                    "customer_name": ln.customer.full_name,
                    "customer_mobile": ln.customer.primary_mobile,
                    "expected_amount": f"{summary.total_contractual_due:.2f}",
                    "due_date": ln.due_date.isoformat(),
                    "days_remaining": max(0, delta),
                    "overdue_days": abs(delta) if delta < 0 else 0,
                    "payment_status": computed_status,
                }
            )

        entries.sort(key=lambda x: x["due_date"])

        skipped_list = [e for e in entries if e.get("is_skipped")]
        overdue = [e for e in entries if e["overdue_days"] > 0 and not e.get("is_skipped")]
        today_list = [e for e in entries if e["due_date"] == today.isoformat() and not e.get("is_skipped")]
        tomorrow_list = [e for e in entries if e["due_date"] == tomorrow.isoformat() and not e.get("is_skipped")]
        next_7_days = [
            e for e in entries if today.isoformat() <= e["due_date"] <= in_7_days.isoformat() and not e.get("is_skipped")
        ]
        next_30_days = [
            e for e in entries if today.isoformat() <= e["due_date"] <= in_30_days.isoformat() and not e.get("is_skipped")
        ]
        # For each loan, also pick nearest non-skipped upcoming payment so 'upcoming' isn't cluttered
        seen_upcoming_loans = set()
        upcoming_next_per_loan = []
        for e in entries:
            if not e.get("is_skipped") and e["due_date"] >= today.isoformat() and e["loan_id"] not in seen_upcoming_loans:
                seen_upcoming_loans.add(e["loan_id"])
                upcoming_next_per_loan.append(e)

        # Recently collected payments (last 30 days)
        recent_qs = Payment.objects.select_related("customer", "loan").filter(
            status=Payment.Status.CONFIRMED,
            payment_date__gte=today - datetime.timedelta(days=30),
        )
        if customer_id:
            recent_qs = recent_qs.filter(customer_id=customer_id)
        if loan_id:
            recent_qs = recent_qs.filter(loan_id=loan_id)

        recently_collected = [
            {
                "payment_id": str(p.id),
                "payment_reference": p.payment_reference,
                "loan_id": str(p.loan_id),
                "loan_code": p.loan.loan_code,
                "customer_id": str(p.customer_id),
                "customer_name": p.customer.full_name,
                "customer_mobile": p.customer.primary_mobile,
                "amount": f"{p.total_amount:.2f}",
                "principal_component": f"{p.principal_component:.2f}",
                "interest_component": f"{p.interest_component:.2f}",
                "payment_date": p.payment_date.isoformat(),
                "payment_mode": p.payment_mode,
            }
            for p in recent_qs.order_by("-payment_date", "-created_at")[:30]
        ]

        return Response(
            {
                "as_of_date": today.isoformat(),
                "counts": {
                    "overdue": len(overdue),
                    "today": len(today_list),
                    "tomorrow": len(tomorrow_list),
                    "next_7_days": len(next_7_days),
                    "next_30_days": len(next_30_days),
                    "upcoming": len(upcoming_next_per_loan),
                    "skipped": len(skipped_list),
                    "recently_collected": len(recently_collected),
                },
                "overdue": overdue,
                "today": today_list,
                "tomorrow": tomorrow_list,
                "next_7_days": next_7_days,
                "next_30_days": next_30_days,
                "upcoming": upcoming_next_per_loan,
                "skipped": skipped_list,
                "recently_collected": recently_collected,
            }
        )
