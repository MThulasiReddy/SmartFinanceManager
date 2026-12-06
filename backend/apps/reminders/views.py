import urllib.parse
from decimal import Decimal
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO, format_inr, to_decimal
from apps.core.permissions import IsAdminOrStaff
from apps.core.phone_utils import format_whatsapp_number, normalize_indian_mobile
from apps.customers.models import Customer
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan, LoanScheduleItem
from .models import ReminderHistory


def build_default_reminder_message(
    *,
    customer: Customer,
    loan: Loan | None,
    template_type: str,
    amount: Decimal,
    due_date_str: str,
) -> str:
    loan_label = loan.loan_code if loan else "your account"
    amt_str = f"{amount:,.2f}"
    if template_type == ReminderHistory.TemplateType.OVERDUE_ALERT:
        return (
            f"Hello {customer.full_name},\n\n"
            f"This is a gentle reminder regarding your overdue payment for loan {loan_label}.\n\n"
            f"Amount due: ₹{amt_str} (Due date: {due_date_str or 'Pending'}).\n\n"
            "Please arrange the payment at your earliest convenience or contact us if already paid.\n\n"
            "Thank you."
        )
    return (
        f"Hello {customer.full_name},\n\n"
        f"This is a friendly reminder regarding your loan {loan_label}.\n\n"
        f"Your payment of ₹{amt_str} is due on {due_date_str or 'the upcoming due date'}.\n\n"
        "Please contact us if you have already completed the payment.\n\n"
        "Thank you."
    )


class ReminderHistorySerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    customer_code = serializers.CharField(source="customer.customer_code", read_only=True)
    loan_code = serializers.CharField(source="loan.loan_code", read_only=True, default="")
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    class Meta:
        model = ReminderHistory
        fields = [
            "id",
            "customer",
            "customer_code",
            "customer_name",
            "loan",
            "loan_code",
            "schedule_item",
            "template_type",
            "channel",
            "status",
            "status_display",
            "recipient_mobile",
            "message_text",
            "whatsapp_url",
            "due_amount_snapshot",
            "due_date_snapshot",
            "created_at",
        ]


class ReminderPreviewView(APIView):
    """Build editable WhatsApp reminder preview using actual customer/loan records."""

    permission_classes = [IsAdminOrStaff]

    def get(self, request):
        customer_id = request.query_params.get("customer")
        if not customer_id:
            return Response({"detail": "customer parameter is required."}, status=status.HTTP_400_BAD_REQUEST)
        customer = get_object_or_404(Customer, pk=customer_id)
        loan_id = request.query_params.get("loan")
        schedule_id = request.query_params.get("schedule_item")
        template_type = request.query_params.get("template_type", ReminderHistory.TemplateType.UPCOMING_DUE)

        loan = get_object_or_404(Loan, pk=loan_id) if loan_id else None
        schedule_item = get_object_or_404(LoanScheduleItem, pk=schedule_id) if schedule_id else None

        amount = ZERO
        due_date_str = ""
        if schedule_item:
            amount = max(ZERO, schedule_item.expected_total - schedule_item.paid_amount)
            due_date_str = schedule_item.due_date.strftime("%d %b %Y")
            loan = schedule_item.loan
        elif loan:
            summary = calculate_loan_financial_summary(loan)
            amount = summary.total_contractual_due
            if loan.due_date:
                due_date_str = loan.due_date.strftime("%d %b %Y")

        norm_mobile, is_valid, wa_digits = normalize_indian_mobile(customer.primary_mobile)
        message_text = build_default_reminder_message(
            customer=customer,
            loan=loan,
            template_type=template_type,
            amount=amount,
            due_date_str=due_date_str,
        )
        encoded = urllib.parse.quote(message_text)
        wa_url = f"https://wa.me/{wa_digits}?text={encoded}" if wa_digits else ""

        return Response(
            {
                "customer_id": str(customer.id),
                "customer_name": customer.full_name,
                "loan_id": str(loan.id) if loan else None,
                "loan_code": loan.loan_code if loan else None,
                "recipient_mobile": norm_mobile,
                "whatsapp_digits": wa_digits,
                "is_valid_mobile": is_valid,
                "template_type": template_type,
                "due_amount": f"{amount:.2f}",
                "due_date": (schedule_item.due_date.isoformat() if schedule_item else (loan.due_date.isoformat() if loan and loan.due_date else None)),
                "message_text": message_text,
                "whatsapp_url": wa_url,
            }
        )


class ReminderShareCreateSerializer(serializers.Serializer):
    customer = serializers.PrimaryKeyRelatedField(queryset=Customer.objects.all())
    loan = serializers.PrimaryKeyRelatedField(queryset=Loan.objects.all(), required=False, allow_null=True)
    schedule_item = serializers.PrimaryKeyRelatedField(
        queryset=LoanScheduleItem.objects.all(), required=False, allow_null=True
    )
    template_type = serializers.ChoiceField(
        choices=ReminderHistory.TemplateType.choices,
        default=ReminderHistory.TemplateType.UPCOMING_DUE,
    )
    recipient_mobile = serializers.CharField(max_length=32)
    message_text = serializers.CharField(min_length=3)
    due_amount_snapshot = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, default=ZERO)
    due_date_snapshot = serializers.DateField(required=False, allow_null=True)


class ReminderListCreateView(generics.ListCreateAPIView):
    serializer_class = ReminderHistorySerializer
    permission_classes = [IsAdminOrStaff]
    filterset_fields = ["customer", "loan", "template_type", "status"]

    def get_queryset(self):
        return ReminderHistory.objects.select_related("customer", "loan").all()

    def create(self, request, *args, **kwargs):
        serializer = ReminderShareCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        d = serializer.validated_data

        norm_mobile, is_valid, wa_digits = normalize_indian_mobile(d["recipient_mobile"])
        if not is_valid:
            return Response(
                {"detail": "Recipient mobile must be a valid 10-digit Indian mobile number."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        encoded_text = urllib.parse.quote(d["message_text"])
        whatsapp_url = f"https://wa.me/{wa_digits}?text={encoded_text}"

        with transaction.atomic():
            reminder = ReminderHistory.objects.create(
                customer=d["customer"],
                loan=d.get("loan"),
                schedule_item=d.get("schedule_item"),
                template_type=d["template_type"],
                channel=ReminderHistory.Channel.WHATSAPP_CLICK_TO_CHAT,
                status=ReminderHistory.Status.SHARE_INITIATED,
                recipient_mobile=wa_digits,
                message_text=d["message_text"],
                whatsapp_url=whatsapp_url,
                due_amount_snapshot=d.get("due_amount_snapshot", ZERO),
                due_date_snapshot=d.get("due_date_snapshot"),
                sent_by=request.user,
            )
            log_audit_event(
                actor=request.user,
                action=AuditLog.Action.REMINDER_SHARE,
                entity_type="ReminderHistory",
                entity_id=str(reminder.id),
                description=(
                    f"Initiated WhatsApp reminder share for {d['customer'].customer_code} "
                    f"({wa_digits}). Note: Click-to-chat initiation does not guarantee delivery."
                ),
                after_state={"recipient_mobile": wa_digits, "status": reminder.status},
                request=request,
            )

        return Response(ReminderHistorySerializer(reminder).data, status=status.HTTP_201_CREATED)
