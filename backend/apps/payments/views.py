from django.http import HttpResponse
from django_filters import rest_framework as df_filters
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrStaffReadOnly, IsAdminRole
from .models import Payment, Receipt
from .receipt_pdf import build_receipt_pdf_bytes
from .serializers import PaymentCorrectionSerializer, PaymentCreateSerializer, PaymentSerializer
from .services import delete_payment, record_payment, reverse_or_correct_payment, update_payment


class PaymentFilter(df_filters.FilterSet):
    date_from = df_filters.DateFilter(field_name="payment_date", lookup_expr="gte")
    date_to = df_filters.DateFilter(field_name="payment_date", lookup_expr="lte")

    class Meta:
        model = Payment
        fields = ["customer", "loan", "payment_mode", "status", "is_imported", "date_from", "date_to"]


class PaymentViewSet(viewsets.ModelViewSet):
    queryset = Payment.objects.select_related("customer", "loan").prefetch_related(
        "allocations", "receipts", "target_schedule_items"
    ).all()
    permission_classes = [IsAdminOrStaffReadOnly]
    filterset_class = PaymentFilter
    search_fields = [
        "payment_reference",
        "reference_number",
        "customer__full_name",
        "customer__customer_code",
        "loan__loan_code",
    ]
    ordering_fields = ["payment_date", "total_amount", "created_at"]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def partial_update(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return Response(
                {"detail": "Only a superuser can edit recorded payments directly."},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment = self.get_object()
        updated = update_payment(payment=payment, data=request.data, user=request.user, request=request)
        return Response(PaymentSerializer(updated).data)

    def destroy(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            return Response(
                {"detail": "Only a superuser can delete recorded payments."},
                status=status.HTTP_403_FORBIDDEN,
            )
        payment = self.get_object()
        summary = delete_payment(payment=payment, user=request.user, request=request)
        return Response({"detail": f"Payment {summary['payment_reference']} deleted.", **summary}, status=status.HTTP_200_OK)

    def get_serializer_class(self):
        if self.action == "create":
            return PaymentCreateSerializer
        return PaymentSerializer

    def create(self, request, *args, **kwargs):
        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        payment, created = record_payment(
            customer=d["customer"],
            loan=d["loan"],
            payment_date=d["payment_date"],
            total_amount=d["total_amount"],
            principal_component=d.get("principal_component", 0),
            interest_component=d.get("interest_component", 0),
            other_charges_component=d.get("other_charges_component", 0),
            payment_category=d.get("payment_category"),
            payment_mode=d["payment_mode"],
            reference_number=d.get("reference_number", ""),
            notes=d.get("notes", ""),
            idempotency_key=d.get("idempotency_key"),
            target_schedule_items=d.get("target_schedule_items", []),
            for_months_label=d.get("for_months_label", ""),
            record_in_cashbook=d.get("record_in_cashbook", True),
            user=request.user,
            request=request,
        )
        return Response(
            PaymentSerializer(payment).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAdminRole], url_path="correct")
    def correct(self, request, pk=None):
        """Reverse or correct a payment without permanently deleting financial history."""
        payment = self.get_object()
        serializer = PaymentCorrectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data
        corrected_data = None
        if d.get("create_corrected_payment"):
            corrected_data = {
                "payment_date": d.get("payment_date", payment.payment_date),
                "total_amount": d["total_amount"],
                "principal_component": d.get("principal_component", 0),
                "interest_component": d.get("interest_component", 0),
                "other_charges_component": d.get("other_charges_component", 0),
                "payment_category": d.get("payment_category"),
                "payment_mode": d.get("payment_mode", payment.payment_mode),
                "reference_number": d.get("reference_number", payment.reference_number),
                "notes": d.get("notes", ""),
                "target_schedule_items": d.get("target_schedule_items", []),
                "for_months_label": d.get("for_months_label", ""),
            }
        result = reverse_or_correct_payment(
            payment=payment,
            reason=d["reason"],
            corrected_data=corrected_data,
            user=request.user,
            request=request,
        )
        return Response(
            {
                "reversed_payment": PaymentSerializer(result["reversed_payment"]).data,
                "replacement_payment": (
                    PaymentSerializer(result["replacement_payment"]).data
                    if result["replacement_payment"]
                    else None
                ),
            }
        )

    @action(detail=True, methods=["get"], url_path="receipt-pdf")
    def receipt_pdf(self, request, pk=None):
        payment = self.get_object()
        version = request.query_params.get("version")
        if version:
            receipt = payment.receipts.filter(version=int(version)).first()
        else:
            receipt = payment.receipts.order_by("-version").first()
        if not receipt:
            return Response({"detail": "Receipt not found."}, status=status.HTTP_404_NOT_FOUND)
        pdf_bytes = build_receipt_pdf_bytes(receipt)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{receipt.receipt_number}.pdf"'
        return resp
