from decimal import Decimal
from django.conf import settings
from django.db import models

from apps.core.models import UUIDTimeStampedModel
from apps.loans.models import Loan


class InterestAccrual(UUIDTimeStampedModel):
    """
    Persisted interest accrual or manual adjustment record.
    Locked records preserve historical calculations even when loan settings are later modified.
    """

    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="interest_accruals")
    period_start = models.DateField()
    period_end = models.DateField(db_index=True)
    principal_basis = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    rate_applied = models.DecimalField(max_digits=8, decimal_places=4, null=True, blank=True)
    accrued_amount = models.DecimalField(max_digits=14, decimal_places=2)
    is_adjustment = models.BooleanField(default=False, db_index=True)
    is_locked = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    calculation_snapshot = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["period_end", "created_at"]
        indexes = [
            models.Index(fields=["loan", "period_end"]),
        ]

    def __str__(self):
        kind = "Adjustment" if self.is_adjustment else "Accrual"
        return f"{self.loan.loan_code} {kind}: ₹{self.accrued_amount} ({self.period_start}..{self.period_end})"
