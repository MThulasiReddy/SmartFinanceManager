import datetime
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.cashbook.models import CashbookEntry
from apps.core.decimal_utils import HUNDRED, ZERO, round_money
from apps.interest.engine import (
    add_months,
    calculate_loan_financial_summary,
    compute_interest_based_period_breakdown,
    compute_simple_or_compound_interest,
    lock_historical_accrual_up_to,
    monthly_interest_for_principal,
)
from apps.transactions.models import FinancialTransaction
from apps.trust_score.services import recalculate_customer_trust_score
from .models import Loan, LoanAgreement, LoanRenewal, LoanScheduleItem


def _loan_terms_snapshot(loan: Loan) -> dict:
    return {
        "loan_code": loan.loan_code,
        "loan_type": loan.loan_type,
        "legacy_loan_type": loan.legacy_loan_type,
        "needs_classification_review": loan.needs_classification_review,
        "principal_amount": str(loan.principal_amount),
        "monthly_interest_amount": str(loan.monthly_interest_amount) if loan.monthly_interest_amount is not None else None,
        "total_repayment_amount": str(loan.total_repayment_amount) if loan.total_repayment_amount is not None else None,
        "interest_rate": str(loan.interest_rate) if loan.interest_rate is not None else None,
        "fixed_interest_amount": str(loan.fixed_interest_amount) if loan.fixed_interest_amount is not None else None,
        "loan_start_date": loan.loan_start_date.isoformat() if loan.loan_start_date else None,
        "due_date": loan.due_date.isoformat() if loan.due_date else None,
        "repayment_schedule": loan.repayment_schedule,
        "agreed_repayment_amount": str(loan.agreed_repayment_amount) if loan.agreed_repayment_amount is not None else None,
        "agreement_notes": loan.agreement_notes,
    }


def _step_due_date(base_date: datetime.date, schedule: str, step: int, custom_days: int | None = None) -> datetime.date:
    if schedule == Loan.RepaymentSchedule.DAILY:
        return base_date + datetime.timedelta(days=step)
    if schedule == Loan.RepaymentSchedule.WEEKLY:
        return base_date + datetime.timedelta(weeks=step)
    if schedule == Loan.RepaymentSchedule.BIWEEKLY:
        return base_date + datetime.timedelta(weeks=2 * step)
    if schedule == Loan.RepaymentSchedule.CUSTOM:
        return base_date + datetime.timedelta(days=(custom_days or 30) * step)
    return add_months(base_date, step)


def generate_loan_schedule(loan: Loan) -> list[LoanScheduleItem]:
    """
    Generate clean schedule items for Interest-Based, Finance, and legacy loans.
    Even when due_date is left optional, generates upcoming installment / monthly interest dates
    so every active loan appears on the Deadlines board.
    """
    if loan.schedule_items.exists() or loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
        return []

    dates = []
    schedule = loan.repayment_schedule or Loan.RepaymentSchedule.MONTHLY
    eff_schedule = Loan.RepaymentSchedule.MONTHLY if schedule == Loan.RepaymentSchedule.FLEXIBLE else schedule

    if loan.due_date and loan.repayment_schedule != Loan.RepaymentSchedule.FLEXIBLE:
        if loan.repayment_schedule == Loan.RepaymentSchedule.BULLET:
            dates = [loan.due_date]
        else:
            step = 1
            while step <= 180:
                d = _step_due_date(loan.loan_start_date, eff_schedule, step, loan.custom_period_days)
                if d > loan.due_date:
                    break
                dates.append(d)
                step += 1
            if not dates:
                dates = [loan.due_date]
    else:
        # Open-ended / no due_date provided: generate upcoming schedule cycles
        if loan.loan_type == Loan.LoanType.INTEREST_BASED:
            default_cycles = 12
        elif loan.loan_type == Loan.LoanType.FINANCE:
            tot_repay = round_money(loan.total_repayment_amount or loan.principal_amount, loan.rounding_mode)
            if loan.agreed_repayment_amount and loan.agreed_repayment_amount > ZERO:
                import math
                default_cycles = min(180, max(1, math.ceil(tot_repay / loan.agreed_repayment_amount)))
            elif eff_schedule == Loan.RepaymentSchedule.DAILY:
                default_cycles = 30
            elif eff_schedule == Loan.RepaymentSchedule.MONTHLY:
                default_cycles = 12
            else:
                default_cycles = 10
        else:
            default_cycles = 12

        for step in range(1, default_cycles + 1):
            dates.append(_step_due_date(loan.loan_start_date, eff_schedule, step, loan.custom_period_days))

    n = len(dates)
    items = []

    if loan.loan_type == Loan.LoanType.FINANCE:
        tot_repay = round_money(loan.total_repayment_amount or loan.principal_amount, loan.rounding_mode)
        agreed_int = max(ZERO, round_money(tot_repay - loan.principal_amount, loan.rounding_mode))
        per_p = round_money(loan.principal_amount / Decimal(n), loan.rounding_mode)
        per_i = round_money(agreed_int / Decimal(n), loan.rounding_mode)
        for idx, dt in enumerate(dates, start=1):
            exp_p = loan.principal_amount - (per_p * Decimal(n - 1)) if idx == n else per_p
            exp_i = agreed_int - (per_i * Decimal(n - 1)) if idx == n else per_i
            exp_tot = round_money(exp_p + exp_i, loan.rounding_mode)
            items.append(
                LoanScheduleItem(
                    loan=loan,
                    installment_number=idx,
                    due_date=dt,
                    expected_principal=max(ZERO, exp_p),
                    expected_interest=max(ZERO, exp_i),
                    expected_total=max(ZERO, exp_tot),
                )
            )
        return LoanScheduleItem.objects.bulk_create(items)

    if loan.loan_type == Loan.LoanType.INTEREST_BASED:
        has_fixed_maturity = bool(loan.due_date)
        prev_dt = loan.loan_start_date
        for idx, dt in enumerate(dates, start=1):
            exp_i, _ = compute_interest_based_period_breakdown(loan, prev_dt, dt)
            if exp_i == ZERO and prev_dt == loan.loan_start_date and not loan.payments.filter(status="CONFIRMED").exists():
                exp_i = round_money(loan.monthly_interest_amount or ZERO, loan.rounding_mode)
            exp_p = loan.principal_amount if (has_fixed_maturity and idx == n) else ZERO
            items.append(
                LoanScheduleItem(
                    loan=loan,
                    installment_number=idx,
                    due_date=dt,
                    expected_principal=exp_p,
                    expected_interest=exp_i,
                    expected_total=round_money(exp_p + exp_i, loan.rounding_mode),
                )
            )
            prev_dt = dt
        return LoanScheduleItem.objects.bulk_create(items)

    # Legacy fallback
    per_interest = compute_simple_or_compound_interest(
        principal=loan.principal_amount,
        rate_percent=loan.interest_rate,
        fixed_amount=loan.fixed_interest_amount,
        method=loan.interest_calculation_method,
        interest_period=loan.interest_period,
        day_count_convention=loan.day_count_convention,
        rounding_mode=loan.rounding_mode,
        start_date=loan.loan_start_date,
        end_date=dates[0],
        custom_period_days=loan.custom_period_days,
        compounding_enabled=False,
    )
    has_fixed_maturity = bool(loan.due_date)
    for idx, dt in enumerate(dates, start=1):
        exp_p = loan.principal_amount if (has_fixed_maturity and idx == n) else ZERO
        items.append(
            LoanScheduleItem(
                loan=loan,
                installment_number=idx,
                due_date=dt,
                expected_principal=exp_p,
                expected_interest=per_interest,
                expected_total=round_money(exp_p + per_interest, loan.rounding_mode),
            )
        )
    return LoanScheduleItem.objects.bulk_create(items)


def check_customer_exposure(customer, proposed_principal: Decimal = ZERO, user=None) -> dict:
    active_loans = list(customer.loans.filter(status__in=Loan.OPEN_STATUSES))
    current_outstanding = ZERO
    for ln in active_loans:
        summary = calculate_loan_financial_summary(ln)
        current_outstanding += summary.outstanding_principal

    projected_outstanding = round_money(current_outstanding + (proposed_principal or ZERO))
    high_threshold = getattr(user, "high_exposure_threshold", None) or settings.DEFAULT_HIGH_EXPOSURE_THRESHOLD
    max_loans_warn = getattr(user, "max_active_loans_warning", None) or settings.DEFAULT_MAX_ACTIVE_LOANS_WARNING

    warnings = []
    if len(active_loans) >= 1:
        warnings.append(
            f"Customer already has {len(active_loans)} active loan(s) with ₹{current_outstanding:,.2f} outstanding principal."
        )
    if len(active_loans) >= max_loans_warn:
        warnings.append(
            f"Active loan count ({len(active_loans)}) meets or exceeds alert threshold ({max_loans_warn})."
        )
    if projected_outstanding >= high_threshold:
        warnings.append(
            f"Projected total exposure (₹{projected_outstanding:,.2f}) meets or exceeds alert threshold (₹{high_threshold:,.2f})."
        )

    return {
        "customer_id": str(customer.id),
        "customer_code": customer.customer_code,
        "customer_name": customer.full_name,
        "active_loans_count": len(active_loans),
        "current_outstanding_principal": f"{current_outstanding:.2f}",
        "projected_outstanding_principal": f"{projected_outstanding:.2f}",
        "high_exposure_threshold": f"{Decimal(high_threshold):.2f}",
        "has_warning": len(warnings) > 0,
        "warnings": warnings,
    }


def create_loan(
    *,
    validated_data: dict,
    user=None,
    disbursement_mode: str = "CASH",
    record_in_cashbook: bool = True,
    request=None,
) -> Loan:
    data = dict(validated_data)
    duration_months = data.pop("duration_months", None)
    loan_type = data.get("loan_type", Loan.LoanType.INTEREST_BASED)
    principal = round_money(data["principal_amount"])

    # Normalize clean defaults for the two simplified loan types
    if loan_type == Loan.LoanType.INTEREST_BASED:
        monthly_int = data.get("monthly_interest_amount")
        if monthly_int is None and data.get("interest_rate") is not None:
            monthly_int = round_money(principal * (Decimal(data["interest_rate"]) / HUNDRED))
        data["monthly_interest_amount"] = round_money(monthly_int or ZERO)
        if data.get("interest_rate") is None and principal > ZERO and data["monthly_interest_amount"] > ZERO:
            data["interest_rate"] = ((data["monthly_interest_amount"] / principal) * HUNDRED).quantize(Decimal("0.0001"))
        if duration_months and not data.get("due_date") and data.get("loan_start_date"):
            data["due_date"] = add_months(data["loan_start_date"], int(duration_months))
        data["total_repayment_amount"] = None
        data["interest_calculation_method"] = Loan.InterestMethod.MONTHLY_PERCENTAGE
        data["interest_period"] = Loan.InterestPeriod.MONTHLY
        data["compounding_enabled"] = False
        data.setdefault("repayment_schedule", Loan.RepaymentSchedule.MONTHLY)

    elif loan_type == Loan.LoanType.FINANCE:
        tot_repay = data.get("total_repayment_amount")
        if tot_repay is None and data.get("fixed_interest_amount") is not None:
            tot_repay = round_money(principal + Decimal(data["fixed_interest_amount"]))
        tot_repay = round_money(tot_repay or principal)
        data["total_repayment_amount"] = tot_repay
        data["fixed_interest_amount"] = round_money(tot_repay - principal)
        data["monthly_interest_amount"] = None
        data["interest_rate"] = None
        data["interest_calculation_method"] = Loan.InterestMethod.FIXED_AMOUNT
        data["interest_period"] = Loan.InterestPeriod.TOTAL_TERM
        data["compounding_enabled"] = False
        data.setdefault("repayment_schedule", Loan.RepaymentSchedule.WEEKLY)

    if data.get("due_date") and not data.get("original_due_date"):
        data["original_due_date"] = data["due_date"]

    with transaction.atomic():
        loan = Loan.objects.create(created_by=user, **data)
        LoanAgreement.objects.create(
            loan=loan,
            version=1,
            terms_snapshot=_loan_terms_snapshot(loan),
            effective_from=loan.loan_start_date,
            change_reason="Initial loan agreement created.",
            changed_by=user,
        )
        generate_loan_schedule(loan)

        txn = FinancialTransaction.objects.create(
            customer=loan.customer,
            loan=loan,
            transaction_date=loan.loan_start_date,
            transaction_type=FinancialTransaction.TransactionType.LOAN_DISBURSEMENT,
            debit_amount=loan.principal_amount,
            credit_amount=ZERO,
            principal_delta=loan.principal_amount,
            payment_mode=disbursement_mode,
            description=f"Loan disbursed ({loan.loan_code}) - {loan.get_loan_type_display()}",
            created_by=user,
            is_imported=loan.is_imported,
        )

        if record_in_cashbook:
            CashbookEntry.objects.create(
                entry_date=loan.loan_start_date,
                entry_type=CashbookEntry.EntryType.LOAN_DISBURSEMENT,
                flow_direction=CashbookEntry.FlowDirection.OUTFLOW,
                amount=loan.principal_amount,
                payment_mode=disbursement_mode,
                customer=loan.customer,
                loan=loan,
                financial_transaction=txn,
                description=f"New loan given to {loan.customer.full_name} ({loan.loan_code})",
                is_system_generated=True,
                created_by=user,
            )

        recalculate_customer_trust_score(customer=loan.customer, changed_by=user)

        log_audit_event(
            actor=user,
            action=AuditLog.Action.CREATE,
            entity_type="Loan",
            entity_id=str(loan.id),
            description=f"Created {loan.get_loan_type_display()} {loan.loan_code} for {loan.customer.customer_code} (₹{loan.principal_amount}).",
            after_state=_loan_terms_snapshot(loan),
            request=request,
        )
        return loan


def update_loan_terms(*, loan: Loan, validated_data: dict, change_reason: str = "", user=None, request=None) -> Loan:
    today = timezone.localdate()
    effective_reason = (change_reason or "").strip() or "Modified by superuser."
    with transaction.atomic():
        before_state = _loan_terms_snapshot(loan)
        before_status = loan.status
        before_principal = loan.principal_amount
        before_start = loan.loan_start_date
        before_due = loan.due_date
        before_schedule = loan.repayment_schedule
        before_customer = loan.customer

        has_principal_or_start_edit = any(
            k in validated_data for k in ("principal_amount", "loan_start_date", "customer", "status")
        )
        if not has_principal_or_start_edit:
            lock_historical_accrual_up_to(
                loan,
                lock_until_date=today,
                user=user,
                reason=f"Locked prior to loan edit: {effective_reason}",
            )

        explicit_status = validated_data.get("status")
        for field, value in validated_data.items():
            setattr(loan, field, value)

        if loan.loan_type == Loan.LoanType.INTEREST_BASED:
            if (
                ("interest_rate" in validated_data or "principal_amount" in validated_data)
                and "monthly_interest_amount" not in validated_data
                and loan.interest_rate is not None
            ):
                loan.monthly_interest_amount = round_money(loan.principal_amount * (loan.interest_rate / HUNDRED))
            elif "monthly_interest_amount" in validated_data and loan.monthly_interest_amount is not None and loan.principal_amount > ZERO:
                loan.interest_rate = ((loan.monthly_interest_amount / loan.principal_amount) * HUNDRED).quantize(Decimal("0.0001"))

        if loan.loan_type == Loan.LoanType.FINANCE:
            if "fixed_interest_amount" in validated_data and "total_repayment_amount" not in validated_data and loan.fixed_interest_amount is not None:
                loan.total_repayment_amount = round_money(loan.principal_amount + loan.fixed_interest_amount)
            elif loan.total_repayment_amount is not None and (
                "total_repayment_amount" in validated_data or "principal_amount" in validated_data
            ):
                loan.fixed_interest_amount = round_money(loan.total_repayment_amount - loan.principal_amount)

        if explicit_status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
            loan.closed_at = loan.closed_at or today
        elif explicit_status:
            loan.closed_at = None

        loan.full_clean()
        loan.save()

        # Keep linked disbursement transaction, cashbook entry, and customer links consistent when superuser edits core loan fields
        if loan.principal_amount != before_principal or loan.loan_start_date != before_start:
            FinancialTransaction.objects.filter(
                loan=loan,
                transaction_type=FinancialTransaction.TransactionType.LOAN_DISBURSEMENT,
            ).update(
                debit_amount=loan.principal_amount,
                principal_delta=loan.principal_amount,
                transaction_date=loan.loan_start_date,
            )
            CashbookEntry.objects.filter(
                loan=loan,
                entry_type=CashbookEntry.EntryType.LOAN_DISBURSEMENT,
            ).update(
                amount=loan.principal_amount,
                entry_date=loan.loan_start_date,
            )

        if loan.customer_id != before_customer.id:
            from apps.payments.models import Payment

            Payment.objects.filter(loan=loan).update(customer=loan.customer)
            FinancialTransaction.objects.filter(loan=loan).update(customer=loan.customer)
            CashbookEntry.objects.filter(loan=loan).update(customer=loan.customer)
            recalculate_customer_trust_score(before_customer, reason=f"Loan {loan.loan_code} moved to another customer.", changed_by=user)

        latest_version = loan.agreement_versions.order_by("-version").values_list("version", flat=True).first() or 0
        LoanAgreement.objects.create(
            loan=loan,
            version=latest_version + 1,
            terms_snapshot=_loan_terms_snapshot(loan),
            effective_from=today,
            change_reason=effective_reason,
            changed_by=user,
        )

        log_audit_event(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type="Loan",
            entity_id=str(loan.id),
            description=f"Updated loan {loan.loan_code} terms: {effective_reason}",
            before_state={**before_state, "status": before_status},
            after_state={**_loan_terms_snapshot(loan), "status": loan.status},
            request=request,
        )
        from apps.payments.models import Payment
        from apps.payments.services import _reallocate_schedule_items_for_loan

        if (
            (loan.loan_start_date != before_start or loan.due_date != before_due or loan.repayment_schedule != before_schedule)
            and not loan.payments.filter(status=Payment.Status.CONFIRMED).exists()
        ):
            loan.schedule_items.all().delete()
            generate_loan_schedule(loan)
        else:
            _reallocate_schedule_items_for_loan(loan)

        if loan.customer_id != before_customer.id or loan.principal_amount != before_principal:
            recalculate_customer_trust_score(loan.customer, reason=f"Loan {loan.loan_code} modified.", changed_by=user)

        if explicit_status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
            return loan
        if not explicit_status and before_status in (Loan.Status.CLOSED, Loan.Status.CANCELLED) and loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
            return loan
        refreshed = refresh_loan_status(loan)
        if explicit_status == Loan.Status.MATURED and refreshed.status not in (Loan.Status.CLOSED, Loan.Status.MATURED):
            refreshed.status = Loan.Status.MATURED
            refreshed.save(update_fields=["status", "updated_at"])
        return refreshed


def classify_legacy_loan(
    *,
    loan: Loan,
    target_type: str,
    monthly_interest_amount: Decimal | None = None,
    total_repayment_amount: Decimal | None = None,
    repayment_schedule: str | None = None,
    custom_period_days: int | None = None,
    reason: str = "",
    user=None,
    request=None,
) -> Loan:
    """Explicitly classify a flagged legacy loan into INTEREST_BASED or FINANCE with full audit trail."""
    if target_type not in (Loan.LoanType.INTEREST_BASED, Loan.LoanType.FINANCE):
        raise ValidationError({"loan_type": "Target loan type must be INTEREST_BASED or FINANCE."})

    with transaction.atomic():
        before_state = _loan_terms_snapshot(loan)
        if not loan.legacy_loan_type:
            loan.legacy_loan_type = loan.loan_type

        if target_type == Loan.LoanType.INTEREST_BASED:
            if monthly_interest_amount is None or monthly_interest_amount < ZERO:
                raise ValidationError({"monthly_interest_amount": "Provide the agreed monthly interest amount (₹)."})
            loan.loan_type = Loan.LoanType.INTEREST_BASED
            loan.monthly_interest_amount = round_money(monthly_interest_amount)
            loan.total_repayment_amount = None
            loan.interest_calculation_method = Loan.InterestMethod.MONTHLY_PERCENTAGE
            loan.interest_period = Loan.InterestPeriod.MONTHLY
            loan.repayment_schedule = repayment_schedule or Loan.RepaymentSchedule.MONTHLY
            loan.compounding_enabled = False
            if loan.principal_amount > ZERO:
                loan.interest_rate = ((loan.monthly_interest_amount / loan.principal_amount) * HUNDRED).quantize(Decimal("0.0001"))
        else:
            if total_repayment_amount is None or total_repayment_amount < loan.principal_amount:
                raise ValidationError(
                    {"total_repayment_amount": "Total repayment amount must be at least the principal amount."}
                )
            loan.loan_type = Loan.LoanType.FINANCE
            loan.total_repayment_amount = round_money(total_repayment_amount)
            loan.fixed_interest_amount = round_money(loan.total_repayment_amount - loan.principal_amount)
            loan.monthly_interest_amount = None
            loan.interest_rate = None
            loan.interest_calculation_method = Loan.InterestMethod.FIXED_AMOUNT
            loan.interest_period = Loan.InterestPeriod.TOTAL_TERM
            loan.repayment_schedule = repayment_schedule or loan.repayment_schedule or Loan.RepaymentSchedule.WEEKLY
            if custom_period_days:
                loan.custom_period_days = custom_period_days
            loan.compounding_enabled = False

        loan.needs_classification_review = False
        loan.classification_review_note = ""
        loan.full_clean()
        loan.save()

        latest_version = loan.agreement_versions.order_by("-version").values_list("version", flat=True).first() or 0
        LoanAgreement.objects.create(
            loan=loan,
            version=latest_version + 1,
            terms_snapshot=_loan_terms_snapshot(loan),
            effective_from=timezone.localdate(),
            change_reason=reason or f"Legacy loan classified as {loan.get_loan_type_display()}.",
            changed_by=user,
        )

        log_audit_event(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type="Loan",
            entity_id=str(loan.id),
            description=f"Classified legacy loan {loan.loan_code} as {loan.get_loan_type_display()}.",
            before_state=before_state,
            after_state=_loan_terms_snapshot(loan),
            request=request,
        )
        return refresh_loan_status(loan)


def refresh_loan_status(loan: Loan, as_of_date: datetime.date | None = None) -> Loan:
    if loan.status == Loan.Status.CANCELLED:
        return loan

    today = as_of_date or timezone.localdate()
    summary = calculate_loan_financial_summary(loan, as_of_date=today)

    for item in loan.schedule_items.exclude(
        status__in=[
            LoanScheduleItem.Status.PAID,
            LoanScheduleItem.Status.WAIVED,
            LoanScheduleItem.Status.SKIPPED,
        ]
    ):
        if item.due_date < today and item.status != LoanScheduleItem.Status.OVERDUE:
            if item.paid_amount == ZERO or (loan.loan_type == Loan.LoanType.INTEREST_BASED and item.paid_amount < item.expected_interest):
                item.status = LoanScheduleItem.Status.OVERDUE
                item.save(update_fields=["status", "updated_at"])

    if loan.loan_type == Loan.LoanType.FINANCE:
        is_completed = summary.remaining_payable <= ZERO
    else:
        is_completed = summary.outstanding_principal <= ZERO and summary.outstanding_interest <= ZERO

    if is_completed:
        if loan.status != Loan.Status.CLOSED:
            loan.status = Loan.Status.CLOSED
            loan.closed_at = today
            loan.save(update_fields=["status", "closed_at", "updated_at"])
        return loan

    if loan.status == Loan.Status.CLOSED and not is_completed:
        loan.closed_at = None

    if loan.loan_type == Loan.LoanType.INTEREST_BASED:
        # Overdue only when past-due interest installment remains unpaid (not merely final maturity principal)
        past_non_skipped = loan.schedule_items.filter(due_date__lt=today).exclude(
            status__in=[LoanScheduleItem.Status.PAID, LoanScheduleItem.Status.WAIVED, LoanScheduleItem.Status.SKIPPED]
        )
        has_overdue_interest = any(it.paid_amount < it.expected_interest for it in past_non_skipped)
        if not loan.schedule_items.exists() and loan.due_date and loan.due_date < today and summary.outstanding_interest > ZERO:
            has_overdue_interest = True

        principal_repaid_active_term = summary.principal_repaid
        if loan.is_renewed and loan.last_renewed_at:
            from apps.payments.models import Payment
            from django.db.models import Sum

            principal_repaid_active_term = (
                loan.payments.filter(
                    status=Payment.Status.CONFIRMED,
                    payment_date__gte=loan.last_renewed_at,
                    principal_component__gt=ZERO,
                ).aggregate(t=Sum("principal_component"))["t"]
                or ZERO
            )

        if has_overdue_interest:
            new_status = Loan.Status.OVERDUE
        elif loan.due_date and loan.due_date <= today and summary.outstanding_principal > ZERO:
            new_status = Loan.Status.MATURED
        elif loan.due_date and 0 < (loan.due_date - today).days <= 30 and summary.outstanding_principal > ZERO:
            new_status = Loan.Status.DUE_SOON
        elif principal_repaid_active_term > ZERO:
            new_status = Loan.Status.PARTIALLY_REPAID
        else:
            new_status = Loan.Status.ACTIVE
    else:
        has_overdue_schedule = loan.schedule_items.filter(
            due_date__lt=today,
            status__in=[LoanScheduleItem.Status.PENDING, LoanScheduleItem.Status.PARTIAL, LoanScheduleItem.Status.OVERDUE],
        ).exists()
        is_loan_overdue = bool(loan.due_date and loan.due_date < today) or has_overdue_schedule

        if is_loan_overdue:
            new_status = Loan.Status.OVERDUE
        elif (
            (loan.loan_type == Loan.LoanType.FINANCE and summary.total_collected > ZERO)
            or (loan.loan_type != Loan.LoanType.FINANCE and summary.principal_repaid > ZERO)
        ):
            new_status = Loan.Status.PARTIALLY_REPAID
        else:
            new_status = Loan.Status.ACTIVE

    if loan.status != new_status or loan.closed_at is not None:
        loan.status = new_status
        loan.save(update_fields=["status", "closed_at", "updated_at"])
    return loan


def mark_loan_matured(*, loan: Loan, reason: str = "", user=None, request=None) -> Loan:
    if loan.loan_type != Loan.LoanType.INTEREST_BASED:
        raise ValidationError({"loan_type": "Only Interest-Based Loans can be marked as Matured."})
    if loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
        raise ValidationError({"status": "Closed or cancelled loans cannot be marked matured."})

    with transaction.atomic():
        locked_loan = Loan.objects.select_for_update().get(pk=loan.pk)
        summary = calculate_loan_financial_summary(locked_loan)
        if summary.outstanding_principal <= ZERO and summary.outstanding_interest <= ZERO:
            return refresh_loan_status(locked_loan)
        before_status = locked_loan.status
        locked_loan.status = Loan.Status.MATURED
        locked_loan.save(update_fields=["status", "updated_at"])
        log_audit_event(
            actor=user,
            action=AuditLog.Action.STATUS_CHANGE,
            entity_type="Loan",
            entity_id=str(locked_loan.id),
            description=reason or f"Marked {locked_loan.loan_code} as Matured awaiting renewal or settlement.",
            before_state={"status": before_status},
            after_state={"status": Loan.Status.MATURED},
            request=request,
        )
        return locked_loan


def renew_interest_based_loan(
    *,
    loan: Loan,
    renewal_date: datetime.date,
    extension_months: int | None = None,
    new_maturity_date: datetime.date | None = None,
    new_interest_rate: Decimal | None = None,
    pending_interest_handling: str = "CARRY_FORWARD",
    notes: str = "",
    idempotency_key: str | None = None,
    user=None,
    request=None,
) -> tuple[Loan, LoanRenewal, bool]:
    """
    Atomically renew/extend an Interest-Based Loan under the exact same Loan ID & history:
    - Carries forward ONLY remaining outstanding principal (never capitalizes unpaid/collected interest).
    - Retains original rate by default unless lender explicitly specifies a new rate.
    - Locks historical interest prior to renewal_date if rate changes, leaving past receipts untouched.
    - Stores immutable LoanRenewal + LoanAgreement version + extended LoanScheduleItems.
    """
    if loan.loan_type != Loan.LoanType.INTEREST_BASED:
        raise ValidationError({"loan_type": "Only Interest-Based Loans support renewal and extension."})
    if loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
        raise ValidationError({"loan": "Closed or cancelled loans cannot be renewed."})

    if idempotency_key:
        existing = LoanRenewal.objects.filter(idempotency_key=idempotency_key, loan=loan).first()
        if existing:
            return loan, existing, False

    from apps.payments.services import _reallocate_schedule_items_for_loan

    with transaction.atomic():
        locked_loan = Loan.objects.select_for_update().get(pk=loan.pk)
        if locked_loan.status in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
            raise ValidationError({"loan": "Closed or cancelled loans cannot be renewed."})

        if idempotency_key:
            existing = LoanRenewal.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                return locked_loan, existing, False

        summary = calculate_loan_financial_summary(locked_loan, as_of_date=renewal_date)
        outstanding_principal = summary.outstanding_principal
        if outstanding_principal <= ZERO:
            raise ValidationError(
                {"principal": "Outstanding principal is ₹0.00. Collect pending interest and close the loan instead."}
            )

        target_maturity = new_maturity_date
        if not target_maturity and extension_months:
            target_maturity = add_months(renewal_date, extension_months)
        if not target_maturity or target_maturity <= renewal_date:
            raise ValidationError({"new_maturity_date": "New maturity date must be after the renewal date."})

        ext_days = (target_maturity - renewal_date).days
        duration_label = (
            f"{extension_months} month{'s' if extension_months != 1 else ''}"
            if extension_months
            else f"Custom ({ext_days} days)"
        )

        prev_rate = locked_loan.interest_rate
        if prev_rate is None and locked_loan.principal_amount > ZERO and locked_loan.monthly_interest_amount:
            prev_rate = ((locked_loan.monthly_interest_amount / locked_loan.principal_amount) * HUNDRED).quantize(
                Decimal("0.0001")
            )
        eff_new_rate = new_interest_rate if new_interest_rate is not None else prev_rate
        if eff_new_rate is not None and eff_new_rate < ZERO:
            raise ValidationError({"new_interest_rate": "Interest rate cannot be negative."})

        prev_monthly = summary.monthly_interest_amount
        before_state = _loan_terms_snapshot(locked_loan)

        rate_changed = (
            eff_new_rate is not None
            and (prev_rate is None or eff_new_rate.quantize(Decimal("0.0001")) != prev_rate.quantize(Decimal("0.0001")))
        )
        if rate_changed:
            lock_historical_accrual_up_to(
                locked_loan,
                lock_until_date=renewal_date,
                user=user,
                reason=f"Historical interest locked before Renewal #{locked_loan.renewal_count + 1} rate update.",
            )

        prev_maturity = locked_loan.due_date
        if locked_loan.original_due_date is None and prev_maturity is not None:
            locked_loan.original_due_date = prev_maturity

        locked_loan.interest_rate = eff_new_rate
        if eff_new_rate is not None:
            locked_loan.monthly_interest_amount = round_money(
                locked_loan.principal_amount * (eff_new_rate / HUNDRED), locked_loan.rounding_mode
            )
        new_monthly = monthly_interest_for_principal(locked_loan, outstanding_principal)

        next_num = (locked_loan.renewals.order_by("-renewal_number").values_list("renewal_number", flat=True).first() or 0) + 1
        locked_loan.due_date = target_maturity
        locked_loan.is_renewed = True
        locked_loan.renewal_count = next_num
        locked_loan.last_renewed_at = renewal_date
        locked_loan.status = Loan.Status.ACTIVE
        locked_loan.full_clean()
        locked_loan.save()

        latest_version = locked_loan.agreement_versions.order_by("-version").values_list("version", flat=True).first() or 0
        agreement = LoanAgreement.objects.create(
            loan=locked_loan,
            version=latest_version + 1,
            terms_snapshot={
                **_loan_terms_snapshot(locked_loan),
                "renewal_number": next_num,
                "principal_carried_forward": f"{outstanding_principal:.2f}",
                "effective_monthly_interest": f"{new_monthly:.2f}",
                "extension_duration": duration_label,
                "pending_interest_at_renewal": f"{summary.outstanding_interest:.2f}",
                "pending_interest_handling": pending_interest_handling,
            },
            effective_from=renewal_date,
            change_reason=(f"Renewal #{next_num} ({duration_label}): {notes}").strip().rstrip(":"),
            changed_by=user,
        )

        renewal_obj = LoanRenewal.objects.create(
            loan=locked_loan,
            renewal_number=next_num,
            agreement_version=agreement,
            idempotency_key=idempotency_key or None,
            renewal_date=renewal_date,
            previous_maturity_date=prev_maturity,
            new_maturity_date=target_maturity,
            extension_months=extension_months,
            extension_days=ext_days,
            extension_duration_label=duration_label,
            principal_outstanding_at_renewal=outstanding_principal,
            pending_interest_at_renewal=summary.outstanding_interest,
            pending_interest_handling=pending_interest_handling,
            previous_interest_rate=prev_rate,
            new_interest_rate=eff_new_rate,
            previous_monthly_interest_amount=prev_monthly,
            new_monthly_interest_amount=new_monthly,
            notes=notes,
            created_by=user,
        )

        # Carry forward maturity principal expectation from older items onto the renewed final schedule item
        locked_loan.schedule_items.filter(expected_principal__gt=ZERO).update(expected_principal=ZERO)
        # Drop untouched un-targeted unpaid future placeholders after renewal_date so extension builds cleanly
        for stale in locked_loan.schedule_items.filter(due_date__gt=renewal_date, paid_amount=ZERO, is_skipped=False):
            if not stale.targeted_payments.exists():
                stale.delete()

        # Generate new schedule dates from renewal_date to target_maturity
        existing_max_due = (
            locked_loan.schedule_items.order_by("-due_date").values_list("due_date", flat=True).first()
        )
        schedule_dates = []
        if extension_months:
            for step in range(1, extension_months + 1):
                d = add_months(renewal_date, step)
                if d > target_maturity:
                    break
                if existing_max_due and d <= existing_max_due:
                    continue
                schedule_dates.append(d)
            if not schedule_dates or schedule_dates[-1] != target_maturity:
                if not existing_max_due or target_maturity > existing_max_due:
                    schedule_dates.append(target_maturity)
        else:
            step = 1
            while step <= 180:
                d = add_months(renewal_date, step)
                if d > target_maturity:
                    break
                if not existing_max_due or d > existing_max_due:
                    schedule_dates.append(d)
                step += 1
            if not schedule_dates or schedule_dates[-1] != target_maturity:
                if not existing_max_due or target_maturity > existing_max_due:
                    schedule_dates.append(target_maturity)

        next_inst_num = (
            locked_loan.schedule_items.aggregate(m=Max("installment_number"))["m"] or 0
        ) + 1
        new_items = []
        prev_period_dt = max(renewal_date, existing_max_due) if (existing_max_due and existing_max_due > renewal_date) else renewal_date
        for idx, dt in enumerate(schedule_dates):
            exp_p = locked_loan.principal_amount if idx == len(schedule_dates) - 1 else ZERO
            new_items.append(
                LoanScheduleItem(
                    loan=locked_loan,
                    renewal=renewal_obj,
                    installment_number=next_inst_num + idx,
                    period_start_date=prev_period_dt,
                    due_date=dt,
                    expected_principal=exp_p,
                    expected_interest=new_monthly,
                    expected_total=round_money(exp_p + new_monthly, locked_loan.rounding_mode),
                )
            )
            prev_period_dt = dt
        if new_items:
            LoanScheduleItem.objects.bulk_create(new_items)

        _reallocate_schedule_items_for_loan(locked_loan)
        refresh_loan_status(locked_loan, as_of_date=renewal_date)
        recalculate_customer_trust_score(
            locked_loan.customer,
            reason=f"Loan {locked_loan.loan_code} renewed (#{next_num}) until {target_maturity.isoformat()}.",
            changed_by=user,
        )

        log_audit_event(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type="Loan",
            entity_id=str(locked_loan.id),
            description=(
                f"Renewed {locked_loan.loan_code} (Renewal #{next_num}, +{duration_label} until {target_maturity.isoformat()}) "
                f"carrying forward ₹{outstanding_principal} principal at ₹{new_monthly}/mo."
            ),
            before_state=before_state,
            after_state=_loan_terms_snapshot(locked_loan),
            request=request,
        )
        loan.refresh_from_db()
        return locked_loan, renewal_obj, True


def build_loan_agreement_timeline(loan: Loan, as_of_date: datetime.date | None = None) -> list[dict]:
    """Return structured agreement history rows (Original agreement + Renewal #1, #2, ...) with computed statuses."""
    today = as_of_date or timezone.localdate()
    summary = calculate_loan_financial_summary(loan, as_of_date=today)
    renewals = list(loan.renewals.order_by("renewal_number"))

    orig_end = renewals[0].previous_maturity_date if renewals and renewals[0].previous_maturity_date else (loan.original_due_date or loan.due_date)
    if orig_end and orig_end > loan.loan_start_date:
        m_diff = (orig_end.year - loan.loan_start_date.year) * 12 + (orig_end.month - loan.loan_start_date.month)
        if add_months(loan.loan_start_date, m_diff) == orig_end:
            orig_duration = f"{m_diff} month{'s' if m_diff != 1 else ''}"
        else:
            orig_duration = f"{(orig_end - loan.loan_start_date).days} days"
    else:
        orig_duration = "Open / Flexible"

    if renewals:
        orig_status = "Expired"
    elif loan.status == Loan.Status.CLOSED:
        orig_status = "Closed"
    elif loan.status == Loan.Status.CANCELLED:
        orig_status = "Cancelled"
    elif loan.status == Loan.Status.MATURED:
        orig_status = "Matured"
    elif loan.status == Loan.Status.DUE_SOON:
        orig_status = "Due Soon"
    else:
        orig_status = "Active"

    # Extract original monthly interest from agreement v1 if saved, else financial summary original monthly
    v1 = loan.agreement_versions.filter(version=1).first()
    orig_monthly = summary.original_monthly_interest_amount
    orig_rate = loan.interest_rate
    if v1 and isinstance(v1.terms_snapshot, dict):
        if v1.terms_snapshot.get("monthly_interest_amount"):
            orig_monthly = round_money(Decimal(v1.terms_snapshot["monthly_interest_amount"]), loan.rounding_mode)
        if v1.terms_snapshot.get("interest_rate"):
            orig_rate = Decimal(v1.terms_snapshot["interest_rate"])

    timeline = [
        {
            "agreement": "Original Agreement",
            "period": f"{loan.loan_start_date.isoformat()} → {orig_end.isoformat() if orig_end else 'Open'}",
            "duration": orig_duration,
            "principal": f"{summary.original_principal:.2f}",
            "interest_rate": str(orig_rate) if orig_rate is not None else None,
            "monthly_interest": f"{orig_monthly:.2f}",
            "status": orig_status,
        }
    ]

    for idx, r in enumerate(renewals):
        is_latest = idx == len(renewals) - 1
        if not is_latest:
            st = "Expired"
        elif loan.status == Loan.Status.CLOSED:
            st = "Closed"
        elif loan.status == Loan.Status.CANCELLED:
            st = "Cancelled"
        elif loan.status == Loan.Status.MATURED:
            st = "Matured"
        elif loan.status == Loan.Status.DUE_SOON:
            st = "Due Soon"
        else:
            st = "Active"

        timeline.append(
            {
                "agreement": f"Renewal #{r.renewal_number}",
                "period": f"{r.renewal_date.isoformat()} → {r.new_maturity_date.isoformat()}",
                "duration": r.extension_duration_label or f"{r.extension_months or ''} months".strip(),
                "principal": f"{r.principal_outstanding_at_renewal:.2f}",
                "interest_rate": str(r.new_interest_rate) if r.new_interest_rate is not None else None,
                "monthly_interest": f"{(summary.monthly_interest_amount if is_latest else r.new_monthly_interest_amount):.2f}",
                "status": st,
            }
        )
    return timeline


def delete_loan(*, loan: Loan, user=None, request=None) -> dict:
    """
    Permanently delete a loan and all dependent ledger, cashbook, payment, and schedule records.
    Intended strictly for superusers.
    """
    from django.db.models import Q
    from apps.imports.models import ImportRow
    from apps.payments.models import Payment, PaymentAllocation, Receipt
    from apps.reminders.models import ReminderHistory

    with transaction.atomic():
        locked_loan = Loan.objects.select_for_update().select_related("customer").get(pk=loan.pk)
        customer = locked_loan.customer
        loan_id = str(locked_loan.id)
        loan_code = locked_loan.loan_code
        principal_amount = str(locked_loan.principal_amount)

        payment_ids = list(Payment.objects.filter(loan=locked_loan).values_list("id", flat=True))
        txn_ids = list(
            FinancialTransaction.objects.filter(
                Q(loan=locked_loan) | Q(payment_id__in=payment_ids)
            ).values_list("id", flat=True)
        )
        cb_ids = list(
            CashbookEntry.objects.filter(
                Q(loan=locked_loan) | Q(payment_id__in=payment_ids) | Q(financial_transaction_id__in=txn_ids)
            ).values_list("id", flat=True)
        )

        ImportRow.objects.filter(
            Q(created_loan=locked_loan)
            | Q(created_payment_id__in=payment_ids)
            | Q(created_transaction_id__in=txn_ids)
        ).update(
            created_loan=None,
            created_payment=None,
            created_transaction=None,
        )
        ReminderHistory.objects.filter(loan=locked_loan).update(loan=None)

        if cb_ids:
            CashbookEntry.objects.filter(reversed_by_entry_id__in=cb_ids).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(id__in=cb_ids).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(id__in=cb_ids).delete()

        if txn_ids:
            FinancialTransaction.objects.filter(reverses_transaction_id__in=txn_ids).update(reverses_transaction=None)
            FinancialTransaction.objects.filter(id__in=txn_ids).update(reverses_transaction=None)
            FinancialTransaction.objects.filter(id__in=txn_ids).delete()

        if payment_ids:
            Receipt.objects.filter(payment_id__in=payment_ids).delete()
            PaymentAllocation.objects.filter(Q(loan=locked_loan) | Q(payment_id__in=payment_ids)).delete()
            Payment.objects.filter(parent_payment_id__in=payment_ids).update(parent_payment=None)
            Payment.objects.filter(id__in=payment_ids).update(parent_payment=None)
            Payment.objects.filter(id__in=payment_ids).delete()
        else:
            PaymentAllocation.objects.filter(loan=locked_loan).delete()

        locked_loan.delete()

        recalculate_customer_trust_score(
            customer,
            reason=f"Trust score recalculated after deletion of loan {loan_code}.",
            changed_by=user,
        )
        log_audit_event(
            actor=user,
            action=AuditLog.Action.DELETE,
            entity_type="Loan",
            entity_id=loan_id,
            description=(
                f"Superuser deleted loan {loan_code} (₹{principal_amount}) with "
                f"{len(payment_ids)} payment(s), {len(txn_ids)} transaction(s), {len(cb_ids)} cashbook entry(ies)."
            ),
            before_state={
                "loan_code": loan_code,
                "customer_id": str(customer.id),
                "principal_amount": principal_amount,
            },
            request=request,
        )
        return {
            "loan_id": loan_id,
            "loan_code": loan_code,
            "deleted_payments": len(payment_ids),
            "deleted_transactions": len(txn_ids),
            "deleted_cashbook_entries": len(cb_ids),
        }
