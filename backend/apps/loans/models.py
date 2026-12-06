from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.core.code_gen import generate_sequential_code
from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer


class Loan(UUIDTimeStampedModel):
    class LoanType(models.TextChoices):
        # Active simplified loan types
        INTEREST_BASED = "INTEREST_BASED", "Interest-Based Loan"
        FINANCE = "FINANCE", "Finance Loan (Fixed Total Repayment)"
        # Legacy types preserved strictly for existing / imported records until reviewed
        DAILY_INTEREST = "DAILY_INTEREST", "Legacy: Daily Interest"
        WEEKLY_INTEREST = "WEEKLY_INTEREST", "Legacy: Weekly Interest"
        MONTHLY_INTEREST = "MONTHLY_INTEREST", "Legacy: Monthly Interest"
        FIXED_INTEREST = "FIXED_INTEREST", "Legacy: Fixed Interest Amount"
        FLAT_INTEREST = "FLAT_INTEREST", "Legacy: Flat Interest"
        REDUCING_BALANCE = "REDUCING_BALANCE", "Legacy: Reducing Balance Interest"
        FIXED_FINANCE = "FIXED_FINANCE", "Legacy: Fixed Finance"
        CUSTOM = "CUSTOM", "Legacy: Custom Arrangement"

    ACTIVE_LOAN_TYPES = (LoanType.INTEREST_BASED, LoanType.FINANCE)

    class InterestMethod(models.TextChoices):
        DAILY_PERCENTAGE = "DAILY_PERCENTAGE", "Daily Percentage"
        WEEKLY_PERCENTAGE = "WEEKLY_PERCENTAGE", "Weekly Percentage"
        MONTHLY_PERCENTAGE = "MONTHLY_PERCENTAGE", "Monthly Percentage"
        FIXED_AMOUNT = "FIXED_AMOUNT", "Fixed Interest Amount"
        FLAT = "FLAT", "Flat Interest"
        REDUCING_BALANCE = "REDUCING_BALANCE", "Reducing Balance"
        CUSTOM = "CUSTOM", "Custom"

    class InterestPeriod(models.TextChoices):
        DAILY = "DAILY", "Daily"
        WEEKLY = "WEEKLY", "Weekly"
        MONTHLY = "MONTHLY", "Monthly"
        YEARLY = "YEARLY", "Yearly"
        CUSTOM_DAYS = "CUSTOM_DAYS", "Custom Days"
        TOTAL_TERM = "TOTAL_TERM", "Total Term"

    class DayCountConvention(models.TextChoices):
        ACTUAL_365 = "ACTUAL_365", "Actual / 365"
        ACTUAL_360 = "ACTUAL_360", "Actual / 360"
        ACTUAL_ACTUAL = "ACTUAL_ACTUAL", "Actual / Actual (Leap-Year Aware)"
        THIRTY_360 = "THIRTY_360", "30 / 360"
        CALENDAR_MONTH = "CALENDAR_MONTH", "Calendar Month Prorated"

    class RoundingMode(models.TextChoices):
        ROUND_HALF_UP = "ROUND_HALF_UP", "Standard Half-Up (₹0.01)"
        ROUND_DOWN = "ROUND_DOWN", "Round Down (₹0.01)"
        ROUND_UP = "ROUND_UP", "Round Up (₹0.01)"
        NEAREST_RUPEE = "NEAREST_RUPEE", "Nearest Rupee (₹1)"

    class RepaymentSchedule(models.TextChoices):
        DAILY = "DAILY", "Daily"
        WEEKLY = "WEEKLY", "Weekly"
        BIWEEKLY = "BIWEEKLY", "Bi-Weekly"
        MONTHLY = "MONTHLY", "Monthly"
        BULLET = "BULLET", "Single Maturity / Bullet"
        FLEXIBLE = "FLEXIBLE", "Flexible / Open"
        CUSTOM = "CUSTOM", "Custom"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        DUE_SOON = "DUE_SOON", "Due Soon"
        MATURED = "MATURED", "Matured"
        RENEWED = "RENEWED", "Renewed"
        PARTIALLY_REPAID = "PARTIALLY_REPAID", "Partially Repaid"
        OVERDUE = "OVERDUE", "Overdue"
        CLOSED = "CLOSED", "Closed"
        CANCELLED = "CANCELLED", "Cancelled"

    OPEN_STATUSES = (
        Status.ACTIVE,
        Status.DUE_SOON,
        Status.MATURED,
        Status.RENEWED,
        Status.PARTIALLY_REPAID,
        Status.OVERDUE,
    )

    loan_code = models.CharField(max_length=24, unique=True, db_index=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name="loans")
    loan_type = models.CharField(max_length=24, choices=LoanType.choices, default=LoanType.INTEREST_BASED)
    interest_calculation_method = models.CharField(
        max_length=24,
        choices=InterestMethod.choices,
        default=InterestMethod.MONTHLY_PERCENTAGE,
    )
    compounding_enabled = models.BooleanField(default=False)
    principal_amount = models.DecimalField(max_digits=14, decimal_places=2)
    monthly_interest_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Agreed periodic/monthly interest amount in ₹ for Interest-Based Loans.",
    )
    total_repayment_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Agreed fixed total repayment amount (principal + profit) for Finance Loans.",
    )
    interest_rate = models.DecimalField(
        max_digits=8,
        decimal_places=4,
        null=True,
        blank=True,
        help_text="Percentage rate per interest period (nullable for unstandardized legacy imports).",
    )
    fixed_interest_amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Fixed rupee interest per period or term when method is FIXED_AMOUNT.",
    )
    interest_period = models.CharField(max_length=16, choices=InterestPeriod.choices, default=InterestPeriod.MONTHLY)
    custom_period_days = models.PositiveIntegerField(null=True, blank=True)
    day_count_convention = models.CharField(
        max_length=20,
        choices=DayCountConvention.choices,
        default=DayCountConvention.CALENDAR_MONTH,
    )
    rounding_mode = models.CharField(
        max_length=20,
        choices=RoundingMode.choices,
        default=RoundingMode.ROUND_HALF_UP,
    )
    loan_start_date = models.DateField(db_index=True)
    original_due_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True, db_index=True)
    repayment_schedule = models.CharField(
        max_length=16,
        choices=RepaymentSchedule.choices,
        default=RepaymentSchedule.MONTHLY,
    )
    agreed_repayment_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    agreement_notes = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    is_renewed = models.BooleanField(default=False, db_index=True)
    renewal_count = models.PositiveIntegerField(default=0)
    last_renewed_at = models.DateField(null=True, blank=True)
    closed_at = models.DateField(null=True, blank=True)
    is_imported = models.BooleanField(default=False, db_index=True)
    source_reference = models.CharField(max_length=200, blank=True)
    needs_classification_review = models.BooleanField(default=False, db_index=True)
    classification_review_note = models.TextField(blank=True)
    legacy_loan_type = models.CharField(max_length=32, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_loans",
    )

    class Meta:
        ordering = ["-loan_start_date", "-created_at"]
        indexes = [
            models.Index(fields=["customer", "status"]),
            models.Index(fields=["status", "due_date"]),
        ]

    def clean(self):
        if self.principal_amount is None or self.principal_amount <= Decimal("0.00"):
            raise ValidationError({"principal_amount": "Principal amount must be greater than zero."})
        if self.monthly_interest_amount is not None and self.monthly_interest_amount < Decimal("0.00"):
            raise ValidationError({"monthly_interest_amount": "Monthly interest amount cannot be negative."})
        if self.total_repayment_amount is not None and self.total_repayment_amount < self.principal_amount:
            raise ValidationError({"total_repayment_amount": "Total repayment amount cannot be less than principal."})
        if self.interest_rate is not None and self.interest_rate < Decimal("0"):
            raise ValidationError({"interest_rate": "Interest rate cannot be negative."})
        if self.due_date and self.loan_start_date and self.due_date < self.loan_start_date:
            raise ValidationError({"due_date": "Due date cannot be earlier than loan start date."})

    def save(self, *args, **kwargs):
        if not self.loan_code:
            self.loan_code = generate_sequential_code(Loan, "loan_code", "LN", width=4)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.loan_code} ({self.customer.full_name})"


class LoanAgreement(UUIDTimeStampedModel):
    """Immutable agreement version history so edits preserve original loan agreement terms."""

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="agreement_versions")
    version = models.PositiveIntegerField(default=1)
    terms_snapshot = models.JSONField(default=dict)
    effective_from = models.DateField()
    change_reason = models.TextField(blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["loan", "version"], name="uniq_loan_agreement_version")
        ]


class LoanRenewal(UUIDTimeStampedModel):
    """Formal renewal / extension agreement for Interest-Based Loans keeping original Loan ID & history intact."""

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="renewals")
    renewal_number = models.PositiveIntegerField(default=1)
    agreement_version = models.ForeignKey(
        LoanAgreement,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="renewals",
    )
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    renewal_date = models.DateField(db_index=True)
    previous_maturity_date = models.DateField(null=True, blank=True)
    new_maturity_date = models.DateField(db_index=True)
    extension_months = models.PositiveIntegerField(null=True, blank=True)
    extension_days = models.PositiveIntegerField(null=True, blank=True)
    extension_duration_label = models.CharField(max_length=64, blank=True)
    principal_outstanding_at_renewal = models.DecimalField(max_digits=14, decimal_places=2)
    pending_interest_at_renewal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    pending_interest_handling = models.CharField(max_length=32, default="CARRY_FORWARD")
    previous_interest_rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    new_interest_rate = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    previous_monthly_interest_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    new_monthly_interest_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_renewals",
    )

    class Meta:
        ordering = ["renewal_number", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["loan", "renewal_number"], name="uniq_loan_renewal_number")
        ]

    def __str__(self):
        return f"{self.loan.loan_code} Renewal #{self.renewal_number} -> {self.new_maturity_date}"


class LoanScheduleItem(UUIDTimeStampedModel):
    """Scheduled due dates & expected amounts for upcoming deadlines and overdue tracking."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        PARTIAL = "PARTIAL", "Partially Paid"
        PAID = "PAID", "Paid"
        OVERDUE = "OVERDUE", "Overdue"
        SKIPPED = "SKIPPED", "Skipped (Pay Later)"
        WAIVED = "WAIVED", "Waived"

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="schedule_items")
    renewal = models.ForeignKey(
        LoanRenewal,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="schedule_items",
    )
    installment_number = models.PositiveIntegerField(default=1)
    period_start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(db_index=True)
    expected_principal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    expected_interest = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    expected_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True)
    is_skipped = models.BooleanField(default=False, db_index=True)
    skip_reason = models.CharField(max_length=255, blank=True)
    settled_at = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["due_date", "installment_number"]
        constraints = [
            models.UniqueConstraint(fields=["loan", "installment_number"], name="uniq_loan_installment_number")
        ]
        indexes = [
            models.Index(fields=["status", "due_date"]),
        ]
