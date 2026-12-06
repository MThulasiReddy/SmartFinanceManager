from rest_framework import serializers

from .models import ImportBatch, ImportRow, ImportSheetPreview


class ImportRowSerializer(serializers.ModelSerializer):
    proposed_classification_display = serializers.CharField(source="get_proposed_classification_display", read_only=True)
    final_classification_display = serializers.CharField(source="get_final_classification_display", read_only=True)

    class Meta:
        model = ImportRow
        fields = [
            "id",
            "sheet_name",
            "row_number",
            "block_index",
            "raw_data",
            "raw_date_text",
            "parsed_date",
            "raw_finance",
            "raw_total",
            "raw_interest",
            "raw_extra",
            "raw_mobile",
            "proposed_classification",
            "proposed_classification_display",
            "final_classification",
            "final_classification_display",
            "interpreted_principal",
            "interpreted_interest",
            "interpreted_balance",
            "target_loan_group",
            "sub_borrower_note",
            "flags",
            "review_status",
            "admin_notes",
            "created_customer",
            "created_loan",
            "created_payment",
        ]


class ImportRowUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportRow
        fields = [
            "parsed_date",
            "final_classification",
            "interpreted_principal",
            "interpreted_interest",
            "interpreted_balance",
            "target_loan_group",
            "sub_borrower_note",
            "review_status",
            "admin_notes",
        ]


class ImportSheetPreviewSerializer(serializers.ModelSerializer):
    matched_customer_name = serializers.CharField(source="matched_customer.full_name", read_only=True, default="")
    matched_customer_code = serializers.CharField(source="matched_customer.customer_code", read_only=True, default="")
    needs_review_count = serializers.SerializerMethodField()
    confirmed_count = serializers.SerializerMethodField()
    total_rows_count = serializers.SerializerMethodField()

    class Meta:
        model = ImportSheetPreview
        fields = [
            "id",
            "sheet_name",
            "detected_customer_name",
            "matched_customer",
            "matched_customer_code",
            "matched_customer_name",
            "detected_mobiles",
            "header_row_index",
            "detected_columns",
            "column_mapping",
            "block_count",
            "warnings",
            "review_status",
            "needs_review_count",
            "confirmed_count",
            "total_rows_count",
        ]

    def get_needs_review_count(self, obj):
        return obj.rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).count()

    def get_confirmed_count(self, obj):
        return obj.rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED).count()

    def get_total_rows_count(self, obj):
        return obj.rows.exclude(final_classification=ImportRow.Classification.BLANK_ROW).count()


class ImportBatchSerializer(serializers.ModelSerializer):
    sheets = ImportSheetPreviewSerializer(many=True, read_only=True)

    class Meta:
        model = ImportBatch
        fields = [
            "id",
            "file_name",
            "status",
            "sheet_count",
            "total_rows",
            "confirmed_count",
            "needs_review_count",
            "skipped_count",
            "imported_count",
            "column_mapping_config",
            "analysis_summary",
            "import_summary",
            "sheets",
            "created_at",
            "imported_at",
        ]


class ImportBatchListSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportBatch
        fields = [
            "id",
            "file_name",
            "status",
            "sheet_count",
            "total_rows",
            "confirmed_count",
            "needs_review_count",
            "skipped_count",
            "imported_count",
            "analysis_summary",
            "import_summary",
            "created_at",
            "imported_at",
        ]
