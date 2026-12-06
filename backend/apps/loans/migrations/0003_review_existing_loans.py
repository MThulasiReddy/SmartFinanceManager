from decimal import Decimal, ROUND_HALF_UP
from django.db import migrations


def review_and_flag_legacy_loans(apps, schema_editor):
    Loan = apps.get_model("loans", "Loan")

    for loan in Loan.objects.all():
        if loan.loan_type in ("INTEREST_BASED", "FINANCE"):
            continue

        loan.legacy_loan_type = loan.loan_type

        # Clear unambiguous MONTHLY_INTEREST (non-compounding, valid rate) -> Interest-Based Loan
        if (
            loan.loan_type == "MONTHLY_INTEREST"
            and not loan.compounding_enabled
            and loan.interest_rate is not None
            and loan.interest_rate > Decimal("0")
        ):
            monthly_amt = (
                (loan.principal_amount * loan.interest_rate / Decimal("100"))
                .quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
            loan.monthly_interest_amount = monthly_amt
            loan.loan_type = "INTEREST_BASED"
            loan.needs_classification_review = False
            loan.classification_review_note = ""
            loan.save(
                update_fields=[
                    "legacy_loan_type",
                    "monthly_interest_amount",
                    "loan_type",
                    "needs_classification_review",
                    "classification_review_note",
                ]
            )
            continue

        # Clear unambiguous FIXED_FINANCE with TOTAL_TERM -> Finance Loan
        if (
            loan.loan_type == "FIXED_FINANCE"
            and loan.interest_period == "TOTAL_TERM"
            and loan.fixed_interest_amount is not None
            and loan.fixed_interest_amount >= Decimal("0")
        ):
            loan.total_repayment_amount = (loan.principal_amount + loan.fixed_interest_amount).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            loan.loan_type = "FINANCE"
            loan.needs_classification_review = False
            loan.classification_review_note = ""
            loan.save(
                update_fields=[
                    "legacy_loan_type",
                    "total_repayment_amount",
                    "loan_type",
                    "needs_classification_review",
                    "classification_review_note",
                ]
            )
            continue

        # Ambiguous legacy arrangement -> preserve original terms untouched & flag for manual review
        loan.needs_classification_review = True
        loan.classification_review_note = (
            f"Legacy '{loan.loan_type}' loan preserved as-is. "
            "Please review and confirm whether this is an Interest-Based Loan or a Finance Loan (Fixed Total Repayment)."
        )
        loan.save(
            update_fields=[
                "legacy_loan_type",
                "needs_classification_review",
                "classification_review_note",
            ]
        )


def reverse_noop(apps, schema_editor):
    # Preserve existing data safely on reverse without destructive mutations
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("loans", "0002_loan_classification_review_note_and_more"),
    ]

    operations = [
        migrations.RunPython(review_and_flag_legacy_loans, reverse_code=reverse_noop),
    ]
