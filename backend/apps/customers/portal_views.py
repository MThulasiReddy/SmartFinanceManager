from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.decimal_utils import ZERO
from apps.core.permissions import IsCustomerUser
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan, LoanScheduleItem
from apps.loans.serializers import LoanSerializer
from apps.loans.services import refresh_loan_status
from apps.payments.models import Payment
from apps.payments.receipt_pdf import build_receipt_pdf_bytes
from apps.payments.serializers import PaymentSerializer
from apps.trust_score.services import recalculate_customer_trust_score
from apps.trust_score.views import CustomerTrustScoreSerializer
from .ledger_utils import build_customer_ledger_rows, render_customer_ledger_response
from .serializers import CustomerSerializer
from .services import compute_customer_portfolio_metrics, resolve_customer_for_user


class CustomerPortalDashboardView(APIView):
    """
    Strictly scoped endpoint for authenticated CUSTOMER users.
    Returns ONLY their own profile, loans, upcoming/overdue dues, repayments, ledger, and trust score.
    """

    permission_classes = [IsCustomerUser]

    def get(self, request):
        customer = resolve_customer_for_user(request.user)
        today = timezone.localdate()

        if customer is None:
            user = request.user
            return Response(
                {
                    "has_linked_customer": False,
                    "customer": {
                        "id": str(user.id),
                        "customer_code": "USER",
                        "full_name": user.full_name or user.username,
                        "primary_mobile": user.phone_number or "",
                        "joining_date": user.created_at.date().isoformat() if getattr(user, "created_at", None) else today.isoformat(),
                        "status": "ACTIVE" if user.is_active else "INACTIVE",
                    },
                    "summary": {
                        "active_loans_count": 0,
                        "closed_loans_count": 0,
                        "total_original_principal": "0.00",
                        "total_principal_repaid": "0.00",
                        "total_interest_collected": "0.00",
                        "outstanding_principal": "0.00",
                        "outstanding_interest": "0.00",
                        "total_amount_due": "0.00",
                        "nearest_deadline": None,
                    },
                    "active_loans": [],
                    "closed_loans": [],
                    "dues": [],
                    "repayment_history": [],
                    "ledger": [],
                    "trust_score": {"score": 75, "category": "GOOD"},
                }
            )

        loans = list(customer.loans.all().order_by("-loan_start_date"))
        for ln in loans:
            if ln.status not in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
                refresh_loan_status(ln, as_of_date=today)

        metrics = compute_customer_portfolio_metrics(customer)
        active_loans = [
            ln for ln in loans if ln.status in Loan.OPEN_STATUSES
        ]
        closed_loans = [ln for ln in loans if ln.status == Loan.Status.CLOSED]

        # Build dues strictly for this customer's open loans
        dues = []
        loans_with_open_schedule = set()
        sched_items = (
            LoanScheduleItem.objects.select_related("loan")
            .filter(loan__in=active_loans)
            .exclude(status__in=[LoanScheduleItem.Status.PAID, LoanScheduleItem.Status.WAIVED])
            .order_by("due_date")
        )
        for item in sched_items:
            loans_with_open_schedule.add(item.loan_id)
            rem = max(ZERO, item.expected_total - item.paid_amount)
            if rem <= ZERO:
                continue
            delta = (item.due_date - today).days
            is_skipped = bool(item.is_skipped or item.status == LoanScheduleItem.Status.SKIPPED)
            dues.append(
                {
                    "id": str(item.id),
                    "loan_id": str(item.loan_id),
                    "loan_code": item.loan.loan_code,
                    "installment_number": item.installment_number,
                    "month_label": item.due_date.strftime("%b %Y"),
                    "due_date": item.due_date.isoformat(),
                    "expected_amount": f"{rem:.2f}",
                    "days_remaining": max(0, delta),
                    "overdue_days": 0 if is_skipped else (abs(delta) if delta < 0 else 0),
                    "is_skipped": is_skipped,
                    "status": "SKIPPED" if is_skipped else ("OVERDUE" if delta < 0 else item.status),
                }
            )

        for ln in active_loans:
            if ln.id in loans_with_open_schedule or not ln.due_date:
                continue
            s = calculate_loan_financial_summary(ln, as_of_date=today)
            if s.total_contractual_due <= ZERO:
                continue
            delta = (ln.due_date - today).days
            dues.append(
                {
                    "id": f"loan-{ln.id}",
                    "loan_id": str(ln.id),
                    "loan_code": ln.loan_code,
                    "installment_number": None,
                    "due_date": ln.due_date.isoformat(),
                    "expected_amount": f"{s.total_contractual_due:.2f}",
                    "days_remaining": max(0, delta),
                    "overdue_days": abs(delta) if delta < 0 else 0,
                    "status": "OVERDUE" if delta < 0 else "PENDING",
                }
            )
        dues.sort(key=lambda x: x["due_date"])

        payments = customer.payments.select_related("loan").prefetch_related("receipts", "allocations").order_by(
            "-payment_date", "-created_at"
        )[:50]
        trust_obj = recalculate_customer_trust_score(customer)
        ledger = build_customer_ledger_rows(customer)

        return Response(
            {
                "has_linked_customer": True,
                "customer": CustomerSerializer(customer).data,
                "summary": {
                    "active_loans_count": metrics["active_loans_count"],
                    "closed_loans_count": len(closed_loans),
                    "total_original_principal": f"{metrics['total_original_principal']:.2f}",
                    "total_principal_repaid": f"{metrics['total_principal_repaid']:.2f}",
                    "total_interest_collected": f"{metrics['total_interest_collected']:.2f}",
                    "outstanding_principal": f"{metrics['outstanding_principal']:.2f}",
                    "outstanding_interest": f"{metrics['outstanding_interest']:.2f}",
                    "total_amount_due": f"{(metrics['outstanding_principal'] + metrics['outstanding_interest']):.2f}",
                    "nearest_deadline": metrics["nearest_deadline"].isoformat() if metrics["nearest_deadline"] else None,
                },
                "active_loans": LoanSerializer(active_loans, many=True).data,
                "closed_loans": LoanSerializer(closed_loans, many=True).data,
                "dues": dues,
                "repayment_history": PaymentSerializer(payments, many=True).data,
                "ledger": ledger,
                "trust_score": CustomerTrustScoreSerializer(trust_obj).data,
            }
        )


class CustomerPortalReceiptPdfView(APIView):
    """Allow logged-in customer to download PDF receipt ONLY for their own payments."""

    permission_classes = [IsCustomerUser]

    def get(self, request, payment_id):
        customer = resolve_customer_for_user(request.user)
        if customer is None:
            return Response({"detail": "Customer profile is not linked yet."}, status=status.HTTP_404_NOT_FOUND)
        payment = get_object_or_404(Payment, pk=payment_id, customer=customer)
        receipt = payment.receipts.order_by("-version").first()
        if not receipt:
            return Response({"detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)
        pdf_bytes = build_receipt_pdf_bytes(receipt)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{receipt.receipt_number}.pdf"'
        return resp


class CustomerPortalLedgerExportView(APIView):
    """Allow logged-in customer to download PDF or Excel ledger statement ONLY for themselves."""

    permission_classes = [IsCustomerUser]

    def get(self, request):
        customer = resolve_customer_for_user(request.user)
        if customer is None:
            return Response({"detail": "Customer profile is not linked yet."}, status=status.HTTP_404_NOT_FOUND)
        export_format = (request.query_params.get("export_format") or "pdf").lower()
        rows = build_customer_ledger_rows(
            customer,
            date_from=request.query_params.get("date_from"),
            date_to=request.query_params.get("date_to"),
            loan_id=request.query_params.get("loan"),
        )
        return render_customer_ledger_response(customer, rows, export_format)
