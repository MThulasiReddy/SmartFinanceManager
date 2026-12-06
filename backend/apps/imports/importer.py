"""
Confirmed Historical Import Execution Engine.

Rules:
- Executes ONLY after explicit administrator confirmation.
- Never invents missing interest rates or due dates.
- Preserves original dates, customer identities, sheet names, and mobile numbers.
- Links every imported row back to created Customer, Loan, Payment, and FinancialTransaction.
- Records full AuditLog migration history.
"""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.core.decimal_utils import ZERO, round_money
from apps.core.phone_utils import normalize_indian_mobile
from apps.customers.models import Customer, CustomerContact
from apps.interest.models import InterestAccrual
from apps.loans.models import Loan
from apps.loans.services import create_loan, refresh_loan_status
from apps.payments.services import record_payment
from apps.trust_score.models import TrustScoreHistory
from apps.trust_score.services import recalculate_customer_trust_score
from .analyzer import refresh_batch_counts
from .models import ImportBatch, ImportRow, ImportSheetPreview


def execute_confirmed_import(
    *,
    batch: ImportBatch,
    skip_unresolved: bool = False,
    user=None,
    request=None,
) -> dict:
    if batch.status == ImportBatch.Status.IMPORTED:
        raise ValidationError("This import batch has already been imported.")

    unresolved_count = batch.rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).count()
    if unresolved_count > 0 and not skip_unresolved:
        raise ValidationError(
            f"{unresolved_count} row(s) still require administrator review. "
            "Classify or skip them first, or confirm with skip_unresolved=true."
        )

    created_customers = 0
    created_loans = 0
    created_payments = 0
    skipped_rows = 0
    imported_rows = 0
    errors = []

    with transaction.atomic():
        if skip_unresolved:
            batch.rows.filter(review_status=ImportRow.ReviewStatus.NEEDS_REVIEW).update(
                review_status=ImportRow.ReviewStatus.SKIPPED
            )

        for sheet in batch.sheets.select_related("matched_customer").order_by("sheet_name"):
            if sheet.review_status == ImportSheetPreview.ReviewStatus.SKIPPED:
                sheet.rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED).update(
                    review_status=ImportRow.ReviewStatus.SKIPPED
                )
                continue

            confirmed_rows = list(
                sheet.rows.filter(review_status=ImportRow.ReviewStatus.CONFIRMED).order_by("row_number")
            )
            if not confirmed_rows:
                continue

            # Resolve or create Customer cleanly without creating duplicates
            customer = sheet.matched_customer
            if not customer:
                valid_mobiles = [m["normalized"] for m in sheet.detected_mobiles if m.get("is_valid")]
                primary_mobile = valid_mobiles[0] if valid_mobiles else ""
                earliest_date = min(
                    (r.parsed_date for r in confirmed_rows if r.parsed_date is not None),
                    default=timezone.localdate(),
                )
                customer = Customer.objects.create(
                    full_name=sheet.detected_customer_name or sheet.sheet_name,
                    primary_mobile=primary_mobile,
                    joining_date=earliest_date,
                    source_sheet_name=sheet.sheet_name,
                    notes=f"Migrated from Excel sheet '{sheet.sheet_name}' (Batch {batch.file_name}).",
                    created_by=user,
                )
                created_customers += 1
                recalculate_customer_trust_score(
                    customer,
                    trigger_event=TrustScoreHistory.TriggerEvent.INITIAL,
                    reason="Initial score created during Excel migration.",
                    changed_by=user,
                )

            # Attach all detected valid/raw mobiles cleanly to CustomerContact
            for idx, mob_info in enumerate(sheet.detected_mobiles):
                norm = mob_info.get("normalized", "")
                if not norm:
                    continue
                CustomerContact.objects.get_or_create(
                    customer=customer,
                    mobile_number=norm,
                    defaults={
                        "raw_value": mob_info.get("raw", norm),
                        "label": CustomerContact.Label.PRIMARY if (idx == 0 and customer.primary_mobile == norm) else CustomerContact.Label.ALTERNATE,
                        "is_primary": (idx == 0 and customer.primary_mobile == norm),
                        "is_valid_format": bool(mob_info.get("is_valid", False)),
                    },
                )

            # Process confirmed rows grouped by target_loan_group
            loan_groups: dict[str, Loan] = {}
            current_loan: Loan | None = None

            for row in confirmed_rows:
                cls_type = row.final_classification
                if cls_type in (
                    ImportRow.Classification.BLANK_ROW,
                    ImportRow.Classification.SUMMARY_ROW,
                    ImportRow.Classification.MOBILE_ONLY,
                    ImportRow.Classification.BALANCE_UPDATE_ONLY,
                ):
                    row.created_customer = customer
                    row.review_status = (
                        ImportRow.ReviewStatus.IMPORTED
                        if cls_type == ImportRow.Classification.MOBILE_ONLY
                        else ImportRow.ReviewStatus.SKIPPED
                    )
                    row.save(update_fields=["created_customer", "review_status", "updated_at"])
                    if row.review_status == ImportRow.ReviewStatus.SKIPPED:
                        skipped_rows += 1
                    else:
                        imported_rows += 1
                    continue

                if cls_type == ImportRow.Classification.AMBIGUOUS:
                    errors.append(f"{sheet.sheet_name} row {row.row_number}: Ambiguous classification cannot be imported.")
                    row.review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                    row.save(update_fields=["review_status", "updated_at"])
                    continue

                if not row.parsed_date:
                    errors.append(f"{sheet.sheet_name} row {row.row_number}: Missing valid date.")
                    row.review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                    row.save(update_fields=["review_status", "updated_at"])
                    continue

                group_key = row.target_loan_group or f"Loan Block {row.block_index}"

                if cls_type in (ImportRow.Classification.NEW_LOAN, ImportRow.Classification.ADDITIONAL_DISBURSEMENT):
                    principal = round_money(row.interpreted_principal or ZERO)
                    if principal <= ZERO:
                        row.review_status = ImportRow.ReviewStatus.SKIPPED
                        row.save(update_fields=["review_status", "updated_at"])
                        skipped_rows += 1
                        continue

                    # Never invent missing interest rate or due date!
                    notes_parts = [f"Imported from sheet '{sheet.sheet_name}', row {row.row_number}."]
                    if row.sub_borrower_note:
                        notes_parts.append(f"Reference/Sub-note: {row.sub_borrower_note}.")
                    if row.admin_notes:
                        notes_parts.append(row.admin_notes)

                    loan = create_loan(
                        validated_data={
                            "customer": customer,
                            "loan_type": Loan.LoanType.CUSTOM,
                            "interest_calculation_method": Loan.InterestMethod.CUSTOM,
                            "principal_amount": principal,
                            "interest_rate": None,  # Never invented
                            "fixed_interest_amount": None,
                            "interest_period": Loan.InterestPeriod.MONTHLY,
                            "loan_start_date": row.parsed_date,
                            "due_date": None,  # Never invented
                            "repayment_schedule": Loan.RepaymentSchedule.FLEXIBLE,
                            "agreement_notes": " ".join(notes_parts),
                            "is_imported": True,
                            "legacy_loan_type": "IMPORTED_EXCEL",
                            "needs_classification_review": True,
                            "classification_review_note": f"Imported from Excel sheet '{sheet.sheet_name}'. Classify as Interest-Based Loan or Finance Loan when ready.",
                            "source_reference": f"{batch.file_name} | {sheet.sheet_name} | Row {row.row_number}",
                        },
                        user=user,
                        record_in_cashbook=False,  # Keep historical migration separate from today's live cashbook
                        request=request,
                    )
                    loan_groups[group_key] = loan
                    current_loan = loan
                    created_loans += 1

                    # If row also had an interest component on the exact same line (rare), record it
                    extra_int = round_money(row.interpreted_interest or ZERO)
                    if extra_int > ZERO:
                        InterestAccrual.objects.create(
                            loan=loan,
                            period_start=row.parsed_date,
                            period_end=row.parsed_date,
                            principal_basis=principal,
                            accrued_amount=extra_int,
                            is_adjustment=False,
                            is_locked=True,
                            notes=f"Historical interest recorded on disbursement row {row.row_number}.",
                            created_by=user,
                        )
                        record_payment(
                            customer=customer,
                            loan=loan,
                            payment_date=row.parsed_date,
                            total_amount=extra_int,
                            principal_component=ZERO,
                            interest_component=extra_int,
                            notes=f"Imported from {sheet.sheet_name} row {row.row_number}",
                            record_in_cashbook=False,
                            is_imported=True,
                            user=user,
                            request=request,
                        )
                        created_payments += 1

                    row.created_customer = customer
                    row.created_loan = loan
                    row.review_status = ImportRow.ReviewStatus.IMPORTED
                    row.save(update_fields=["created_customer", "created_loan", "review_status", "updated_at"])
                    imported_rows += 1
                    continue

                # Repayment row (PRINCIPAL_REPAYMENT, INTEREST_PAYMENT, COMBINED_REPAYMENT)
                target_loan = loan_groups.get(group_key) or current_loan
                if not target_loan:
                    errors.append(
                        f"{sheet.sheet_name} row {row.row_number}: Repayment has no preceding loan in group '{group_key}'."
                    )
                    row.review_status = ImportRow.ReviewStatus.NEEDS_REVIEW
                    row.save(update_fields=["review_status", "updated_at"])
                    continue

                p_amt = round_money(row.interpreted_principal or ZERO) if cls_type in (
                    ImportRow.Classification.PRINCIPAL_REPAYMENT,
                    ImportRow.Classification.COMBINED_REPAYMENT,
                ) else ZERO
                i_amt = round_money(row.interpreted_interest or ZERO) if cls_type in (
                    ImportRow.Classification.INTEREST_PAYMENT,
                    ImportRow.Classification.COMBINED_REPAYMENT,
                ) else ZERO
                total_amt = round_money(p_amt + i_amt)

                if total_amt <= ZERO:
                    row.review_status = ImportRow.ReviewStatus.SKIPPED
                    row.save(update_fields=["review_status", "updated_at"])
                    skipped_rows += 1
                    continue

                # For historical interest payments on imported loans with no hardcoded rate,
                # record matching InterestAccrual so outstanding_interest balances accurately.
                if i_amt > ZERO and target_loan.interest_rate is None:
                    InterestAccrual.objects.create(
                        loan=target_loan,
                        period_start=row.parsed_date,
                        period_end=row.parsed_date,
                        principal_basis=target_loan.principal_amount,
                        accrued_amount=i_amt,
                        is_adjustment=False,
                        is_locked=True,
                        notes=f"Historical interest entry imported from {sheet.sheet_name} row {row.row_number}.",
                        created_by=user,
                    )

                pay, _ = record_payment(
                    customer=customer,
                    loan=target_loan,
                    payment_date=row.parsed_date,
                    total_amount=total_amt,
                    principal_component=p_amt,
                    interest_component=i_amt,
                    notes=f"Imported from {sheet.sheet_name} row {row.row_number}. {row.admin_notes}".strip(),
                    record_in_cashbook=False,
                    is_imported=True,
                    user=user,
                    request=request,
                )
                created_payments += 1
                row.created_customer = customer
                row.created_loan = target_loan
                row.created_payment = pay
                row.review_status = ImportRow.ReviewStatus.IMPORTED
                row.save(update_fields=["created_customer", "created_loan", "created_payment", "review_status", "updated_at"])
                imported_rows += 1

            for ln in loan_groups.values():
                refresh_loan_status(ln)

            sheet.matched_customer = customer
            sheet.review_status = ImportSheetPreview.ReviewStatus.IMPORTED
            sheet.save(update_fields=["matched_customer", "review_status", "updated_at"])

        batch.imported_by = user
        batch.imported_at = timezone.now()
        batch.import_summary = {
            "customers_created": created_customers,
            "loans_created": created_loans,
            "payments_created": created_payments,
            "rows_imported": imported_rows,
            "rows_skipped": skipped_rows,
            "errors": errors,
        }
        refresh_batch_counts(batch)
        if not errors:
            batch.status = ImportBatch.Status.IMPORTED
            batch.save(update_fields=["status", "updated_at"])

        log_audit_event(
            actor=user,
            action=AuditLog.Action.IMPORT,
            entity_type="ImportBatch",
            entity_id=str(batch.id),
            description=f"Executed Excel migration for '{batch.file_name}': {created_customers} customers, {created_loans} loans, {created_payments} payments.",
            after_state=batch.import_summary,
            request=request,
        )

    return batch.import_summary
