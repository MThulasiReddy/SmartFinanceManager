from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.code_gen import generate_sequential_code
from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.payments.models import Payment


class FinancialTransaction(UUIDTimeStampedModel):
    """
    Immutable financial ledger entry across all customer loans.
    Never deleted; corrections are represented via reversal/adjustment transactions.
    """

    class TransactionType(models.TextChoices):
        LOAN_DISBURSEMENT = "LOAN_DISBURSEMENT", "Loan Disbursement"
        PRINCIPAL_REPAYMENT = "PRINCIPAL_REPAYMENT", "Principal Repayment"
        INTEREST_PAYMENT = "INTEREST_PAYMENT", "Interest Received"
        OTHER_CHARGE_PAYMENT = "OTHER_CHARGE_PAYMENT", "Other Charge Received"
        PAYMENT_REVERSAL = "PAYMENT_REVERSAL", "Payment Reversal"
        INTEREST_ADJUSTMENT = "INTEREST_ADJUSTMENT", "Interest Adjustment"
        LOAN_CANCELLATION = "LOAN_CANCELLATION", "Loan Cancellation"

    transaction_code = models.CharField(max_length=24, unique=True, db_index=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="financial_transactions")
    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, null=True, blank=True, related_name="financial_transactions")
    payment = models.ForeignKey(
        Payment,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="financial_transactions",
    )
    transaction_date = models.DateField(db_index=True)
    transaction_type = models.CharField(max_length=32, choices=TransactionType.choices, db_index=True)
    debit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    credit_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    principal_delta = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    interest_delta = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    payment_mode = models.CharField(max_length=20, blank=True)
    description = models.TextField()
    reference_number = models.CharField(max_length=100, blank=True)
    is_reversal = models.BooleanField(default=False)
    reverses_transaction = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="reversed_by",
    )
    is_imported = models.BooleanField(default=False, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["transaction_date", "created_at"]
        indexes = [
            models.Index(fields=["customer", "transaction_date"]),
            models.Index(fields=["loan", "transaction_date"]),
            models.Index(fields=["transaction_type", "transaction_date"]),
        ]

    def save(self, *args, **kwargs):
        if not self.transaction_code:
            self.transaction_code = generate_sequential_code(
                FinancialTransaction, "transaction_code", "TXN", width=5
            )
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Financial transactions cannot be deleted. Record a reversal entry instead.")

    def __str__(self):
        return f"{self.transaction_code} | {self.transaction_date} | {self.transaction_type}"
