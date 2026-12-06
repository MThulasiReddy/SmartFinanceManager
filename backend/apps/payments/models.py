from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.code_gen import generate_sequential_code
from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer
from apps.loans.models import Loan


class Payment(UUIDTimeStampedModel):
    class PaymentMode(models.TextChoices):
        CASH = "CASH", "Cash"
        UPI = "UPI", "UPI"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        CHEQUE = "CHEQUE", "Cheque"
        OTHER = "OTHER", "Other"

    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        REVERSED = "REVERSED", "Reversed"
        ADJUSTED = "ADJUSTED", "Adjusted"

    payment_reference = models.CharField(max_length=24, unique=True, db_index=True, editable=False)
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="payments")
    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, related_name="payments")
    payment_date = models.DateField(db_index=True)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2)
    principal_component = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    interest_component = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    other_charges_component = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    payment_mode = models.CharField(max_length=20, choices=PaymentMode.choices, default=PaymentMode.CASH)
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)
    target_schedule_items = models.ManyToManyField(
        "loans.LoanScheduleItem",
        blank=True,
        related_name="targeted_payments",
    )
    for_months_label = models.CharField(
        max_length=255,
        blank=True,
        help_text="Month label(s) selected when recording this payment, e.g. 'Feb 2027, Mar 2027'.",
    )
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.CONFIRMED, db_index=True)
    parent_payment = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="child_corrections",
    )
    reversal_reason = models.TextField(blank=True)
    is_imported = models.BooleanField(default=False, db_index=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="recorded_payments",
    )

    class Meta:
        ordering = ["-payment_date", "-created_at"]
        indexes = [
            models.Index(fields=["loan", "status", "payment_date"]),
            models.Index(fields=["customer", "payment_date"]),
        ]

    def clean(self):
        if self.loan_id and self.customer_id and self.loan.customer_id != self.customer_id:
            raise ValidationError("Selected loan does not belong to the selected customer.")
        components_sum = (
            (self.principal_component or Decimal("0.00"))
            + (self.interest_component or Decimal("0.00"))
            + (self.other_charges_component or Decimal("0.00"))
        )
        if components_sum != (self.total_amount or Decimal("0.00")):
            raise ValidationError(
                "Payment components (principal + interest + other charges) must equal total_amount."
            )

    def save(self, *args, **kwargs):
        if not self.payment_reference:
            self.payment_reference = generate_sequential_code(Payment, "payment_reference", "PAY", width=4)
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Payments cannot be permanently deleted. Use reversal or adjustment instead.")

    def __str__(self):
        return f"{self.payment_reference} ({self.loan.loan_code}): ₹{self.total_amount}"


class PaymentAllocation(UUIDTimeStampedModel):
    class AllocationType(models.TextChoices):
        PRINCIPAL = "PRINCIPAL", "Principal"
        INTEREST = "INTEREST", "Interest"
        OTHER_CHARGES = "OTHER_CHARGES", "Other Charges"

    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="allocations")
    loan = models.ForeignKey(Loan, on_delete=models.PROTECT, related_name="payment_allocations")
    allocation_type = models.CharField(max_length=20, choices=AllocationType.choices, db_index=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["loan", "allocation_type"]),
        ]

    def delete(self, *args, **kwargs):
        raise ValidationError("Payment allocations cannot be permanently deleted.")


class Receipt(UUIDTimeStampedModel):
    receipt_number = models.CharField(max_length=24, unique=True, db_index=True, editable=False)
    payment = models.ForeignKey(Payment, on_delete=models.PROTECT, related_name="receipts")
    version = models.PositiveIntegerField(default=1)
    is_latest = models.BooleanField(default=True, db_index=True)
    snapshot_data = models.JSONField(default=dict)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["payment", "version"], name="uniq_payment_receipt_version")
        ]

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = generate_sequential_code(Receipt, "receipt_number", "RCP", width=4)
        super().save(*args, **kwargs)
