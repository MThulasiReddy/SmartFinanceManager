"""
Decimal Interest & Balance Calculation Engine for Smart Money Manager.

Supports the two core lending methods:
1. Interest-Based Loan (INTEREST_BASED):
   - Stores original principal & agreed monthly interest amount (₹/month).
   - Interest payments never reduce principal.
   - Principal remains outstanding until explicitly repaid (full or partial).
2. Finance Loan (FINANCE - Fixed Total Repayment):
   - Stores original principal & fixed total repayment amount.
   - Agreed interest/profit = total_repayment_amount - principal_amount.
   - Never adds additional monthly or compounding interest.
   - Installments reduce remaining payable until ₹0 (Completed).

Also safely evaluates legacy unreviewed loans using their preserved original terms.
"""
import calendar
import datetime
from dataclasses import dataclass
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.core.decimal_utils import HUNDRED, ZERO, round_money, to_decimal


def is_leap_year(year: int) -> bool:
    return calendar.isleap(year)


def add_months(start_date: datetime.date, months: int) -> datetime.date:
    """Add exact calendar months, clamping day to the target month's last day."""
    total_months = (start_date.month - 1) + months
    year = start_date.year + total_months // 12
    month = total_months % 12 + 1
    max_day = calendar.monthrange(year, month)[1]
    return datetime.date(year, month, min(start_date.day, max_day))


def calendar_months_and_partial_days(
    start_date: datetime.date, end_date: datetime.date
) -> tuple[int, int, int]:
    """Decompose [start_date, end_date] into (full_months, remaining_days, days_in_partial_month)."""
    if end_date <= start_date:
        return 0, 0, calendar.monthrange(start_date.year, start_date.month)[1]

    months = (end_date.year - start_date.year) * 12 + (end_date.month - start_date.month)
    candidate = add_months(start_date, months)
    if candidate > end_date:
        months -= 1
        candidate = add_months(start_date, months)

    remaining_days = (end_date - candidate).days
    next_anchor = add_months(start_date, months + 1)
    days_in_partial_cycle = max(1, (next_anchor - candidate).days)
    return months, remaining_days, days_in_partial_cycle


def year_fraction_actual_actual(start_date: datetime.date, end_date: datetime.date) -> Decimal:
    if end_date <= start_date:
        return ZERO
    total_fraction = ZERO
    cursor = start_date
    while cursor < end_date:
        year_end = datetime.date(cursor.year, 12, 31)
        segment_end = min(end_date, year_end + datetime.timedelta(days=1))
        days = Decimal((segment_end - cursor).days)
        denom = Decimal("366") if is_leap_year(cursor.year) else Decimal("365")
        total_fraction += days / denom
        cursor = segment_end
    return total_fraction


def days_30_360(start_date: datetime.date, end_date: datetime.date) -> int:
    d1 = min(start_date.day, 30)
    d2 = 30 if (end_date.day == 31 and d1 == 30) else end_date.day
    return (end_date.year - start_date.year) * 360 + (end_date.month - start_date.month) * 30 + (d2 - d1)


def compute_period_units(
    start_date: datetime.date,
    end_date: datetime.date,
    interest_period: str,
    day_count_convention: str,
    custom_period_days: int | None = None,
) -> Decimal:
    if end_date <= start_date:
        return ZERO

    actual_days = Decimal((end_date - start_date).days)

    if interest_period == "DAILY":
        return actual_days
    if interest_period == "WEEKLY":
        return actual_days / Decimal("7")
    if interest_period == "CUSTOM_DAYS":
        cycle = Decimal(str(custom_period_days or 30))
        return actual_days / cycle
    if interest_period == "TOTAL_TERM":
        return Decimal("1")
    if interest_period == "YEARLY":
        if day_count_convention == "ACTUAL_360":
            return actual_days / Decimal("360")
        if day_count_convention == "THIRTY_360":
            return Decimal(days_30_360(start_date, end_date)) / Decimal("360")
        if day_count_convention == "ACTUAL_ACTUAL":
            return year_fraction_actual_actual(start_date, end_date)
        return actual_days / Decimal("365")

    if day_count_convention == "ACTUAL_365":
        return (actual_days / Decimal("365")) * Decimal("12")
    if day_count_convention == "ACTUAL_360":
        return actual_days / Decimal("30")
    if day_count_convention == "THIRTY_360":
        return Decimal(days_30_360(start_date, end_date)) / Decimal("30")
    if day_count_convention == "ACTUAL_ACTUAL":
        return year_fraction_actual_actual(start_date, end_date) * Decimal("12")

    full_months, rem_days, cycle_days = calendar_months_and_partial_days(start_date, end_date)
    return Decimal(full_months) + (Decimal(rem_days) / Decimal(cycle_days))


def compute_simple_or_compound_interest(
    *,
    principal: Decimal,
    rate_percent: Decimal | None,
    fixed_amount: Decimal | None,
    method: str,
    interest_period: str,
    day_count_convention: str,
    rounding_mode: str,
    start_date: datetime.date,
    end_date: datetime.date,
    custom_period_days: int | None = None,
    compounding_enabled: bool = False,
) -> Decimal:
    """Pure Decimal calculation for legacy or estimator computations."""
    if end_date <= start_date or principal <= ZERO:
        return ZERO

    if method == "FIXED_AMOUNT":
        fixed = to_decimal(fixed_amount, ZERO) or ZERO
        if fixed <= ZERO:
            return ZERO
        if interest_period == "TOTAL_TERM":
            return round_money(fixed, rounding_mode)
        periods = compute_period_units(
            start_date, end_date, interest_period, day_count_convention, custom_period_days
        )
        return round_money(fixed * periods, rounding_mode)

    rate = to_decimal(rate_percent, None)
    if rate is None or rate <= ZERO:
        return ZERO

    rate_dec = rate / HUNDRED
    periods = compute_period_units(
        start_date, end_date, interest_period, day_count_convention, custom_period_days
    )

    if compounding_enabled and periods > ZERO:
        full_periods = int(periods)
        frac_period = periods - Decimal(full_periods)
        compounded_amount = principal * ((Decimal("1") + rate_dec) ** full_periods)
        if frac_period > ZERO:
            compounded_amount = compounded_amount * (Decimal("1") + (rate_dec * frac_period))
        raw_interest = compounded_amount - principal
    else:
        raw_interest = principal * rate_dec * periods

    return round_money(raw_interest, rounding_mode)


def estimate_loan_returns(
    *,
    loan_type: str,
    principal: Decimal,
    monthly_interest_amount: Decimal | None = None,
    total_repayment_amount: Decimal | None = None,
    duration_months: Decimal | None = None,
    start_date: datetime.date | None = None,
    end_date: datetime.date | None = None,
) -> dict:
    """
    Calculate clear estimated interest and total returns for the simplified Add Loan form and Calculator.
    """
    p = round_money(to_decimal(principal, ZERO) or ZERO)

    if loan_type == "FINANCE":
        tot = round_money(to_decimal(total_repayment_amount, p) or p)
        if tot < p:
            tot = p
        profit = round_money(tot - p)
        return {
            "loan_type": "FINANCE",
            "principal": f"{p:.2f}",
            "monthly_interest": "0.00",
            "estimated_interest": f"{profit:.2f}",
            "total_return": f"{tot:.2f}",
            "months_estimated": "0.00",
        }

    # INTEREST_BASED
    monthly_int = round_money(to_decimal(monthly_interest_amount, ZERO) or ZERO)
    if duration_months is not None and duration_months > ZERO:
        months = to_decimal(duration_months, Decimal("1")) or Decimal("1")
    elif start_date and end_date and end_date > start_date:
        full_m, rem_d, cycle_d = calendar_months_and_partial_days(start_date, end_date)
        months = Decimal(full_m) + (Decimal(rem_d) / Decimal(cycle_d))
    else:
        months = Decimal("1")

    est_interest = round_money(monthly_int * months)
    total_return = round_money(p + est_interest)
    return {
        "loan_type": "INTEREST_BASED",
        "principal": f"{p:.2f}",
        "monthly_interest": f"{monthly_int:.2f}",
        "estimated_interest": f"{est_interest:.2f}",
        "total_return": f"{total_return:.2f}",
        "months_estimated": f"{months:.2f}",
    }


@dataclass
class LoanFinancialSummary:
    original_principal: Decimal
    principal_repaid: Decimal
    outstanding_principal: Decimal
    original_monthly_interest_amount: Decimal
    monthly_interest_amount: Decimal
    total_repayment_amount: Decimal
    agreed_interest_amount: Decimal
    total_collected: Decimal
    remaining_payable: Decimal
    locked_accrued_interest: Decimal
    dynamic_accrued_interest: Decimal
    interest_adjustments: Decimal
    accrued_interest: Decimal
    interest_received: Decimal
    outstanding_interest: Decimal
    other_charges_received: Decimal
    total_contractual_due: Decimal
    as_of_date: datetime.date


def monthly_interest_for_principal(loan, principal_basis: Decimal) -> Decimal:
    """Compute monthly rupee interest for a given principal using the loan's agreed rate."""
    if principal_basis <= ZERO:
        return ZERO
    orig_p = round_money(loan.principal_amount, loan.rounding_mode)
    if principal_basis == orig_p and loan.monthly_interest_amount is not None:
        return round_money(loan.monthly_interest_amount, loan.rounding_mode)
    eff_rate = loan.interest_rate
    if eff_rate is None and orig_p > ZERO and loan.monthly_interest_amount is not None:
        eff_rate = (loan.monthly_interest_amount / orig_p) * HUNDRED
    if eff_rate is not None and eff_rate > ZERO:
        return round_money(principal_basis * (eff_rate / HUNDRED), loan.rounding_mode)
    if loan.monthly_interest_amount is not None and orig_p > ZERO:
        return round_money(loan.monthly_interest_amount * (principal_basis / orig_p), loan.rounding_mode)
    return ZERO


def _get_principal_timeline(
    loan,
    window_start: datetime.date,
    window_end: datetime.date,
    repayments: list[dict] | None = None,
) -> list[tuple[datetime.date, datetime.date, Decimal]]:
    if repayments is None:
        from apps.payments.models import Payment

        repayments = list(
            Payment.objects.filter(
                loan=loan,
                status=Payment.Status.CONFIRMED,
                principal_component__gt=ZERO,
                payment_date__lte=window_end,
            )
            .order_by("payment_date", "created_at")
            .values("payment_date", "principal_component")
        )
    else:
        repayments = [r for r in repayments if r["payment_date"] <= window_end]

    current_principal = to_decimal(loan.principal_amount, ZERO) or ZERO
    later_repayments = []
    for rep in repayments:
        amt = to_decimal(rep["principal_component"], ZERO) or ZERO
        if rep["payment_date"] <= window_start:
            current_principal = max(ZERO, current_principal - amt)
        else:
            later_repayments.append((rep["payment_date"], amt))

    segments = []
    cursor = window_start
    for pay_date, amt in later_repayments:
        if pay_date > cursor and current_principal > ZERO:
            segments.append((cursor, pay_date, current_principal))
            cursor = pay_date
        current_principal = max(ZERO, current_principal - amt)

    if window_end > cursor and current_principal > ZERO:
        segments.append((cursor, window_end, current_principal))

    return segments


def compute_interest_based_period_breakdown(
    loan,
    window_start: datetime.date,
    window_end: datetime.date,
    cycle_anchor: datetime.date | None = None,
) -> tuple[Decimal, list[dict]]:
    """
    Calculate simple monthly interest period-by-period over [window_start, window_end],
    respecting the effective payment_date of each principal repayment so completed/due
    periods stay unaffected and subsequent periods use the reduced outstanding principal.
    """
    if window_end <= window_start:
        return ZERO, []

    from apps.payments.models import Payment

    repayments = list(
        Payment.objects.filter(
            loan=loan,
            status=Payment.Status.CONFIRMED,
            principal_component__gt=ZERO,
            payment_date__lte=window_end,
        )
        .order_by("payment_date", "created_at")
        .values("payment_date", "principal_component")
    )

    anchor = cycle_anchor or loan.loan_start_date
    k = max(
        0,
        (window_start.year - anchor.year) * 12
        + (window_start.month - anchor.month)
        - 1,
    )
    while k > 0 and add_months(anchor, k) > window_start:
        k -= 1
    while add_months(anchor, k + 1) <= window_start:
        k += 1

    eff_rate = loan.interest_rate
    if eff_rate is None and loan.principal_amount > ZERO and loan.monthly_interest_amount is not None:
        eff_rate = ((loan.monthly_interest_amount / loan.principal_amount) * HUNDRED).quantize(Decimal("0.0001"))

    total_interest = ZERO
    breakdown = []
    while True:
        c_start = add_months(anchor, k)
        if c_start >= window_end:
            break
        c_end = add_months(anchor, k + 1)
        k += 1
        win_start = max(c_start, window_start)
        win_end = min(c_end, window_end)
        if win_end <= win_start:
            continue

        cycle_days = max(1, (c_end - c_start).days)
        segments = _get_principal_timeline(loan, win_start, win_end, repayments=repayments)
        for s_start, s_end, seg_principal in segments:
            monthly_amt = monthly_interest_for_principal(loan, seg_principal)
            if monthly_amt <= ZERO:
                continue
            if s_start == c_start and s_end == c_end:
                seg_interest = monthly_amt
                months_fraction = Decimal("1.0000")
            else:
                days = Decimal((s_end - s_start).days)
                months_fraction = days / Decimal(cycle_days)
                seg_interest = round_money(monthly_amt * months_fraction, loan.rounding_mode)
            total_interest += seg_interest
            breakdown.append(
                {
                    "period_number": k,
                    "period_start": s_start.isoformat(),
                    "period_end": s_end.isoformat(),
                    "principal_basis": f"{round_money(seg_principal, loan.rounding_mode):.2f}",
                    "interest_rate": str(eff_rate) if eff_rate is not None else None,
                    "monthly_interest_amount": f"{monthly_amt:.2f}",
                    "months_factor": f"{months_fraction:.4f}",
                    "accrued_interest": f"{seg_interest:.2f}",
                    "is_full_cycle": (s_start == c_start and s_end == c_end),
                }
            )

    return round_money(total_interest, loan.rounding_mode), breakdown


def calculate_loan_financial_summary(loan, as_of_date: datetime.date | None = None) -> LoanFinancialSummary:
    """
    Compute exact, audit-accurate balances for INTEREST_BASED, FINANCE, and preserved legacy loans.
    """
    from apps.interest.models import InterestAccrual
    from apps.payments.models import Payment, PaymentAllocation

    effective_as_of = as_of_date or timezone.localdate()
    if loan.status == "CLOSED" and loan.closed_at:
        effective_as_of = min(effective_as_of, loan.closed_at)

    original_principal = round_money(loan.principal_amount, loan.rounding_mode)

    if loan.status == "CANCELLED":
        return LoanFinancialSummary(
            original_principal=original_principal,
            principal_repaid=ZERO,
            outstanding_principal=ZERO,
            original_monthly_interest_amount=round_money(loan.monthly_interest_amount or ZERO, loan.rounding_mode),
            monthly_interest_amount=ZERO,
            total_repayment_amount=round_money(loan.total_repayment_amount or original_principal, loan.rounding_mode),
            agreed_interest_amount=ZERO,
            total_collected=ZERO,
            remaining_payable=ZERO,
            locked_accrued_interest=ZERO,
            dynamic_accrued_interest=ZERO,
            interest_adjustments=ZERO,
            accrued_interest=ZERO,
            interest_received=ZERO,
            outstanding_interest=ZERO,
            other_charges_received=ZERO,
            total_contractual_due=ZERO,
            as_of_date=effective_as_of,
        )

    alloc_qs = PaymentAllocation.objects.filter(
        loan=loan,
        payment__status=Payment.Status.CONFIRMED,
    )
    principal_repaid = round_money(
        alloc_qs.filter(allocation_type=PaymentAllocation.AllocationType.PRINCIPAL).aggregate(
            total=Sum("amount")
        )["total"]
        or ZERO,
        loan.rounding_mode,
    )
    interest_received = round_money(
        alloc_qs.filter(allocation_type=PaymentAllocation.AllocationType.INTEREST).aggregate(
            total=Sum("amount")
        )["total"]
        or ZERO,
        loan.rounding_mode,
    )
    other_charges_received = round_money(
        alloc_qs.filter(allocation_type=PaymentAllocation.AllocationType.OTHER_CHARGES).aggregate(
            total=Sum("amount")
        )["total"]
        or ZERO,
        loan.rounding_mode,
    )

    total_collected = round_money(principal_repaid + interest_received + other_charges_received, loan.rounding_mode)
    outstanding_principal = max(ZERO, round_money(original_principal - principal_repaid, loan.rounding_mode))

    locked_accruals_qs = InterestAccrual.objects.filter(loan=loan, is_locked=True, is_adjustment=False)
    locked_accrued = round_money(
        locked_accruals_qs.aggregate(total=Sum("accrued_amount"))["total"] or ZERO,
        loan.rounding_mode,
    )
    adjustments = round_money(
        InterestAccrual.objects.filter(loan=loan, is_adjustment=True).aggregate(total=Sum("accrued_amount"))["total"]
        or ZERO,
        loan.rounding_mode,
    )

    # 1. FINANCE LOAN (Fixed Total Repayment)
    if loan.loan_type == "FINANCE":
        tot_repay = round_money(loan.total_repayment_amount or original_principal, loan.rounding_mode)
        if tot_repay < original_principal:
            tot_repay = original_principal
        agreed_interest = round_money(tot_repay - original_principal, loan.rounding_mode)
        total_accrued = max(ZERO, round_money(agreed_interest + adjustments, loan.rounding_mode))
        remaining_payable = max(ZERO, round_money(tot_repay + adjustments - total_collected, loan.rounding_mode))
        outstanding_interest = max(ZERO, round_money(total_accrued - interest_received, loan.rounding_mode))
        return LoanFinancialSummary(
            original_principal=original_principal,
            principal_repaid=principal_repaid,
            outstanding_principal=outstanding_principal,
            original_monthly_interest_amount=ZERO,
            monthly_interest_amount=ZERO,
            total_repayment_amount=tot_repay,
            agreed_interest_amount=agreed_interest,
            total_collected=total_collected,
            remaining_payable=remaining_payable,
            locked_accrued_interest=locked_accrued,
            dynamic_accrued_interest=agreed_interest,
            interest_adjustments=adjustments,
            accrued_interest=total_accrued,
            interest_received=interest_received,
            outstanding_interest=outstanding_interest,
            other_charges_received=other_charges_received,
            total_contractual_due=remaining_payable,
            as_of_date=effective_as_of,
        )

    latest_locked_end = (
        locked_accruals_qs.order_by("-period_end").values_list("period_end", flat=True).first()
    )
    accrual_start = latest_locked_end or loan.loan_start_date
    dynamic_accrued = ZERO

    # 2. INTEREST-BASED LOAN (Monthly interest recalculated on remaining principal using original agreed rate)
    if loan.loan_type == "INTEREST_BASED":
        orig_monthly = monthly_interest_for_principal(loan, original_principal)
        current_monthly = monthly_interest_for_principal(loan, outstanding_principal)

        if effective_as_of > accrual_start:
            dynamic_accrued, _ = compute_interest_based_period_breakdown(
                loan,
                accrual_start,
                effective_as_of,
                cycle_anchor=latest_locked_end or loan.loan_start_date,
            )

        total_accrued = max(ZERO, round_money(locked_accrued + dynamic_accrued + adjustments, loan.rounding_mode))
        outstanding_interest = max(ZERO, round_money(total_accrued - interest_received, loan.rounding_mode))
        total_due = round_money(outstanding_principal + outstanding_interest, loan.rounding_mode)

        return LoanFinancialSummary(
            original_principal=original_principal,
            principal_repaid=principal_repaid,
            outstanding_principal=outstanding_principal,
            original_monthly_interest_amount=orig_monthly,
            monthly_interest_amount=current_monthly,
            total_repayment_amount=ZERO,
            agreed_interest_amount=ZERO,
            total_collected=total_collected,
            remaining_payable=total_due,
            locked_accrued_interest=locked_accrued,
            dynamic_accrued_interest=dynamic_accrued,
            interest_adjustments=adjustments,
            accrued_interest=total_accrued,
            interest_received=interest_received,
            outstanding_interest=outstanding_interest,
            other_charges_received=other_charges_received,
            total_contractual_due=total_due,
            as_of_date=effective_as_of,
        )

    # 3. LEGACY UNREVIEWED LOANS (preserve original calculations until reviewed)
    has_rate_or_fixed = (loan.interest_rate is not None and loan.interest_rate > ZERO) or (
        loan.fixed_interest_amount is not None and loan.fixed_interest_amount > ZERO
    )
    if effective_as_of > accrual_start and has_rate_or_fixed and outstanding_principal > ZERO:
        method = loan.interest_calculation_method
        if method == "FLAT":
            dynamic_accrued = compute_simple_or_compound_interest(
                principal=original_principal,
                rate_percent=loan.interest_rate,
                fixed_amount=loan.fixed_interest_amount,
                method=method,
                interest_period=loan.interest_period,
                day_count_convention=loan.day_count_convention,
                rounding_mode=loan.rounding_mode,
                start_date=accrual_start,
                end_date=effective_as_of,
                custom_period_days=loan.custom_period_days,
                compounding_enabled=loan.compounding_enabled,
            )
        elif method == "FIXED_AMOUNT" and loan.interest_period == "TOTAL_TERM":
            if latest_locked_end is None:
                dynamic_accrued = round_money(loan.fixed_interest_amount or ZERO, loan.rounding_mode)
        else:
            segments = _get_principal_timeline(loan, accrual_start, effective_as_of)
            for seg_start, seg_end, seg_principal in segments:
                dynamic_accrued += compute_simple_or_compound_interest(
                    principal=seg_principal,
                    rate_percent=loan.interest_rate,
                    fixed_amount=loan.fixed_interest_amount,
                    method=method,
                    interest_period=loan.interest_period,
                    day_count_convention=loan.day_count_convention,
                    rounding_mode=loan.rounding_mode,
                    start_date=seg_start,
                    end_date=seg_end,
                    custom_period_days=loan.custom_period_days,
                    compounding_enabled=loan.compounding_enabled,
                )
            dynamic_accrued = round_money(dynamic_accrued, loan.rounding_mode)

    total_accrued = max(ZERO, round_money(locked_accrued + dynamic_accrued + adjustments, loan.rounding_mode))
    outstanding_interest = max(ZERO, round_money(total_accrued - interest_received, loan.rounding_mode))
    total_due = round_money(outstanding_principal + outstanding_interest, loan.rounding_mode)

    return LoanFinancialSummary(
        original_principal=original_principal,
        principal_repaid=principal_repaid,
        outstanding_principal=outstanding_principal,
        original_monthly_interest_amount=round_money(loan.monthly_interest_amount or ZERO, loan.rounding_mode),
        monthly_interest_amount=round_money(loan.monthly_interest_amount or ZERO, loan.rounding_mode),
        total_repayment_amount=round_money(loan.total_repayment_amount or ZERO, loan.rounding_mode),
        agreed_interest_amount=round_money(loan.fixed_interest_amount or ZERO, loan.rounding_mode),
        total_collected=total_collected,
        remaining_payable=total_due,
        locked_accrued_interest=locked_accrued,
        dynamic_accrued_interest=dynamic_accrued,
        interest_adjustments=adjustments,
        accrued_interest=total_accrued,
        interest_received=interest_received,
        outstanding_interest=outstanding_interest,
        other_charges_received=other_charges_received,
        total_contractual_due=total_due,
        as_of_date=effective_as_of,
    )


def lock_historical_accrual_up_to(loan, lock_until_date: datetime.date, user=None, reason: str = "") -> None:
    """Lock accrued interest prior to a loan terms edit so historical interest is preserved."""
    from apps.interest.models import InterestAccrual

    if loan.loan_type == "FINANCE" or lock_until_date <= loan.loan_start_date:
        return

    summary = calculate_loan_financial_summary(loan, as_of_date=lock_until_date)
    if summary.dynamic_accrued_interest <= ZERO:
        return

    latest_locked_end = (
        InterestAccrual.objects.filter(loan=loan, is_locked=True, is_adjustment=False)
        .order_by("-period_end")
        .values_list("period_end", flat=True)
        .first()
    )
    period_start = latest_locked_end or loan.loan_start_date
    if lock_until_date <= period_start:
        return

    InterestAccrual.objects.create(
        loan=loan,
        period_start=period_start,
        period_end=lock_until_date,
        principal_basis=summary.outstanding_principal,
        rate_applied=loan.interest_rate,
        accrued_amount=summary.dynamic_accrued_interest,
        is_adjustment=False,
        is_locked=True,
        notes=reason or "Historical interest locked prior to loan agreement update.",
        calculation_snapshot={
            "loan_type": loan.loan_type,
            "monthly_interest_amount": str(loan.monthly_interest_amount) if loan.monthly_interest_amount is not None else None,
            "rate": str(loan.interest_rate) if loan.interest_rate is not None else None,
        },
        created_by=user,
    )
