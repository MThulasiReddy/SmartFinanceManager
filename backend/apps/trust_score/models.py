from decimal import Decimal
from django.conf import settings
from django.db import models

from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer


class CustomerTrustScore(UUIDTimeStampedModel):
    class Category(models.TextChoices):
        EXCELLENT = "EXCELLENT", "Excellent (90-100)"
        GOOD = "GOOD", "Good (75-89)"
        AVERAGE = "AVERAGE", "Average (50-74)"
        RISKY = "RISKY", "Risky (30-49)"
        VERY_RISKY = "VERY_RISKY", "Very Risky (0-29)"

    customer = models.OneToOneField(Customer, on_delete=models.CASCADE, related_name="trust_score")
    score = models.IntegerField(default=75, db_index=True)
    category = models.CharField(max_length=16, choices=Category.choices, default=Category.GOOD, db_index=True)
    on_time_ratio = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("100.00"))
    average_delay_days = models.DecimalField(max_digits=7, decimal_places=2, default=Decimal("0.00"))
    completed_loans_count = models.PositiveIntegerField(default=0)
    partial_payments_count = models.PositiveIntegerField(default=0)
    late_payments_count = models.PositiveIntegerField(default=0)
    missed_payments_count = models.PositiveIntegerField(default=0)
    manual_adjustment = models.IntegerField(default=0)
    manual_adjustment_reason = models.TextField(blank=True)
    explanation = models.JSONField(default=dict)
    last_calculated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score"]

    @classmethod
    def category_for_score(cls, score: int) -> str:
        if score >= 90:
            return cls.Category.EXCELLENT
        if score >= 75:
            return cls.Category.GOOD
        if score >= 50:
            return cls.Category.AVERAGE
        if score >= 30:
            return cls.Category.RISKY
        return cls.Category.VERY_RISKY

    def __str__(self):
        return f"{self.customer.customer_code}: {self.score} ({self.category})"


class TrustScoreHistory(UUIDTimeStampedModel):
    class TriggerEvent(models.TextChoices):
        INITIAL = "INITIAL", "Initial Score"
        PAYMENT_RECORDED = "PAYMENT_RECORDED", "Payment Recorded"
        OVERDUE_CHECK = "OVERDUE_CHECK", "Overdue Check"
        LOAN_CLOSED = "LOAN_CLOSED", "Loan Closed"
        MANUAL_ADJUSTMENT = "MANUAL_ADJUSTMENT", "Manual Adjustment"
        RECALCULATION = "RECALCULATION", "Recalculation"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="trust_score_history")
    previous_score = models.IntegerField()
    new_score = models.IntegerField()
    category = models.CharField(max_length=16, choices=CustomerTrustScore.Category.choices)
    trigger_event = models.CharField(max_length=24, choices=TriggerEvent.choices)
    reason = models.TextField(blank=True)
    explanation_snapshot = models.JSONField(default=dict)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ["-created_at"]
