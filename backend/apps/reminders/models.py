from decimal import Decimal
from django.conf import settings
from django.db import models

from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer
from apps.loans.models import Loan, LoanScheduleItem


class ReminderHistory(UUIDTimeStampedModel):
    class TemplateType(models.TextChoices):
        UPCOMING_DUE = "UPCOMING_DUE", "Upcoming Payment Reminder"
        OVERDUE_ALERT = "OVERDUE_ALERT", "Overdue Payment Reminder"
        CUSTOM = "CUSTOM", "Custom Message"

    class Channel(models.TextChoices):
        WHATSAPP_CLICK_TO_CHAT = "WHATSAPP_CLICK_TO_CHAT", "WhatsApp Click-to-Chat"
        WHATSAPP_BUSINESS_API = "WHATSAPP_BUSINESS_API", "WhatsApp Business API (Future)"

    class Status(models.TextChoices):
        SHARE_INITIATED = "SHARE_INITIATED", "Sharing Attempt Initiated (Click-to-Chat)"
        FAILED_VALIDATION = "FAILED_VALIDATION", "Invalid Recipient Number"
        API_SENT = "API_SENT", "API Sent"
        API_DELIVERED = "API_DELIVERED", "API Delivered"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="reminder_history")
    loan = models.ForeignKey(Loan, on_delete=models.SET_NULL, null=True, blank=True, related_name="reminder_history")
    schedule_item = models.ForeignKey(
        LoanScheduleItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reminder_history",
    )
    template_type = models.CharField(max_length=24, choices=TemplateType.choices, default=TemplateType.UPCOMING_DUE)
    channel = models.CharField(
        max_length=32,
        choices=Channel.choices,
        default=Channel.WHATSAPP_CLICK_TO_CHAT,
    )
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.SHARE_INITIATED)
    recipient_mobile = models.CharField(max_length=32)
    message_text = models.TextField()
    whatsapp_url = models.TextField(blank=True)
    due_amount_snapshot = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    due_date_snapshot = models.DateField(null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["customer", "-created_at"]),
            models.Index(fields=["loan", "-created_at"]),
        ]
