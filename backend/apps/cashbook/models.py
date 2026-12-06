from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.payments.models import Payment
from apps.transactions.models import FinancialTransaction


class CashbookEntry(UUIDTimeStampedModel):
    class EntryType(models.TextChoices):
        OPENING_BALANCE = "OPENING_BALANCE", "Opening Cash Balance"
        LOAN_DISBURSEMENT = "LOAN_DISBURSEMENT", "New Loan Given"
        PRINCIPAL_RECEIVED = "PRINCIPAL_RECEIVED", "Principal Received"
        INTEREST_RECEIVED = "INTEREST_RECEIVED", "Interest Received"
        OTHER_INFLOW = "OTHER_INFLOW", "Other Cash Inflow"
        OTHER_OUTFLOW = "OTHER_OUTFLOW", "Other Cash Outflow"

    class FlowDirection(models.TextChoices):
        OPENING = "OPENING", "Opening"
        INFLOW = "INFLOW", "Inflow"
        OUTFLOW = "OUTFLOW", "Outflow"

    class PaymentMode(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        CHEQUE = "CHEQUE", "Cheque"
        OTHER = "OTHER", "Other"

    entry_date = models.DateField(db_index=True)
    entry_type = models.CharField(max_length=24, choices=EntryType.choices, db_index=True)
    flow_direction = models.CharField(max_length=12, choices=FlowDirection.choices, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_mode = models.CharField(max_length=20, choices=PaymentMode.choices, default=PaymentMode.CASH, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, null=True, blank=True, related_name="cashbook_entries")
    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, null=True, blank=True, related_name="cashbook_entries")
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, null=True, blank=True, related_name="cashbook_entries")
    financial_transaction = models.ForeignKey(
        FinancialTransaction,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="cashbook_entries",
    )
    description = models.TextField()
    reference_number = models.CharField(max_length=100, blank=True)
    is_system_generated = models.BooleanField(default=True)
    is_reversed = models.BooleanField(default=False, db_index=True)
    reversed_by_entry = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reverses_entries",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-entry_date", "-created_at"]
        indexes = [
            models.Index(fields=["entry_date", "entry_type"]),
            models.Index(fields=["entry_date", "payment_mode"]),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError("Cashbook entries are immutable and cannot be deleted.")

    def __str__(self):
        return f"{self.entry_date} | {self.entry_type} | ₹{self.amount}"
