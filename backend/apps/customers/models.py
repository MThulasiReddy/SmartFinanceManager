from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.code_gen import generate_sequential_code
from apps.core.models import UUIDTimeStampedModel


class Customer(UUIDTimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        INACTIVE = "INACTIVE", "Inactive"
        BLOCKED = "BLOCKED", "Blocked"

    customer_code = models.CharField(max_length=24, unique=True, db_index=True, editable=False)
    full_name = models.CharField(max_length=150, db_index=True)
    primary_mobile = models.CharField(max_length=32, blank=True, db_index=True)
    address = models.TextField(blank=True)
    profile_photo_path = models.CharField(max_length=350, blank=True)
    joining_date = models.DateField(default=timezone.localdate)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE, db_index=True)
    source_sheet_name = models.CharField(max_length=150, blank=True)
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="customer_profile",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_customers",
    )

    class Meta:
        ordering = ["full_name", "customer_code"]
        indexes = [
            models.Index(fields=["status", "full_name"]),
        ]

    def save(self, *args, **kwargs):
        if not self.customer_code:
            self.customer_code = generate_sequential_code(Customer, "customer_code", "CUST", width=4)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.customer_code} - {self.full_name}"


class CustomerContact(UUIDTimeStampedModel):
    class Label(models.TextChoices):
        PRIMARY = "PRIMARY", "Primary"
        ALTERNATE = "ALTERNATE", "Alternate"
        FAMILY = "FAMILY", "Family"
        WORK = "WORK", "Work"

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="contacts")
    mobile_number = models.CharField(max_length=32, db_index=True)
    raw_value = models.CharField(max_length=64, blank=True)
    label = models.CharField(max_length=16, choices=Label.choices, default=Label.ALTERNATE)
    is_primary = models.BooleanField(default=False)
    is_valid_format = models.BooleanField(default=True)

    class Meta:
        ordering = ["-is_primary", "created_at"]
        constraints = [
            models.UniqueConstraint(fields=["customer", "mobile_number"], name="uniq_customer_mobile_number")
        ]

    def __str__(self):
        return f"{self.customer.customer_code}: {self.mobile_number}"
