from io import BytesIO
from pathlib import Path
import uuid

from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
import openpyxl
from openpyxl.styles import Font, PatternFill
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO
from apps.core.permissions import IsAdminRole
from apps.core.storage import read_stored_bytes, store_file_bytes
from .analyzer import analyze_excel_batch, refresh_batch_counts
from .importer import execute_confirmed_import
from .models import ImportBatch, ImportRow, ImportSheetPreview
from .serializers import (
    ImportBatchListSerializer,
    ImportBatchSerializer,
    ImportRowSerializer,
    ImportRowUpdateSerializer,
    ImportSheetPreviewSerializer,
)


def _create_and_analyze_batch(file_name: str, file_bytes: bytes, user, request=None) -> ImportBatch:
    stored_path = store_file_bytes(
        f"imports/{uuid.uuid4()}_{file_name}",
        file_bytes,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    batch = ImportBatch.objects.create(
        file_name=file_name,
        stored_file_path=stored_path,
        status=ImportBatch.Status.UPLOADED,
        uploaded_by=user,
    )
    analyze_excel_batch(batch, file_bytes)
    log_audit_event(
        actor=user,
        action=AuditLog.Action.IMPORT,
        entity_type="ImportBatch",
        entity_id=str(batch.id),
        description=f"Uploaded and analyzed Excel workbook '{file_name}' ({batch.sheet_count} sheets, {batch.total_rows} rows).",
        after_state=batch.analysis_summary,
        request=request,
    )
    return batch


class ImportBatchViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ImportBatch.objects.prefetch_related("sheets").all()
    permission_classes = [IsAdminRole]

    def get_serializer_class(self):
        if self.action == "list":
            return ImportBatchListSerializer
        return ImportBatchSerializer

    @action(detail=False, methods=["post"], parser_classes=[MultiPartParser, FormParser])
    def upload(self, request):
        upload_file = request.FILES.get("file")
        if not upload_file:
            return Response({"detail": "Please upload an .xlsx workbook using field 'file'."}, status=status.HTTP_400_BAD_REQUEST)
        if not upload_file.name.lower().endswith(".xlsx"):
            return Response({"detail": "Only .xlsx Excel workbooks are supported."}, status=status.HTTP_400_BAD_REQUEST)

        file_bytes = upload_file.read()
        batch = _create_and_analyze_batch(upload_file.name, file_bytes, request.user, request=request)
        return Response(ImportBatchSerializer(batch).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="load-reference")
    def load_reference(self, request):
        """Convenience endpoint to stage reference-data/Book1.xlsx without altering the original file."""
        ref_path = Path(settings.BASE_DIR).parent / "reference-data" / "Book1.xlsx"
        if not ref_path.exists():
            return Response({"detail": "Reference workbook Book1.xlsx was not found."}, status=status.HTTP_404_NOT_FOUND)
        file_bytes = ref_path.read_bytes()
        batch = _create_and_analyze_batch("Book1.xlsx", file_bytes, request.user, request=request)
        return Response(ImportBatchSerializer(batch).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def rows(self, request, pk=None):
        batch = self.get_object()
        qs = batch.rows.all()
        sheet_name = request.query_params.get("sheet_name")
        review_status = request.query_params.get("review_status")
        classification = request.query_params.get("classification")
        include_blank = request.query_params.get("include_blank", "false").lower() == "true"

        if sheet_name:
            qs = qs.filter(sheet_name=sheet_name)
        if review_status:
            qs = qs.filter(review_status=review_status)
        if classification:
            qs = qs.filter(final_classification=classification)
        if not include_blank:
            qs = qs.exclude(final_classification=ImportRow.Classification.BLANK_ROW)

        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(ImportRowSerializer(page, many=True).data)
        return Response(ImportRowSerializer(qs, many=True).data)

    @action(detail=True, methods=["patch"], url_path="mapping")
    def update_mapping(self, request, pk=None):
        """Allow administrator to inspect/adjust column mappings and re-analyze a sheet."""
        batch = self.get_object()
        if batch.status == ImportBatch.Status.IMPORTED:
            return Response({"detail": "Batch already imported."}, status=status.HTTP_400_BAD_REQUEST)
        sheet_name = request.data.get("sheet_name")
        column_mapping = request.data.get("column_mapping")
        if not isinstance(column_mapping, dict):
            return Response({"detail": "column_mapping object is required."}, status=status.HTTP_400_BAD_REQUEST)

        cfg = dict(batch.column_mapping_config or {})
        if sheet_name:
            cfg[sheet_name] = column_mapping
            ImportSheetPreview.objects.filter(batch=batch, sheet_name=sheet_name).update(column_mapping=column_mapping)
        else:
            for sp in batch.sheets.all():
                cfg[sp.sheet_name] = column_mapping
                sp.column_mapping = column_mapping
                sp.save(update_fields=["column_mapping"])
        batch.column_mapping_config = cfg
        batch.save(update_fields=["column_mapping_config"])
        return Response({"detail": "Column mapping saved.", "column_mapping_config": batch.column_mapping_config})

    @action(detail=True, methods=["post"], url_path="bulk-update-rows")
    def bulk_update_rows(self, request, pk=None):
        batch = self.get_object()
        if batch.status == ImportBatch.Status.IMPORTED:
            return Response({"detail": "Batch already imported."}, status=status.HTTP_400_BAD_REQUEST)
        updates = request.data.get("rows", [])
        if not isinstance(updates, list):
            return Response({"detail": "rows list is required."}, status=status.HTTP_400_BAD_REQUEST)

        updated_ids = []
        for item in updates:
            row_id = item.get("id")
            if not row_id:
                continue
            row = get_object_or_404(ImportRow, pk=row_id, batch=batch)
            ser = ImportRowUpdateSerializer(row, data=item, partial=True)
            ser.is_valid(raise_exception=True)
            ser.save()
            updated_ids.append(str(row.id))

        # Re-evaluate sheet statuses
        for sp in batch.sheets.all():
            has_pending = sp.rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).exists()
            if sp.review_status != ImportSheetPreview.ReviewStatus.SKIPPED:
                sp.review_status = (
                    ImportSheetPreview.ReviewStatus.NEEDS_REVIEW
                    if has_pending
                    else ImportSheetPreview.ReviewStatus.CONFIRMED
                )
                sp.save(update_fields=["review_status"])

        refresh_batch_counts(batch)
        return Response({"updated_count": len(updated_ids), "batch": ImportBatchSerializer(batch).data})

    @action(detail=True, methods=["get"])
    def summary(self, request, pk=None):
        """Pre-import verification summary before final administrator confirmation."""
        batch = self.get_object()
        refresh_batch_counts(batch)
        confirmed = batch.rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED)
        new_loans = confirmed.filter(
            final_classification__in=[ImportRow.Classification.NEW_LOAN, ImportRow.Classification.ADDITIONAL_DISBURSEMENT]
        )
        repayments = confirmed.filter(
            final_classification__in=[
                ImportRow.Classification.PRINCIPAL_REPAYMENT,
                ImportRow.Classification.INTEREST_PAYMENT,
                ImportRow.Classification.COMBINED_REPAYMENT,
            ]
        )
        total_p = sum((r.interpreted_principal or ZERO) for r in new_loans)
        total_rep_p = sum(
            (r.interpreted_principal or ZERO)
            for r in repayments
            if r.final_classification in (ImportRow.Classification.PRINCIPAL_REPAYMENT, ImportRow.Classification.COMBINED_REPAYMENT)
        )
        total_rep_i = sum(
            (r.interpreted_interest or ZERO)
            for r in repayments
            if r.final_classification in (ImportRow.Classification.INTEREST_PAYMENT, ImportRow.Classification.COMBINED_REPAYMENT)
        )

        # Consistency check: warn if any repayment group lacks a preceding NEW_LOAN or principal repayments exceed loan principal
        consistency_warnings = []
        for sp in batch.sheets.exclude(review_status=ImportSheetPreview.ReviewStatus.SKIPPED):
            sp_confirmed = list(sp.rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED).order_by("row_number"))
            groups = {}
            for r in sp_confirmed:
                g = r.target_loan_group or "Loan Block 1"
                groups.setdefault(g, {"disbursed": ZERO, "repaid": ZERO, "has_rep": False})
                if r.final_classification in (ImportRow.Classification.NEW_LOAN, ImportRow.Classification.ADDITIONAL_DISBURSEMENT):
                    groups[g]["disbursed"] += r.interpreted_principal or ZERO
                elif r.final_classification in (ImportRow.Classification.PRINCIPAL_REPAYMENT, ImportRow.Classification.COMBINED_REPAYMENT):
                    groups[g]["repaid"] += r.interpreted_principal or ZERO
                    groups[g]["has_rep"] = True
                elif r.final_classification == ImportRow.Classification.INTEREST_PAYMENT:
                    groups[g]["has_rep"] = True
            for g_name, g_vals in groups.items():
                if g_vals["has_rep"] and g_vals["disbursed"] <= ZERO:
                    consistency_warnings.append(
                        f"{sp.sheet_name} ({g_name}): Confirmed repayments have no confirmed loan disbursement in this block."
                    )
                if g_vals["repaid"] > g_vals["disbursed"] and g_vals["disbursed"] > ZERO:
                    consistency_warnings.append(
                        f"{sp.sheet_name} ({g_name}): Principal repayments (₹{g_vals['repaid']}) exceed loan principal (₹{g_vals['disbursed']})."
                    )

        return Response(
            {
                "batch_id": str(batch.id),
                "file_name": batch.file_name,
                "status": batch.status,
                "counts": batch.analysis_summary,
                "confirmed_totals": {
                    "loans_to_create": new_loans.count(),
                    "payments_to_create": repayments.count(),
                    "total_principal_to_import": f"{total_p:.2f}",
                    "total_principal_repaid_to_import": f"{total_rep_p:.2f}",
                    "total_interest_collected_to_import": f"{total_rep_i:.2f}",
                },
                "consistency_warnings": consistency_warnings,
                "can_import_cleanly": batch.needs_review_count == 0 and len(consistency_warnings) == 0,
            }
        )

    @action(detail=True, methods=["post"], url_path="confirm-import")
    def confirm_import(self, request, pk=None):
        batch = self.get_object()
        skip_unresolved = bool(request.data.get("skip_unresolved", False))
        summary = execute_confirmed_import(
            batch=batch,
            skip_unresolved=skip_unresolved,
            user=request.user,
            request=request,
        )
        return Response({"detail": "Historical records imported successfully.", "import_summary": summary, "batch": ImportBatchSerializer(batch).data})

    @action(detail=True, methods=["get"], url_path="error-report")
    def error_report(self, request, pk=None):
        """Download Excel report of all flagged, ambiguous, skipped, or unresolved rows."""
        batch = self.get_object()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Import Review & Error Report"
        headers = [
            "Sheet Name",
            "Row #",
            "Block",
            "Raw Date",
            "Parsed Date",
            "Raw Finance",
            "Raw Total",
            "Raw Interest",
            "Raw Mobile",
            "Proposed Type",
            "Final Type",
            "Review Status",
            "Flags / Warnings",
            "Admin Notes",
        ]
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")

        flagged_rows = batch.rows.exclude(final_classification=ImportRow.Classification.BLANK_ROW).order_by(
            "sheet_name", "row_number"
        )
        for r in flagged_rows:
            if not r.flags and r.review_status == ImportRow.ReviewStatus.IMPORTED:
                continue
            ws.append([
                r.sheet_name,
                r.row_number,
                r.target_loan_group,
                r.raw_date_text,
                r.parsed_date.isoformat() if r.parsed_date else "",
                r.raw_finance,
                r.raw_total,
                r.raw_interest,
                r.raw_mobile,
                r.proposed_classification,
                r.final_classification,
                r.review_status,
                ", ".join(r.flags or []),
                r.admin_notes,
            ])

        buf = BytesIO()
        wb.save(buf)
        resp = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="import_report_{batch.file_name}"'
        return resp


class ImportRowUpdateView(generics.UpdateAPIView):
    queryset = ImportRow.objects.all()
    serializer_class = ImportRowUpdateSerializer
    permission_classes = [IsAdminRole]

    def perform_update(self, serializer):
        row = serializer.save()
        sp = row.sheet_preview
        has_pending = sp.rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).exists()
        if sp.review_status != ImportSheetPreview.ReviewStatus.SKIPPED:
            sp.review_status = (
                ImportSheetPreview.ReviewStatus.NEEDS_REVIEW
                if has_pending
                else ImportSheetPreview.ReviewStatus.CONFIRMED
            )
            sp.save(update_fields=["review_status"])
        refresh_batch_counts(row.batch)


class ImportSheetUpdateView(generics.UpdateAPIView):
    queryset = ImportSheetPreview.objects.all()
    serializer_class = ImportSheetPreviewSerializer
    permission_classes = [IsAdminRole]

    def perform_update(self, serializer):
        sheet = serializer.save()
        refresh_batch_counts(sheet.batch)
