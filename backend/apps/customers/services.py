from decimal import Decimal
from django.utils import timezone

from apps.core.decimal_utils import ZERO, round_money
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan, LoanScheduleItem


def compute_customer_portfolio_metrics(customer) -> dict:
    """Compute exact real-time metrics across all loans of a customer."""
    today = timezone.localdate()
    loans = list(customer.loans.all())

    active_statuses = set(Loan.OPEN_STATUSES)
    active_loans_count = 0
    total_original_principal = ZERO
    total_principal_repaid = ZERO
    total_interest_collected = ZERO
    total_outstanding_principal = ZERO
    total_outstanding_interest = ZERO
    nearest_deadline = None

    for ln in loans:
        if ln.status == Loan.Status.CANCELLED:
            continue
        summary = calculate_loan_financial_summary(ln, as_of_date=today)
        total_original_principal += summary.original_principal
        total_principal_repaid += summary.principal_repaid
        total_interest_collected += summary.interest_received
        total_outstanding_principal += summary.outstanding_principal
        total_outstanding_interest += summary.outstanding_interest

        if ln.status in active_statuses:
            active_loans_count += 1
            # Nearest open schedule deadline or loan due_date
            open_sched_date = (
                ln.schedule_items.exclude(
                    status__in=[
                        LoanScheduleItem.Status.PAID,
                        LoanScheduleItem.Status.WAIVED,
                        LoanScheduleItem.Status.SKIPPED,
                    ]
                )
                .order_by("due_date")
                .values_list("due_date", flat=True)
                .first()
            )
            cand_date = open_sched_date or ln.due_date
            if cand_date and (nearest_deadline is None or cand_date < nearest_deadline):
                nearest_deadline = cand_date

    trust_score_obj = getattr(customer, "trust_score", None)
    return {
        "active_loans_count": active_loans_count,
        "total_loans_count": len([l for l in loans if l.status != Loan.Status.CANCELLED]),
        "total_original_principal": round_money(total_original_principal),
        "total_principal_repaid": round_money(total_principal_repaid),
        "total_interest_collected": round_money(total_interest_collected),
        "outstanding_principal": round_money(total_outstanding_principal),
        "outstanding_interest": round_money(total_outstanding_interest),
        "nearest_deadline": nearest_deadline,
        "trust_score": trust_score_obj.score if trust_score_obj else 75,
        "trust_category": trust_score_obj.category if trust_score_obj else "GOOD",
    }


def resolve_customer_for_user(user):
    """
    Resolve the Customer profile linked to a User without modifying database rows.
    1. Direct OneToOne link (`user.customer_profile`)
    2. Read-only fallback for Django-created CUSTOMER users matching normalized
       phone_number/username against unlinked Customer records.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return None
    linked = getattr(user, "customer_profile", None)
    if linked is not None:
        return linked
    if getattr(user, "role", None) != "CUSTOMER":
        return None

    from apps.core.phone_utils import normalize_indian_mobile
    from .models import Customer

    candidate_mobiles = []
    for raw in (getattr(user, "phone_number", ""), getattr(user, "username", "")):
        norm, is_valid, _ = normalize_indian_mobile(raw)
        if is_valid and norm not in candidate_mobiles:
            candidate_mobiles.append(norm)

    for mob in candidate_mobiles:
        matched = (
            Customer.objects.filter(user__isnull=True, primary_mobile=mob).first()
            or Customer.objects.filter(user__isnull=True, contacts__mobile_number=mob).first()
        )
        if matched is not None:
            return matched
    return None
