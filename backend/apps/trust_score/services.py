"""
Internal Customer Trust Score Calculation Service (0-100).

Rules:
- Never penalizes customers merely for having multiple active loans.
- Partial payments are NOT counted as missed payments.
- Evaluates repayments against contractual due dates and amounts.
- Supports manual adjustments with mandatory reason and full history trail.
"""
from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from apps.core.decimal_utils import ZERO, round_money
from .models import CustomerTrustScore, TrustScoreHistory


def recalculate_customer_trust_score(
    customer,
    *,
    trigger_event: str = TrustScoreHistory.TriggerEvent.RECALCULATION,
    reason: str = "",
    changed_by=None,
) -> CustomerTrustScore:
    from apps.loans.models import Loan, LoanScheduleItem
    from apps.payments.models import Payment

    today = timezone.localdate()

    # Load existing score record or create initial baseline (75)
    trust_obj, created = CustomerTrustScore.objects.get_or_create(
        customer=customer,
        defaults={
            "score": 75,
            "category": CustomerTrustScore.Category.GOOD,
            "explanation": {"summary": "New customer baseline score."},
        },
    )
    previous_score = trust_obj.score

    loans = list(customer.loans.exclude(status=Loan.Status.CANCELLED))
    closed_loans_count = sum(1 for ln in loans if ln.status == Loan.Status.CLOSED)

    schedule_items = list(
        LoanScheduleItem.objects.filter(
            loan__customer=customer,
            loan__status__in=[*Loan.OPEN_STATUSES, Loan.Status.CLOSED],
            due_date__lte=today,
        ).exclude(status__in=[LoanScheduleItem.Status.WAIVED, LoanScheduleItem.Status.SKIPPED])
    )

    confirmed_payments = list(
        Payment.objects.filter(customer=customer, status=Payment.Status.CONFIRMED).order_by("payment_date")
    )

    on_time_count = 0
    partial_count = 0
    late_count = 0
    missed_count = 0
    delay_days_list = []

    for item in schedule_items:
        if item.status == LoanScheduleItem.Status.PAID:
            if item.settled_at and item.settled_at <= item.due_date:
                on_time_count += 1
            else:
                late_count += 1
                if item.settled_at:
                    delay_days_list.append(max(0, (item.settled_at - item.due_date).days))
        elif item.status == LoanScheduleItem.Status.PARTIAL or item.paid_amount > ZERO:
            # Partial payment is NOT a missed payment
            partial_count += 1
            if today > item.due_date:
                delay_days_list.append((today - item.due_date).days)
        else:
            # Zero paid past due date
            days_past = (today - item.due_date).days
            if days_past > 7:
                missed_count += 1
                delay_days_list.append(days_past)
            elif days_past > 0:
                late_count += 1
                delay_days_list.append(days_past)

    # Also check loan-level due_date if no schedule items exist for an overdue loan
    if not schedule_items:
        for ln in loans:
            if ln.status != Loan.Status.CLOSED and ln.due_date and ln.due_date < today:
                days_past = (today - ln.due_date).days
                has_any_payment = any(p.loan_id == ln.id for p in confirmed_payments)
                if has_any_payment:
                    partial_count += 1
                elif days_past > 7:
                    missed_count += 1
                else:
                    late_count += 1
                delay_days_list.append(days_past)

    total_evaluated_obligations = on_time_count + partial_count + late_count + missed_count
    if total_evaluated_obligations > 0:
        # Credit partial payments with 0.65 toward reliability (never treated as missed)
        effective_on_time = Decimal(on_time_count) + (Decimal(partial_count) * Decimal("0.65"))
        on_time_ratio = round_money((effective_on_time / Decimal(total_evaluated_obligations)) * Decimal("100"))
    else:
        on_time_ratio = Decimal("100.00")

    avg_delay = (
        round_money(Decimal(sum(delay_days_list)) / Decimal(len(delay_days_list)))
        if delay_days_list
        else Decimal("0.00")
    )

    # Base score starts at 75; improves with consistent repayments & loan closures, drops with delays/misses.
    raw_score = Decimal("75")
    # Consistent payments boost
    consistent_payments_bonus = min(Decimal("15"), Decimal(len(confirmed_payments)) * Decimal("1.5"))
    closure_bonus = min(Decimal("15"), Decimal(closed_loans_count) * Decimal("5"))
    on_time_bonus = Decimal(on_time_count) * Decimal("2")
    partial_neutral_penalty = Decimal(partial_count) * Decimal("1")  # Gentle minor adjustment, NOT missed penalty
    late_penalty = Decimal(late_count) * Decimal("4")
    missed_penalty = Decimal(missed_count) * Decimal("10")
    delay_penalty = min(Decimal("15"), avg_delay * Decimal("0.3"))

    computed = (
        raw_score
        + consistent_payments_bonus
        + closure_bonus
        + on_time_bonus
        - partial_neutral_penalty
        - late_penalty
        - missed_penalty
        - delay_penalty
        + Decimal(trust_obj.manual_adjustment)
    )
    final_score = max(0, min(100, int(round(computed))))
    category = CustomerTrustScore.category_for_score(final_score)

    explanation = {
        "base_score": 75,
        "confirmed_payments_count": len(confirmed_payments),
        "consistent_payments_bonus": str(consistent_payments_bonus),
        "completed_loans_count": closed_loans_count,
        "closure_bonus": str(closure_bonus),
        "on_time_installments": on_time_count,
        "partial_installments": partial_count,
        "late_installments": late_count,
        "missed_installments": missed_count,
        "average_delay_days": str(avg_delay),
        "on_time_ratio_percent": str(on_time_ratio),
        "manual_adjustment": trust_obj.manual_adjustment,
        "manual_adjustment_reason": trust_obj.manual_adjustment_reason,
        "notes": [
            "Multiple active loans do not reduce this score.",
            "Partial repayments are recognized as active engagement, not missed payments.",
        ],
    }

    with transaction.atomic():
        trust_obj.score = final_score
        trust_obj.category = category
        trust_obj.on_time_ratio = on_time_ratio
        trust_obj.average_delay_days = avg_delay
        trust_obj.completed_loans_count = closed_loans_count
        trust_obj.partial_payments_count = partial_count
        trust_obj.late_payments_count = late_count
        trust_obj.missed_payments_count = missed_count
        trust_obj.explanation = explanation
        trust_obj.save()

        if created or previous_score != final_score or trigger_event == TrustScoreHistory.TriggerEvent.MANUAL_ADJUSTMENT:
            TrustScoreHistory.objects.create(
                customer=customer,
                previous_score=previous_score,
                new_score=final_score,
                category=category,
                trigger_event=trigger_event,
                reason=reason or f"Trust score updated from {previous_score} to {final_score}.",
                explanation_snapshot=explanation,
                changed_by=changed_by,
            )

    return trust_obj
