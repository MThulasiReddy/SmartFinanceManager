import datetime
from django.db import transaction
from django.utils import timezone
from django_filters import rest_framework as df_filters
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO
from apps.core.permissions import IsAdminOrStaffReadOnly, IsAdminRole
from .models import CashbookEntry
from .services import compute_cashbook_summary


class CashbookEntrySerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True, default="")
    loan_code = serializers.CharField(source="loan.loan_code", read_only=True, default="")
    entry_type_display = serializers.CharField(source="get_entry_type_display", read_only=True)
    payment_mode_display = serializers.CharField(source="get_payment_mode_display", read_only=True)

    class Meta:
        model = CashbookEntry
        fields = [
            "id",
            "entry_date",
            "entry_type",
            "entry_type_display",
            "flow_direction",
            "amount",
            "payment_mode",
            "payment_mode_display",
            "customer",
            "customer_name",
            "loan",
            "loan_code",
            "description",
            "reference_number",
            "is_system_generated",
            "is_reversed",
            "created_at",
        ]


class ManualCashbookEntrySerializer(serializers.Serializer):
    entry_date = serializers.DateField()
    entry_type = serializers.ChoiceField(
        choices=[
            (CashbookEntry.EntryType.OPENING_BALANCE, "Opening Balance"),
            (CashbookEntry.EntryType.OTHER_INFLOW, "Other Cash Inflow"),
            (CashbookEntry.EntryType.OTHER_OUTFLOW, "Other Cash Outflow"),
        ]
    )
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    payment_mode = serializers.ChoiceField(choices=CashbookEntry.PaymentMode.choices, default=CashbookEntry.PaymentMode.CASH)
    description = serializers.CharField(min_length=2)
    reference_number = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def validate_amount(self, value):
        if value <= ZERO:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return value


class CashbookEntryFilter(df_filters.FilterSet):
    date_from = df_filters.DateFilter(field_name="entry_date", lookup_expr="gte")
    date_to = df_filters.DateFilter(field_name="entry_date", lookup_expr="lte")

    class Meta:
        model = CashbookEntry
        fields = ["entry_type", "flow_direction", "payment_mode", "is_reversed", "date_from", "date_to"]


class CashbookListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsAdminOrStaffReadOnly]
    filterset_class = CashbookEntryFilter
    search_fields = ["description", "reference_number", "customer__full_name", "loan__loan_code"]

    def get_queryset(self):
        return CashbookEntry.objects.select_related("customer", "loan").all()

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ManualCashbookEntrySerializer
        return CashbookEntrySerializer

    def create(self, request, *args, **kwargs):
        serializer = ManualCashbookEntrySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        if d["entry_type"] == CashbookEntry.EntryType.OPENING_BALANCE:
            flow = CashbookEntry.FlowDirection.OPENING
        elif d["entry_type"] == CashbookEntry.EntryType.OTHER_INFLOW:
            flow = CashbookEntry.FlowDirection.INFLOW
        else:
            flow = CashbookEntry.FlowDirection.OUTFLOW

        with transaction.atomic():
            entry = CashbookEntry.objects.create(
                entry_date=d["entry_date"],
                entry_type=d["entry_type"],
                flow_direction=flow,
                amount=d["amount"],
                payment_mode=d["payment_mode"],
                description=d["description"],
                reference_number=d.get("reference_number", ""),
                is_system_generated=False,
                created_by=request.user,
            )
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.CREATE,
                entity_type="CashbookEntry",
                entity_id=str(entry.id),
                description=f"Added manual cashbook entry ({entry.entry_type}): ₹{entry.amount} on {entry.entry_date}",
                after_state={"entry_type": entry.entry_type, "amount": str(entry.amount), "mode": entry.payment_mode},
                request=request,
            )
        return Response(CashbookEntrySerializer(entry).data, status=status.HTTP_201_CREATED)


class CashbookSummaryView(APIView):
    permission_classes = [IsAdminOrStaffReadOnly]

    def get(self, request):
        today = timezone.localdate()
        view_mode = request.query_params.get("view", "daily")
        payment_mode = request.query_params.get("payment_mode", "ALL")

        date_from_str = request.query_params.get("date_from")
        date_to_str = request.query_params.get("date_to")

        if date_from_str and date_to_str:
            date_from = datetime.date.fromisoformat(date_from_str)
            date_to = datetime.date.fromisoformat(date_to_str)
        elif view_mode == "monthly":
            date_from = today.replace(day=1)
            date_to = today
        else:
            target = datetime.date.fromisoformat(date_from_str) if date_from_str else today
            date_from = target
            date_to = target

        summary = compute_cashbook_summary(date_from=date_from, date_to=date_to, payment_mode=payment_mode)
        entries = CashbookEntry.objects.select_related("customer", "loan").filter(
            entry_date__gte=date_from,
            entry_date__lte=date_to,
        )
        if payment_mode and payment_mode != "ALL":
            entries = entries.filter(payment_mode=payment_mode)

        return Response(
            {
                "summary": summary,
                "entries": CashbookEntrySerializer(entries, many=True).data,
            }
        )
