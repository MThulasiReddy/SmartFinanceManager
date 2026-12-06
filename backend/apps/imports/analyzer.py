"""
Excel Workbook Analyzer for Smart Money Manager Historical Data Migration.

Designed around Book1.xlsx patterns while supporting arbitrary .xlsx sheets:
- Preserves all raw values, dates, sheet names, customer names, and mobile numbers.
- Detects blank rows, summary rows, repeated headers, mobile-only rows, text in numeric columns,
  out-of-order / invalid / suspicious dates, duplicate records, conflicting customer identities,
  and ambiguous Finance/Total meanings.
- Never silently guesses ambiguous entries; marks them NEEDS_REVIEW for administrator classification.
"""
import datetime
import re
from decimal import Decimal
from io import BytesIO

import openpyxl
from django.db.models import Q
from django.utils import timezone

from apps.core.decimal_utils import ZERO, to_decimal
from apps.core.phone_utils import normalize_indian_mobile
from apps.customers.models import Customer
from .models import ImportBatch, ImportRow, ImportSheetPreview

SUMMARY_KEYWORDS = ("total", "totall", "grand total", "sum", "balance c/f")


def _clean_str(val) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _parse_flexible_date(val) -> tuple[datetime.date | None, str, list[str]]:
    """Parse Excel datetime/date or messy string dates without silently discarding raw text."""
    if val is None or _clean_str(val) == "":
        return None, "", []

    if isinstance(val, datetime.datetime):
        return val.date(), val.date().isoformat(), []
    if isinstance(val, datetime.date):
        return val, val.isoformat(), []

    raw = _clean_str(val)
    flags = []

    # Normalize repeated hyphens like '3-8--2025' or '22-9--2026'
    normalized = re.sub(r"-{2,}", "-", raw)
    # Try standard formats
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%m/%d/%Y", "%d-%m-%y", "%d/%m/%y"):
        try:
            dt = datetime.datetime.strptime(normalized, fmt).date()
            if normalized != raw:
                flags.append("NORMALIZED_DATE_FORMAT")
            return dt, raw, flags
        except ValueError:
            pass

    # Handle missing separator like '20-72025' -> day=20, month=7, year=2025
    m_compact = re.match(r"^(\d{1,2})[-/](\d{1})(\d{4})$", normalized)
    if m_compact:
        try:
            d, m, y = int(m_compact.group(1)), int(m_compact.group(2)), int(m_compact.group(3))
            dt = datetime.date(y, m, d)
            flags.append("IRREGULAR_DATE_STRING")
            return dt, raw, flags
        except ValueError:
            pass

    flags.append("INVALID_DATE")
    return None, raw, flags


def _detect_header_and_columns(ws) -> tuple[int, dict]:
    """Locate the header row and map column indices for Date, Finance, Total, Interest, Extra, Mobile."""
    default_mapping = {"date": 1, "finance": 2, "total": 3, "interest": 4, "extra": 5, "mobile": 7}
    header_row = 1
    detected_cols = {}

    for r in range(1, min(6, ws.max_row + 1)):
        row_vals = [(_clean_str(ws.cell(r, c).value).lower(), c) for c in range(1, ws.max_column + 1)]
        matches = {}
        for text, col_idx in row_vals:
            if not text:
                continue
            if text in ("date", "dae", "dt"):
                matches["date"] = col_idx
            elif "finance" in text or text == "principal":
                matches["finance"] = col_idx
            elif "total" in text or "amount" in text or "balance" in text:
                matches["total"] = col_idx
            elif "interest" in text or "int" == text:
                matches["interest"] = col_idx
            elif "mobile" in text or "phone" in text or "contact" in text:
                matches["mobile"] = col_idx
        if len(matches) >= 2:
            header_row = r
            detected_cols = {c: _clean_str(ws.cell(r, c).value) for _, c in row_vals if _clean_str(ws.cell(r, c).value)}
            # Merge with defaults for missing optional keys
            mapping = {**default_mapping, **matches}
            # In Book1.xlsx, some sheets (S mahamad rafi) have 'Dae' on row 1 and corrected 'Date' on row 2
            if r == 1 and ws.max_row >= 2:
                r2_c1 = _clean_str(ws.cell(2, mapping["date"]).value).lower()
                if r2_c1 == "date":
                    header_row = 2
            return header_row, {"detected_headers": detected_cols, "mapping": mapping}

    return header_row, {"detected_headers": detected_cols, "mapping": default_mapping}


def _is_numeric_only(val) -> bool:
    if val is None or isinstance(val, bool):
        return False
    if isinstance(val, (int, float, Decimal)):
        return True
    s = _clean_str(val).replace(",", "").replace("₹", "")
    return bool(re.match(r"^-?\d+(\.\d+)?$", s))


def analyze_excel_batch(batch: ImportBatch, file_bytes: bytes) -> ImportBatch:
    """Parse an uploaded .xlsx workbook into staged ImportSheetPreview and ImportRow records."""
    wb = openpyxl.load_workbook(BytesIO(file_bytes), data_only=True)
    today = timezone.localdate()

    # Clear prior preview rows if re-analyzing
    batch.sheets.all().delete()

    mobile_to_sheets: dict[str, set[str]] = {}
    sheet_previews = []
    all_rows_to_create: list[ImportRow] = []
    sheet_mappings: dict[str, dict] = {}

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        header_row, col_info = _detect_header_and_columns(ws)
        mapping = col_info["mapping"]
        sheet_mappings[sheet_name] = mapping

        clean_customer_name = re.sub(r"\s+", " ", sheet_name).strip()
        sheet_warnings = []
        detected_mobiles = []
        seen_mobile_norms = set()

        # First pass inside sheet to gather mobiles & detect blocks
        block_index = 1
        in_blank_gap = False
        has_started_block = False
        prev_block_total: Decimal | None = None
        prev_block_date: datetime.date | None = None
        seen_row_signatures = set()
        sheet_rows: list[ImportRow] = []

        # Create ImportSheetPreview upfront
        sheet_preview = ImportSheetPreview.objects.create(
            batch=batch,
            sheet_name=sheet_name,
            detected_customer_name=clean_customer_name,
            header_row_index=header_row,
            detected_columns=col_info["detected_headers"],
            column_mapping=mapping,
        )

        data_start = header_row + 1
        if ws.max_row < data_start:
            sheet_warnings.append("EMPTY_TEMPLATE_SHEET")
            sheet_preview.warnings = sheet_warnings
            sheet_preview.review_status = ImportSheetPreview.ReviewStatus.SKIPPED
            sheet_preview.save()
            sheet_previews.append(sheet_preview)
            continue

        for r in range(data_start, ws.max_row + 1):
            raw_row = {f"C{c}": _clean_str(ws.cell(r, c).value) for c in range(1, ws.max_column + 1) if ws.cell(r, c).value is not None}

            raw_date_cell = ws.cell(r, mapping["date"]).value if mapping.get("date") else None
            raw_fin_cell = ws.cell(r, mapping["finance"]).value if mapping.get("finance") else None
            raw_tot_cell = ws.cell(r, mapping["total"]).value if mapping.get("total") else None
            raw_int_cell = ws.cell(r, mapping["interest"]).value if mapping.get("interest") else None
            raw_ext_cell = ws.cell(r, mapping["extra"]).value if mapping.get("extra") and mapping["extra"] <= ws.max_column else None
            raw_mob_cell = ws.cell(r, mapping["mobile"]).value if mapping.get("mobile") and mapping["mobile"] <= ws.max_column else None

            raw_fin_str = _clean_str(raw_fin_cell)
            raw_tot_str = _clean_str(raw_tot_cell)
            raw_int_str = _clean_str(raw_int_cell)
            raw_ext_str = _clean_str(raw_ext_cell)
            raw_mob_str = _clean_str(raw_mob_cell)

            parsed_date, raw_date_str, date_flags = _parse_flexible_date(raw_date_cell)
            flags = list(date_flags)

            is_completely_blank = not any([raw_date_str, raw_fin_str, raw_tot_str, raw_int_str, raw_ext_str, raw_mob_str])
            if is_completely_blank:
                if has_started_block and not in_blank_gap:
                    in_blank_gap = True
                sheet_rows.append(
                    ImportRow(
                        batch=batch,
                        sheet_preview=sheet_preview,
                        sheet_name=sheet_name,
                        row_number=r,
                        block_index=block_index,
                        raw_data=raw_row,
                        proposed_classification=ImportRow.Classification.BLANK_ROW,
                        final_classification=ImportRow.Classification.BLANK_ROW,
                        target_loan_group=f"Loan Block {block_index}",
                        flags=["BLANK_ROW"],
                        review_status=ImportRow.ReviewStatus.SKIPPED,
                    )
                )
                continue

            # If transitioning out of a multi-row gap or new loan starting with Total when prev block closed
            if in_blank_gap:
                # Start new block when a new disbursement / Total appears after blank gap (e.g. >= 2 blank rows or Total == 0 previously)
                block_index += 1
                prev_block_total = None
                prev_block_date = None
                in_blank_gap = False

            has_started_block = True

            # Extract mobile number if present
            if raw_mob_str:
                norm_mob, mob_valid, _ = normalize_indian_mobile(raw_mob_str)
                if norm_mob not in seen_mobile_norms:
                    seen_mobile_norms.add(norm_mob)
                    detected_mobiles.append({"raw": raw_mob_str, "normalized": norm_mob, "is_valid": mob_valid})
                if mob_valid:
                    mobile_to_sheets.setdefault(norm_mob, set()).add(sheet_name)
                else:
                    flags.append("INVALID_MOBILE")

            # Check date anomalies
            if parsed_date:
                if parsed_date > today + datetime.timedelta(days=30) or parsed_date.year < 2020:
                    flags.append("SUSPICIOUS_DATE_YEAR")
                if prev_block_date and parsed_date < prev_block_date:
                    flags.append("OUT_OF_ORDER_DATE")
                prev_block_date = parsed_date

            # Check repeated header row
            if raw_date_str.lower() in ("date", "dae") or raw_fin_str.lower() == "finance":
                flags.append("REPEATED_HEADER")
                sheet_rows.append(
                    ImportRow(
                        batch=batch,
                        sheet_preview=sheet_preview,
                        sheet_name=sheet_name,
                        row_number=r,
                        block_index=block_index,
                        raw_data=raw_row,
                        raw_date_text=raw_date_str,
                        raw_finance=raw_fin_str,
                        raw_total=raw_tot_str,
                        raw_interest=raw_int_str,
                        raw_extra=raw_ext_str,
                        raw_mobile=raw_mob_str,
                        proposed_classification=ImportRow.Classification.SUMMARY_ROW,
                        final_classification=ImportRow.Classification.SUMMARY_ROW,
                        target_loan_group=f"Loan Block {block_index}",
                        flags=flags,
                        review_status=ImportRow.ReviewStatus.SKIPPED,
                    )
                )
                continue

            # Mobile-only row (no financial columns)
            if raw_mob_str and not any([raw_date_str, raw_fin_str, raw_tot_str, raw_int_str, raw_ext_str]):
                sheet_rows.append(
                    ImportRow(
                        batch=batch,
                        sheet_preview=sheet_preview,
                        sheet_name=sheet_name,
                        row_number=r,
                        block_index=block_index,
                        raw_data=raw_row,
                        raw_mobile=raw_mob_str,
                        proposed_classification=ImportRow.Classification.MOBILE_ONLY,
                        final_classification=ImportRow.Classification.MOBILE_ONLY,
                        target_loan_group=f"Loan Block {block_index}",
                        flags=flags,
                        review_status=ImportRow.ReviewStatus.CONFIRMED,
                    )
                )
                continue

            # Duplicate check inside same sheet
            row_sig = (parsed_date.isoformat() if parsed_date else raw_date_str, raw_fin_str, raw_tot_str, raw_int_str)
            if row_sig in seen_row_signatures and any([raw_fin_str, raw_tot_str, raw_int_str]):
                flags.append("DUPLICATE_ENTRY")
            seen_row_signatures.add(row_sig)

            fin_num = to_decimal(raw_fin_str, None) if _is_numeric_only(raw_fin_str) else None
            tot_num = to_decimal(raw_tot_str, None) if _is_numeric_only(raw_tot_str) else None
            int_num = to_decimal(raw_int_str, None) if _is_numeric_only(raw_int_str) else None
            ext_num = to_decimal(raw_ext_str, None) if _is_numeric_only(raw_ext_str) else None

            sub_borrower_note = ""
            if raw_fin_str and fin_num is None:
                if raw_fin_str.lower() in SUMMARY_KEYWORDS:
                    flags.append("SUMMARY_ROW_DETECTED")
                else:
                    flags.append("TEXT_IN_FINANCE_COL")
                    # Check if Finance holds a reference/sub-borrower name rather than month markers like '2--3'
                    if re.search(r"[a-zA-Z]", raw_fin_str):
                        sub_borrower_note = raw_fin_str
            if raw_tot_str and tot_num is None:
                flags.append("TEXT_IN_TOTAL_COL")
            if raw_int_str and int_num is None:
                flags.append("TEXT_IN_INTEREST_COL")
                if re.search(r"[a-zA-Z]", raw_int_str):
                    sub_borrower_note = raw_int_str
            if raw_ext_str:
                flags.append("EXTRA_COLUMN_VALUE")

            # Classify cautiously — NEVER silently classify ambiguous entries!
            proposed = ImportRow.Classification.AMBIGUOUS
            review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
            interp_principal = None
            interp_interest = None
            interp_balance = tot_num

            if "SUMMARY_ROW_DETECTED" in flags:
                proposed = ImportRow.Classification.SUMMARY_ROW
                review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            elif tot_num is not None and fin_num is None and int_num is None:
                # Total recorded alone -> usually initial loan principal OR additional disbursement / balance note
                if prev_block_total is None and tot_num > ZERO:
                    proposed = ImportRow.Classification.NEW_LOAN
                    interp_principal = tot_num
                    prev_block_total = tot_num
                    if "TEXT_IN_FINANCE_COL" in flags or "TEXT_IN_INTEREST_COL" in flags or "INVALID_DATE" in flags or "OUT_OF_ORDER_DATE" in flags or "SUSPICIOUS_DATE_YEAR" in flags:
                        review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                    else:
                        review_status = ImportRow.ReviewStatus.CONFIRMED
                else:
                    # Another Total inside an already-open block (e.g. Ammulu additional loans or Bavajan row 7)
                    proposed = ImportRow.Classification.ADDITIONAL_DISBURSEMENT
                    interp_principal = tot_num
                    flags.append("SUSPICIOUS_BALANCE_OR_ADDITIONAL_LOAN")
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            elif int_num is not None and fin_num is None and tot_num is None:
                # Pure Interest entry (unless Finance had month notation like '3---4--5' or '2--3')
                proposed = ImportRow.Classification.INTEREST_PAYMENT
                interp_interest = int_num
                if ext_num is not None:
                    interp_interest += ext_num
                if flags:
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                else:
                    review_status = ImportRow.ReviewStatus.CONFIRMED

            elif fin_num is not None and tot_num is not None and int_num is None:
                # Check exact reducing installment arithmetic: prev_block_total - fin_num == tot_num
                if prev_block_total is not None and (prev_block_total - fin_num == tot_num):
                    proposed = ImportRow.Classification.PRINCIPAL_REPAYMENT
                    interp_principal = fin_num
                    prev_block_total = tot_num
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW if flags else ImportRow.ReviewStatus.CONFIRMED
                else:
                    proposed = ImportRow.Classification.AMBIGUOUS
                    interp_principal = fin_num
                    flags.append("BALANCE_ARITHMETIC_MISMATCH")
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            elif fin_num is not None and int_num is not None and tot_num is None:
                # Small numbers <= 24 in Finance alongside Interest (e.g. S Suguna: Finance=1,7,8; s salma: Finance=4)
                if fin_num <= Decimal("24"):
                    proposed = ImportRow.Classification.INTEREST_PAYMENT
                    interp_interest = int_num
                    flags.append("SMALL_FINANCE_POSSIBLE_MONTH_INDEX")
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                else:
                    proposed = ImportRow.Classification.COMBINED_REPAYMENT
                    interp_principal = fin_num
                    interp_interest = int_num
                    flags.append("AMBIGUOUS_FINANCE_MEANING")
                    review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            elif fin_num is not None and tot_num is None and int_num is None:
                # Finance alone without Total confirmation (could be repayment or disbursement)
                proposed = ImportRow.Classification.PRINCIPAL_REPAYMENT
                interp_principal = fin_num
                flags.append("AMBIGUOUS_FINANCE_MEANING")
                review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            elif tot_num is not None and int_num is not None and fin_num is None:
                # Both Total and Interest on same row (e.g. Bavajan row 7, row 9; g d suba reddy row 3)
                proposed = ImportRow.Classification.AMBIGUOUS
                interp_principal = tot_num
                interp_interest = int_num
                flags.append("AMBIGUOUS_TOTAL_WITH_INTEREST")
                review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            if parsed_date is None and proposed not in (ImportRow.Classification.BLANK_ROW, ImportRow.Classification.MOBILE_ONLY):
                if "INVALID_DATE" not in flags:
                    flags.append("MISSING_DATE")
                review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            if "DUPLICATE_ENTRY" in flags or "OUT_OF_ORDER_DATE" in flags or "SUSPICIOUS_DATE_YEAR" in flags:
                review_status = ImportRow.ReviewStatus.NEEDS_REVIEW

            sheet_rows.append(
                ImportRow(
                    batch=batch,
                    sheet_preview=sheet_preview,
                    sheet_name=sheet_name,
                    row_number=r,
                    block_index=block_index,
                    raw_data=raw_row,
                    raw_date_text=raw_date_str,
                    parsed_date=parsed_date,
                    raw_finance=raw_fin_str,
                    raw_total=raw_tot_str,
                    raw_interest=raw_int_str,
                    raw_extra=raw_ext_str,
                    raw_mobile=raw_mob_str,
                    proposed_classification=proposed,
                    final_classification=proposed,
                    interpreted_principal=interp_principal,
                    interpreted_interest=interp_interest,
                    interpreted_balance=interp_balance,
                    target_loan_group=f"Loan Block {block_index}",
                    sub_borrower_note=sub_borrower_note,
                    flags=list(dict.fromkeys(flags)),
                    review_status=review_status,
                )
            )

        # Match existing customer by normalized mobile or exact/case-insensitive name
        valid_norms = [m["normalized"] for m in detected_mobiles if m["is_valid"]]
        matched_cust = None
        if valid_norms:
            matched_cust = Customer.objects.filter(
                Q(primary_mobile__in=valid_norms) | Q(contacts__mobile_number__in=valid_norms)
            ).first()
            if matched_cust and matched_cust.full_name.strip().lower() != clean_customer_name.lower():
                sheet_warnings.append(
                    f"CONFLICTING_MOBILE_CUSTOMER: Mobile matches existing '{matched_cust.full_name}' ({matched_cust.customer_code})"
                )
        if not matched_cust:
            matched_cust = Customer.objects.filter(full_name__iexact=clean_customer_name).first()

        if len(detected_mobiles) > 1:
            sheet_warnings.append("MULTIPLE_MOBILE_NUMBERS")
        if any(not m["is_valid"] for m in detected_mobiles):
            sheet_warnings.append("INVALID_MOBILE_FORMAT")
        if not detected_mobiles:
            sheet_warnings.append("MISSING_MOBILE_NUMBER")

        needs_rev = any(row.review_status == ImportRow.ReviewStatus.NEEDS_REVIEW for row in sheet_rows)
        sheet_preview.matched_customer = matched_cust
        sheet_preview.detected_mobiles = detected_mobiles
        sheet_preview.block_count = block_index
        sheet_preview.warnings = sheet_warnings
        sheet_preview.review_status = (
            ImportSheetPreview.ReviewStatus.NEEDS_REVIEW if needs_rev else ImportSheetPreview.ReviewStatus.CONFIRMED
        )
        sheet_preview.save()
        sheet_previews.append(sheet_preview)
        all_rows_to_create.extend(sheet_rows)

    # Flag cross-sheet shared mobile numbers
    shared_mobiles = {m for m, sheets in mobile_to_sheets.items() if len(sheets) > 1}
    if shared_mobiles:
        for sp in sheet_previews:
            sp_norms = {m["normalized"] for m in sp.detected_mobiles if m["is_valid"]}
            overlap = sp_norms & shared_mobiles
            if overlap:
                sp.warnings = list(dict.fromkeys(sp.warnings + [f"SHARED_MOBILE_ACROSS_SHEETS: {', '.join(sorted(overlap))}"]))
                sp.save(update_fields=["warnings"])

    ImportRow.objects.bulk_create(all_rows_to_create)

    refresh_batch_counts(batch, sheet_mappings=sheet_mappings)
    return batch


def refresh_batch_counts(batch: ImportBatch, sheet_mappings: dict | None = None) -> ImportBatch:
    rows = batch.rows.all()
    total = rows.count()
    confirmed = rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED).count()
    needs_review = rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).count()
    skipped = rows.filter(review_status=ImportRow.ReviewStatus.SKIPPED).count()
    imported = rows.filter(review_status=ImportRow.ReviewStatus.IMPORTED).count()

    batch.sheet_count = batch.sheets.count()
    batch.total_rows = total
    batch.confirmed_count = confirmed
    batch.needs_review_count = needs_review
    batch.skipped_count = skipped
    batch.imported_count = imported
    if sheet_mappings is not None:
        batch.column_mapping_config = sheet_mappings

    if imported > 0 and imported >= confirmed:
        batch.status = ImportBatch.Status.IMPORTED
    elif needs_review == 0 and total > 0:
        batch.status = ImportBatch.Status.READY_TO_IMPORT
    elif total > 0:
        batch.status = ImportBatch.Status.IN_REVIEW

    batch.analysis_summary = {
        "total_sheets": batch.sheet_count,
        "total_rows": total,
        "confirmed_rows": confirmed,
        "needs_review_rows": needs_review,
        "skipped_rows": skipped,
        "imported_rows": imported,
        "flagged_rows": rows.exclude(flags=[]).count(),
    }
    batch.save()
    return batch
