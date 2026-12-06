from django.conf import settings
from django.db import models

from apps.core.models import UUIDTimeStampedModel
from apps.customers.models import Customer
from apps.loans.models import Loan
from apps.payments.models import Payment
from apps.transactions.models import FinancialTransaction


class ImportBatch(UUIDTimeStampedModel):
    class Status(models.TextChoices):
        UPLOADED = "UPLOADED", "Uploaded"
        ANALYZED = "ANALYZED", "Analyzed & Staged"
        IN_REVIEW = "IN_REVIEW", "In Review"
        READY_TO_IMPORT = "READY_TO_IMPORT", "Ready to Import"
        IMPORTED = "IMPORTED", "Imported"
        FAILED = "FAILED", "Failed"

    file_name = models.CharField(max_length=255)
    stored_file_path = models.CharField(max_length=400)
    status = models.CharField(max_length=24, choices=Status.choices, default=Status.UPLOADED, db_index=True)
    sheet_count = models.PositiveIntegerField(default=0)
    total_rows = models.PositiveIntegerField(default=0)
    confirmed_count = models.PositiveIntegerField(default=0)
    needs_review_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    imported_count = models.PositiveIntegerField(default=0)
    column_mapping_config = models.JSONField(default=dict)
    analysis_summary = models.JSONField(default=dict)
    import_summary = models.JSONField(default=dict)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_import_batches",
    )
    imported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="executed_import_batches",
    )
    imported_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class ImportSheetPreview(UUIDTimeStampedModel):
    class ReviewStatus(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Needs Review"
        SKIPPED = "SKIPPED", "Skipped"
        IMPORTED = "IMPORTED", "Imported"

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="sheets")
    sheet_name = models.CharField(max_length=150)
    detected_customer_name = models.CharField(max_length=150)
    matched_customer = models.ForeignKey(
        Customer,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="import_sheet_matches",
    )
    detected_mobiles = models.JSONField(default=list)
    header_row_index = models.PositiveIntegerField(default=1)
    detected_columns = models.JSONField(default=dict)
    column_mapping = models.JSONField(default=dict)
    block_count = models.PositiveIntegerField(default=0)
    warnings = models.JSONField(default=list)
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.NEEDS_REVIEW,
    )

    class Meta:
        ordering = ["sheet_name"]
        constraints = [
            models.UniqueConstraint(fields=["batch", "sheet_name"], name="uniq_batch_sheet_name")
        ]


class ImportRow(UUIDTimeStampedModel):
    class Classification(models.TextChoices):
        NEW_LOAN = "NEW_LOAN", "New Loan Disbursement"
        ADDITIONAL_DISBURSEMENT = "ADDITIONAL_DISBURSEMENT", "Additional Disbursement"
        PRINCIPAL_REPAYMENT = "PRINCIPAL_REPAYMENT", "Principal Repayment"
        INTEREST_PAYMENT = "INTEREST_PAYMENT", "Interest Payment"
        COMBINED_REPAYMENT = "COMBINED_REPAYMENT", "Combined Principal & Interest"
        BALANCE_UPDATE_ONLY = "BALANCE_UPDATE_ONLY", "Balance / Note Only"
        SUMMARY_ROW = "SUMMARY_ROW", "Summary / Total Row"
        BLANK_ROW = "BLANK_ROW", "Blank Row"
        MOBILE_ONLY = "MOBILE_ONLY", "Contact / Mobile Number Only"
        AMBIGUOUS = "AMBIGUOUS", "Ambiguous (Needs Classification)"

    class ReviewStatus(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        NEEDS_REVIEW = "NEEDS_REVIEW", "Needs Review"
        SKIPPED = "SKIPPED", "Skipped"
        IMPORTED = "IMPORTED", "Imported"

    batch = models.ForeignKey(ImportBatch, on_delete=models.CASCADE, related_name="rows")
    sheet_preview = models.ForeignKey(ImportSheetPreview, on_delete=models.CASCADE, related_name="rows")
    sheet_name = models.CharField(max_length=150, db_index=True)
    row_number = models.PositiveIntegerField()
    block_index = models.PositiveIntegerField(default=1)
    raw_data = models.JSONField(default=dict)
    raw_date_text = models.CharField(max_length=100, blank=True)
    parsed_date = models.DateField(null=True, blank=True)
    raw_finance = models.CharField(max_length=120, blank=True)
    raw_total = models.CharField(max_length=120, blank=True)
    raw_interest = models.CharField(max_length=120, blank=True)
    raw_extra = models.CharField(max_length=120, blank=True)
    raw_mobile = models.CharField(max_length=120, blank=True)
    proposed_classification = models.CharField(
        max_length=32,
        choices=Classification.choices,
        default=Classification.AMBIGUOUS,
    )
    final_classification = models.CharField(
        max_length=32,
        choices=Classification.choices,
        default=Classification.AMBIGUOUS,
        db_index=True,
    )
    interpreted_principal = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    interpreted_interest = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    interpreted_balance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    target_loan_group = models.CharField(max_length=64, default="Loan Block 1")
    sub_borrower_note = models.CharField(max_length=150, blank=True)
    flags = models.JSONField(default=list)
    review_status = models.CharField(
        max_length=20,
        choices=ReviewStatus.choices,
        default=ReviewStatus.NEEDS_REVIEW,
        db_index=True,
    )
    admin_notes = models.TextField(blank=True)
    created_customer = models.ForeignKey(Customer, on_delete=models.SET_NULL, null=True, blank=True)
    created_loan = models.ForeignKey(Loan, on_delete=models.SET_NULL, null=True, blank=True)
    created_payment = models.ForeignKey(Payment, on_delete=models.SET_NULL, null=True, blank=True)
    created_transaction = models.ForeignKey(FinancialTransaction, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["sheet_name", "row_number"]
        indexes = [
            models.Index(fields=["batch", "review_status"]),
            models.Index(fields=["batch", "sheet_name"]),
        ]
