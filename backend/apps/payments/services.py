import datetime
from decimal import Decimal
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit_logs.models import AuditLog
from apps.audit_logs.services import log_audit_event
from apps.cashbook.models import CashbookEntry
from apps.core.decimal_utils import ZERO, round_money
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan, LoanScheduleItem
from apps.loans.services import refresh_loan_status
from apps.transactions.models import FinancialTransaction
from apps.trust_score.models import TrustScoreHistory
from apps.trust_score.services import recalculate_customer_trust_score
from .models import Payment, PaymentAllocation, Receipt


def _reallocate_schedule_items_for_loan(loan: Loan) -> None:
    from apps.interest.engine import compute_interest_based_period_breakdown
    from apps.interest.models import InterestAccrual

    today = timezone.localdate()

    if loan.loan_type == Loan.LoanType.INTEREST_BASED:
        if loan.status == Loan.Status.CANCELLED:
            return
        items = list(loan.schedule_items.order_by("due_date", "installment_number"))
        if not items:
            return

        latest_locked_end = (
            InterestAccrual.objects.filter(loan=loan, is_locked=True, is_adjustment=False)
            .order_by("-period_end")
            .values_list("period_end", flat=True)
            .first()
        )

        prev_due = loan.loan_start_date
        for item in items:
            if latest_locked_end and item.due_date <= latest_locked_end:
                prev_due = item.due_date
                continue
            period_start = item.period_start_date or prev_due
            item_anchor = period_start if item.period_start_date else (latest_locked_end or loan.loan_start_date)
            if latest_locked_end and period_start < latest_locked_end < item.due_date:
                post_int, _ = compute_interest_based_period_breakdown(
                    loan, latest_locked_end, item.due_date, cycle_anchor=latest_locked_end
                )
                pre_days = max(0, (latest_locked_end - period_start).days)
                tot_days = max(1, (item.due_date - period_start).days)
                pre_int = round_money((item.expected_interest * Decimal(pre_days)) / Decimal(tot_days), loan.rounding_mode)
                new_int = round_money(pre_int + post_int, loan.rounding_mode)
            else:
                new_int, _ = compute_interest_based_period_breakdown(
                    loan, period_start, item.due_date, cycle_anchor=item_anchor
                )

            item.expected_interest = new_int
            item.expected_total = round_money(item.expected_principal + item.expected_interest, loan.rounding_mode)
            prev_due = item.due_date

        confirmed = list(
            loan.payments.filter(status=Payment.Status.CONFIRMED)
            .prefetch_related("target_schedule_items")
            .order_by("payment_date", "created_at")
        )
        rem_int = {item.id: item.expected_interest for item in items}
        paid_int = {item.id: ZERO for item in items}
        last_int_date = {item.id: None for item in items}
        prin_events = [(p.payment_date, p.principal_component) for p in confirmed if p.principal_component > ZERO]
        untargeted_int_events = []

        # Pass 1: Allocate interest payments explicitly targeted to specific month(s)
        for p in confirmed:
            if p.interest_component <= ZERO:
                continue
            targeted = sorted(
                [t for t in p.target_schedule_items.all() if t.loan_id == loan.id],
                key=lambda x: (x.due_date, x.installment_number),
            )
            if not targeted:
                untargeted_int_events.append((p.payment_date, p.interest_component))
                continue
            rem = p.interest_component
            for target in targeted:
                if rem <= ZERO:
                    break
                need = rem_int.get(target.id, ZERO)
                if need <= ZERO:
                    continue
                take = min(rem, need)
                rem_int[target.id] -= take
                paid_int[target.id] += take
                last_int_date[target.id] = p.payment_date
                rem -= take
            if rem > ZERO:
                untargeted_int_events.append((p.payment_date, rem))

        # Pass 2: Allocate untargeted FIFO interest payments first to non-skipped months, then skipped months
        for item_group in (
            [it for it in items if not it.is_skipped],
            [it for it in items if it.is_skipped],
        ):
            idx = 0
            if not untargeted_int_events:
                break
            new_untargeted = []
            ev_idx = 0
            ev_rem = untargeted_int_events[0][1]
            while ev_idx < len(untargeted_int_events) and idx < len(item_group):
                ev_date, _ = untargeted_int_events[ev_idx]
                it = item_group[idx]
                need = rem_int.get(it.id, ZERO)
                if need <= ZERO:
                    idx += 1
                    continue
                take = min(need, ev_rem)
                rem_int[it.id] -= take
                paid_int[it.id] += take
                last_int_date[it.id] = ev_date
                ev_rem -= take
                if ev_rem <= ZERO:
                    ev_idx += 1
                    ev_rem = untargeted_int_events[ev_idx][1] if ev_idx < len(untargeted_int_events) else ZERO
                if rem_int[it.id] <= ZERO:
                    idx += 1
            if ev_idx < len(untargeted_int_events):
                if ev_rem > ZERO:
                    new_untargeted.append((untargeted_int_events[ev_idx][0], ev_rem))
                for rest in untargeted_int_events[ev_idx + 1 :]:
                    new_untargeted.append(rest)
            untargeted_int_events = new_untargeted

        prin_idx = 0
        prin_rem = prin_events[0][1] if prin_events else ZERO

        for item in items:
            if item.expected_total <= ZERO:
                item.paid_amount = ZERO
                item.settled_at = None
                item.status = LoanScheduleItem.Status.WAIVED
                item.save(
                    update_fields=[
                        "expected_interest",
                        "expected_total",
                        "paid_amount",
                        "status",
                        "settled_at",
                        "updated_at",
                    ]
                )
                continue

            paid_prin = ZERO
            last_prin_date = None
            need_prin = item.expected_principal
            while need_prin > ZERO and prin_idx < len(prin_events):
                ev_date, _ = prin_events[prin_idx]
                take = min(need_prin, prin_rem)
                paid_prin += take
                need_prin -= take
                prin_rem -= take
                last_prin_date = ev_date
                if prin_rem <= ZERO:
                    prin_idx += 1
                    prin_rem = prin_events[prin_idx][1] if prin_idx < len(prin_events) else ZERO

            item.paid_amount = round_money(paid_int[item.id] + paid_prin, loan.rounding_mode)
            if item.paid_amount >= item.expected_total:
                item.status = LoanScheduleItem.Status.PAID
                settled_candidates = [d for d in (last_int_date[item.id], last_prin_date) if d is not None]
                item.settled_at = max(settled_candidates) if settled_candidates else today
            elif item.paid_amount > ZERO:
                item.status = LoanScheduleItem.Status.PARTIAL
                item.settled_at = None
            elif item.is_skipped:
                item.status = LoanScheduleItem.Status.SKIPPED
                item.settled_at = None
            else:
                item.status = LoanScheduleItem.Status.OVERDUE if item.due_date < today else LoanScheduleItem.Status.PENDING
                item.settled_at = None

            item.save(
                update_fields=[
                    "expected_interest",
                    "expected_total",
                    "paid_amount",
                    "status",
                    "settled_at",
                    "updated_at",
                ]
            )
        return

    items = list(
        loan.schedule_items.exclude(status=LoanScheduleItem.Status.WAIVED).order_by("due_date", "installment_number")
    )
    if not items:
        return

    confirmed = list(
        loan.payments.filter(status=Payment.Status.CONFIRMED).order_by("payment_date", "created_at")
    )

    for item in items:
        item.paid_amount = ZERO
        item.settled_at = None
        item.status = (
            LoanScheduleItem.Status.OVERDUE if item.due_date < today else LoanScheduleItem.Status.PENDING
        )

    idx = 0
    for pay in confirmed:
        remaining_pay = pay.total_amount
        while remaining_pay > ZERO and idx < len(items):
            item = items[idx]
            needed = max(ZERO, item.expected_total - item.paid_amount)
            if needed <= ZERO:
                idx += 1
                continue
            applied = min(remaining_pay, needed)
            item.paid_amount += applied
            remaining_pay -= applied
            if item.paid_amount >= item.expected_total:
                item.status = LoanScheduleItem.Status.PAID
                item.settled_at = pay.payment_date
                idx += 1
            else:
                item.status = LoanScheduleItem.Status.PARTIAL

    for item in items:
        if item.paid_amount > ZERO and item.paid_amount < item.expected_total:
            item.status = LoanScheduleItem.Status.PARTIAL
        item.save(update_fields=["paid_amount", "status", "settled_at", "updated_at"])


def _create_receipt_snapshot(
    *,
    payment: Payment,
    loan: Loan,
    version: int,
    business_name: str,
) -> Receipt:
    summary = calculate_loan_financial_summary(loan, as_of_date=payment.payment_date)
    loan_type_label = (
        "Interest-Based Loan"
        if loan.loan_type == Loan.LoanType.INTEREST_BASED
        else "Finance Loan (Fixed Total Repayment)"
        if loan.loan_type == Loan.LoanType.FINANCE
        else loan.get_loan_type_display()
    )
    payment_category = "Installment"
    if loan.loan_type == Loan.LoanType.INTEREST_BASED:
        payment_category = "Interest Payment" if payment.interest_component > ZERO else "Principal Repayment"

    snapshot = {
        "business_name": business_name,
        "customer_name": payment.customer.full_name,
        "customer_code": payment.customer.customer_code,
        "customer_mobile": payment.customer.primary_mobile,
        "loan_code": loan.loan_code,
        "loan_type": loan.loan_type,
        "loan_type_display": loan_type_label,
        "payment_category": payment_category,
        "payment_reference": payment.payment_reference,
        "for_months_label": payment.for_months_label,
        "payment_date": payment.payment_date.isoformat(),
        "amount_received": f"{payment.total_amount:.2f}",
        "principal_component": f"{payment.principal_component:.2f}",
        "interest_component": f"{payment.interest_component:.2f}",
        "other_charges_component": f"{payment.other_charges_component:.2f}",
        "original_principal": f"{summary.original_principal:.2f}",
        "remaining_principal": f"{summary.outstanding_principal:.2f}",
        "monthly_interest_amount": f"{summary.monthly_interest_amount:.2f}",
        "remaining_interest": f"{summary.outstanding_interest:.2f}",
        "total_repayment_amount": f"{summary.total_repayment_amount:.2f}",
        "total_collected": f"{summary.total_collected:.2f}",
        "remaining_payable": f"{summary.remaining_payable:.2f}",
        "payment_mode": payment.get_payment_mode_display(),
        "transaction_reference": payment.reference_number,
        "notes": payment.notes,
        "payment_status": payment.status,
    }
    receipt = Receipt.objects.create(
        payment=payment,
        version=version,
        is_latest=True,
        snapshot_data=snapshot,
    )
    receipt.snapshot_data["receipt_number"] = receipt.receipt_number
    receipt.save(update_fields=["snapshot_data"])
    return receipt


def record_payment(
    *,
    customer,
    loan: Loan,
    payment_date,
    total_amount: Decimal,
    principal_component: Decimal = ZERO,
    interest_component: Decimal = ZERO,
    other_charges_component: Decimal = ZERO,
    payment_category: str | None = None,
    payment_mode: str = Payment.PaymentMode.CASH,
    reference_number: str = "",
    notes: str = "",
    idempotency_key: str | None = None,
    target_schedule_items: list | None = None,
    for_months_label: str = "",
    parent_payment: Payment | None = None,
    receipt_version: int = 1,
    record_in_cashbook: bool = True,
    is_imported: bool = False,
    user=None,
    request=None,
) -> tuple[Payment, bool]:
    """
    Record a loan payment atomically according to the loan type:
    - INTEREST_BASED: Strict separation between Interest Payment and Principal Repayment.
    - FINANCE: Single installment deducting from Remaining Payable with automatic proportional
      principal/interest recovery and overpayment protection.
    """
    if idempotency_key:
        existing = Payment.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing, False

    total_amount = round_money(total_amount)
    principal_component = round_money(principal_component)
    interest_component = round_money(interest_component)
    other_charges_component = round_money(other_charges_component)

    if total_amount <= ZERO:
        raise ValidationError({"total_amount": "Payment amount must be greater than zero."})
    if principal_component < ZERO or interest_component < ZERO or other_charges_component < ZERO:
        raise ValidationError("Payment components cannot be negative.")

    with transaction.atomic():
        locked_loan = Loan.objects.select_for_update().get(pk=loan.pk)
        if locked_loan.customer_id != customer.id:
            raise ValidationError({"loan": "Selected loan does not belong to this customer."})
        if locked_loan.status == Loan.Status.CANCELLED:
            raise ValidationError({"loan": "Cannot record payment on a cancelled loan."})

        pre_summary = calculate_loan_financial_summary(locked_loan, as_of_date=payment_date)

        # Loan-type specific allocation & safeguards
        if locked_loan.loan_type == Loan.LoanType.FINANCE:
            if pre_summary.remaining_payable <= ZERO:
                raise ValidationError({"total_amount": f"Finance loan {locked_loan.loan_code} is already completed."})
            if total_amount > pre_summary.remaining_payable:
                raise ValidationError(
                    {
                        "total_amount": (
                            f"Installment (₹{total_amount}) exceeds remaining payable amount "
                            f"(₹{pre_summary.remaining_payable}) on {locked_loan.loan_code}."
                        )
                    }
                )
            rem_principal = pre_summary.outstanding_principal
            if total_amount == pre_summary.remaining_payable:
                principal_component = min(total_amount, rem_principal)
                interest_component = round_money(total_amount - principal_component)
            else:
                ratio = rem_principal / pre_summary.remaining_payable if pre_summary.remaining_payable > ZERO else ZERO
                principal_component = min(rem_principal, round_money(total_amount * ratio))
                interest_component = round_money(total_amount - principal_component)
            other_charges_component = ZERO

        elif locked_loan.loan_type == Loan.LoanType.INTEREST_BASED and not is_imported:
            if payment_category == "INTEREST":
                interest_component = total_amount
                principal_component = ZERO
                other_charges_component = ZERO
            elif payment_category == "PRINCIPAL":
                principal_component = total_amount
                interest_component = ZERO
                other_charges_component = ZERO

            if principal_component + interest_component + other_charges_component != total_amount:
                raise ValidationError(
                    "Sum of principal, interest, and other charges must exactly equal total_amount."
                )
            if principal_component > ZERO and interest_component > ZERO:
                raise ValidationError(
                    "For Interest-Based Loans, record Interest Payments and Principal Repayments separately."
                )
            if principal_component > pre_summary.outstanding_principal:
                raise ValidationError(
                    {
                        "principal_component": (
                            f"Principal repayment (₹{principal_component}) exceeds remaining principal "
                            f"(₹{pre_summary.outstanding_principal}) on {locked_loan.loan_code}."
                        )
                    }
                )
        else:
            # Legacy or imported records
            if principal_component + interest_component + other_charges_component != total_amount:
                raise ValidationError(
                    "Sum of principal, interest, and other charges must exactly equal total_amount."
                )
            if principal_component > pre_summary.outstanding_principal:
                raise ValidationError(
                    {
                        "principal_component": (
                            f"Principal payment (₹{principal_component}) exceeds remaining principal "
                            f"(₹{pre_summary.outstanding_principal}) on {locked_loan.loan_code}."
                        )
                    }
                )

        target_items = []
        if target_schedule_items and locked_loan.loan_type == Loan.LoanType.INTEREST_BASED and interest_component > ZERO:
            target_items = list(
                LoanScheduleItem.objects.filter(
                    id__in=target_schedule_items,
                    loan=locked_loan,
                ).order_by("due_date", "installment_number")
            )
            if len(target_items) != len(set(target_schedule_items)):
                raise ValidationError(
                    {"target_schedule_items": "One or more selected months do not belong to this loan."}
                )

        resolved_months_label = (for_months_label or "").strip()
        if target_items and not resolved_months_label:
            resolved_months_label = ", ".join(it.due_date.strftime("%b %Y") for it in target_items)
        if principal_component > ZERO and interest_component == ZERO:
            target_items = []
            resolved_months_label = ""

        payment = Payment.objects.create(
            idempotency_key=idempotency_key or None,
            customer=customer,
            loan=locked_loan,
            payment_date=payment_date,
            total_amount=total_amount,
            principal_component=principal_component,
            interest_component=interest_component,
            other_charges_component=other_charges_component,
            payment_mode=payment_mode,
            reference_number=reference_number,
            notes=notes,
            for_months_label=resolved_months_label,
            status=Payment.Status.CONFIRMED,
            parent_payment=parent_payment,
            is_imported=is_imported,
            recorded_by=user,
        )
        if target_items:
            payment.target_schedule_items.set(target_items)

        component_specs = [
            (
                PaymentAllocation.AllocationType.PRINCIPAL,
                principal_component,
                FinancialTransaction.TransactionType.PRINCIPAL_REPAYMENT,
                CashbookEntry.EntryType.PRINCIPAL_RECEIVED,
                (
                    f"Finance installment principal ({locked_loan.loan_code})"
                    if locked_loan.loan_type == Loan.LoanType.FINANCE
                    else f"Principal received ({locked_loan.loan_code})"
                ),
            ),
            (
                PaymentAllocation.AllocationType.INTEREST,
                interest_component,
                FinancialTransaction.TransactionType.INTEREST_PAYMENT,
                CashbookEntry.EntryType.INTEREST_RECEIVED,
                (
                    f"Finance installment interest ({locked_loan.loan_code})"
                    if locked_loan.loan_type == Loan.LoanType.FINANCE
                    else (
                        f"Interest received ({locked_loan.loan_code} - {resolved_months_label})"
                        if resolved_months_label
                        else f"Interest received ({locked_loan.loan_code})"
                    )
                ),
            ),
            (
                PaymentAllocation.AllocationType.OTHER_CHARGES,
                other_charges_component,
                FinancialTransaction.TransactionType.OTHER_CHARGE_PAYMENT,
                CashbookEntry.EntryType.OTHER_INFLOW,
                f"Agreed charges received ({locked_loan.loan_code})",
            ),
        ]

        for alloc_type, amount, txn_type, cb_type, desc_prefix in component_specs:
            if amount <= ZERO:
                continue
            PaymentAllocation.objects.create(
                payment=payment,
                loan=locked_loan,
                allocation_type=alloc_type,
                amount=amount,
            )
            txn = FinancialTransaction.objects.create(
                customer=customer,
                loan=locked_loan,
                payment=payment,
                transaction_date=payment_date,
                transaction_type=txn_type,
                debit_amount=ZERO,
                credit_amount=amount,
                principal_delta=-amount if alloc_type == PaymentAllocation.AllocationType.PRINCIPAL else ZERO,
                interest_delta=-amount if alloc_type == PaymentAllocation.AllocationType.INTEREST else ZERO,
                payment_mode=payment_mode,
                description=f"{desc_prefix} - {payment.payment_reference}",
                reference_number=reference_number,
                is_imported=is_imported,
                created_by=user,
            )
            if record_in_cashbook:
                CashbookEntry.objects.create(
                    entry_date=payment_date,
                    entry_type=cb_type,
                    flow_direction=CashbookEntry.FlowDirection.INFLOW,
                    amount=amount,
                    payment_mode=payment_mode,
                    customer=customer,
                    loan=locked_loan,
                    payment=payment,
                    financial_transaction=txn,
                    description=f"{desc_prefix} from {customer.full_name} ({payment.payment_reference})",
                    reference_number=reference_number,
                    is_system_generated=True,
                    created_by=user,
                )

        _reallocate_schedule_items_for_loan(locked_loan)
        refresh_loan_status(locked_loan)
        recalculate_customer_trust_score(
            customer,
            trigger_event=TrustScoreHistory.TriggerEvent.PAYMENT_RECORDED,
            reason=f"Payment {payment.payment_reference} (₹{payment.total_amount}) recorded.",
            changed_by=user,
        )

        business_name = getattr(user, "business_name", None) or settings.BUSINESS_NAME
        _create_receipt_snapshot(
            payment=payment,
            loan=locked_loan,
            version=receipt_version,
            business_name=business_name,
        )

        log_audit_event(
            actor=user,
            action=AuditLog.Action.CREATE,
            entity_type="Payment",
            entity_id=str(payment.id),
            description=(
                f"Recorded payment {payment.payment_reference} of ₹{payment.total_amount} on {locked_loan.loan_code} "
                f"(Principal ₹{principal_component}, Interest ₹{interest_component})."
            ),
            after_state={
                "payment_reference": payment.payment_reference,
                "loan_code": locked_loan.loan_code,
                "total_amount": str(payment.total_amount),
                "principal_component": str(principal_component),
                "interest_component": str(interest_component),
                "payment_mode": payment_mode,
            },
            request=request,
        )
        return payment, True


def reverse_or_correct_payment(
    *,
    payment: Payment,
    reason: str,
    corrected_data: dict | None = None,
    user=None,
    request=None,
) -> dict:
    if payment.status != Payment.Status.CONFIRMED:
        raise ValidationError("Only confirmed payments can be reversed or corrected.")

    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(pk=payment.pk)
        locked_loan = Loan.objects.select_for_update().get(pk=locked_payment.loan_id)

        before_state = {
            "payment_reference": locked_payment.payment_reference,
            "total_amount": str(locked_payment.total_amount),
            "principal_component": str(locked_payment.principal_component),
            "interest_component": str(locked_payment.interest_component),
            "status": locked_payment.status,
        }

        new_status = Payment.Status.ADJUSTED if corrected_data else Payment.Status.REVERSED
        locked_payment.status = new_status
        locked_payment.reversal_reason = reason
        locked_payment.save(update_fields=["status", "reversal_reason", "updated_at"])

        latest_receipt = locked_payment.receipts.order_by("-version").first()
        next_receipt_version = (latest_receipt.version + 1) if latest_receipt else 1
        locked_payment.receipts.filter(is_latest=True).update(is_latest=False)

        orig_txns = list(locked_payment.financial_transactions.filter(is_reversal=False))
        for orig_txn in orig_txns:
            FinancialTransaction.objects.create(
                customer=orig_txn.customer,
                loan=orig_txn.loan,
                payment=locked_payment,
                transaction_date=timezone.localdate(),
                transaction_type=FinancialTransaction.TransactionType.PAYMENT_REVERSAL,
                debit_amount=orig_txn.credit_amount,
                credit_amount=ZERO,
                principal_delta=-orig_txn.principal_delta,
                interest_delta=-orig_txn.interest_delta,
                payment_mode=orig_txn.payment_mode,
                description=f"Reversal of {orig_txn.transaction_code} ({locked_payment.payment_reference}): {reason}",
                reference_number=locked_payment.payment_reference,
                is_reversal=True,
                reverses_transaction=orig_txn,
                created_by=user,
            )

        orig_cb_entries = list(locked_payment.cashbook_entries.filter(is_reversed=False))
        for cb in orig_cb_entries:
            rev_cb = CashbookEntry.objects.create(
                entry_date=timezone.localdate(),
                entry_type=CashbookEntry.EntryType.OTHER_OUTFLOW,
                flow_direction=CashbookEntry.FlowDirection.OUTFLOW,
                amount=cb.amount,
                payment_mode=cb.payment_mode,
                customer=cb.customer,
                loan=cb.loan,
                payment=locked_payment,
                description=f"Reversal of {locked_payment.payment_reference}: {reason}",
                reference_number=locked_payment.payment_reference,
                is_system_generated=True,
                created_by=user,
            )
            cb.is_reversed = True
            cb.reversed_by_entry = rev_cb
            cb.save(update_fields=["is_reversed", "reversed_by_entry", "updated_at"])

        _reallocate_schedule_items_for_loan(locked_loan)
        refresh_loan_status(locked_loan)

        replacement_payment = None
        if corrected_data:
            replacement_payment, _ = record_payment(
                customer=locked_payment.customer,
                loan=locked_loan,
                payment_date=corrected_data.get("payment_date", locked_payment.payment_date),
                total_amount=corrected_data["total_amount"],
                principal_component=corrected_data.get("principal_component", ZERO),
                interest_component=corrected_data.get("interest_component", ZERO),
                other_charges_component=corrected_data.get("other_charges_component", ZERO),
                payment_category=corrected_data.get("payment_category"),
                payment_mode=corrected_data.get("payment_mode", locked_payment.payment_mode),
                reference_number=corrected_data.get("reference_number", locked_payment.reference_number),
                notes=corrected_data.get("notes", f"Correction of {locked_payment.payment_reference}: {reason}"),
                target_schedule_items=corrected_data.get("target_schedule_items"),
                for_months_label=corrected_data.get("for_months_label", ""),
                parent_payment=locked_payment,
                receipt_version=next_receipt_version,
                record_in_cashbook=bool(orig_cb_entries),
                user=user,
                request=request,
            )
        else:
            recalculate_customer_trust_score(
                locked_payment.customer,
                trigger_event=TrustScoreHistory.TriggerEvent.RECALCULATION,
                reason=f"Payment {locked_payment.payment_reference} reversed: {reason}",
                changed_by=user,
            )

        log_audit_event(
            actor=user,
            action=AuditLog.Action.REVERSE,
            entity_type="Payment",
            entity_id=str(locked_payment.id),
            description=f"{new_status} payment {locked_payment.payment_reference}: {reason}",
            before_state=before_state,
            after_state={
                "status": new_status,
                "replacement_payment_id": str(replacement_payment.id) if replacement_payment else None,
            },
            request=request,
        )
        return {
            "reversed_payment": locked_payment,
            "replacement_payment": replacement_payment,
        }


def update_payment(*, payment: Payment, data: dict, user=None, request=None) -> Payment:
    """Allow superuser to directly edit an existing payment while keeping allocations, ledger, cashbook & schedule consistent."""
    from apps.loans.services import refresh_loan_status

    with transaction.atomic():
        locked = Payment.objects.select_for_update().select_related("loan", "customer").get(pk=payment.pk)
        loan = Loan.objects.select_for_update().get(pk=locked.loan_id)
        before_category = "PRINCIPAL" if (locked.principal_component > ZERO and locked.interest_component == ZERO) else "INTEREST"
        before_state = {
            "payment_date": locked.payment_date.isoformat(),
            "total_amount": str(locked.total_amount),
            "principal_component": str(locked.principal_component),
            "interest_component": str(locked.interest_component),
            "payment_category": before_category,
            "payment_mode": locked.payment_mode,
        }

        if "payment_date" in data and data["payment_date"]:
            raw_dt = data["payment_date"]
            locked.payment_date = raw_dt if isinstance(raw_dt, datetime.date) else datetime.date.fromisoformat(str(raw_dt))
        if "payment_mode" in data and data["payment_mode"]:
            locked.payment_mode = data["payment_mode"]
        if "reference_number" in data:
            locked.reference_number = data["reference_number"] or ""
        if "for_months_label" in data:
            locked.for_months_label = data["for_months_label"] or ""
        if "notes" in data:
            locked.notes = data["notes"] or ""

        target_category = str(data.get("payment_category") or before_category).upper()
        has_comp_override = any(
            k in data for k in ("principal_component", "interest_component", "other_charges_component")
        )
        if ("total_amount" in data and data["total_amount"] is not None) or ("payment_category" in data):
            new_total = (
                round_money(Decimal(str(data["total_amount"])), loan.rounding_mode)
                if data.get("total_amount") is not None
                else locked.total_amount
            )
            if new_total <= ZERO:
                raise ValidationError({"total_amount": "Payment amount must be greater than zero."})
            locked.total_amount = new_total
            if not has_comp_override:
                if loan.loan_type == Loan.LoanType.FINANCE:
                    locked.principal_component = min(new_total, loan.principal_amount)
                    locked.interest_component = max(ZERO, new_total - locked.principal_component)
                    locked.other_charges_component = ZERO
                elif target_category == "PRINCIPAL":
                    locked.principal_component = new_total
                    locked.interest_component = ZERO
                    locked.other_charges_component = ZERO
                else:
                    locked.interest_component = new_total
                    locked.principal_component = ZERO
                    locked.other_charges_component = ZERO

        if has_comp_override:
            if "principal_component" in data:
                locked.principal_component = round_money(Decimal(str(data["principal_component"] or 0)), loan.rounding_mode)
            if "interest_component" in data:
                locked.interest_component = round_money(Decimal(str(data["interest_component"] or 0)), loan.rounding_mode)
            if "other_charges_component" in data:
                locked.other_charges_component = round_money(Decimal(str(data["other_charges_component"] or 0)), loan.rounding_mode)
            if "total_amount" not in data:
                locked.total_amount = round_money(
                    locked.principal_component + locked.interest_component + locked.other_charges_component,
                    loan.rounding_mode,
                )

        locked.full_clean()
        locked.save()

        # Rebuild PaymentAllocation rows to match updated components
        PaymentAllocation.objects.filter(payment=locked).delete()
        if locked.principal_component > ZERO:
            PaymentAllocation.objects.create(
                payment=locked,
                loan=loan,
                allocation_type=PaymentAllocation.AllocationType.PRINCIPAL,
                amount=locked.principal_component,
            )
        if locked.interest_component > ZERO:
            PaymentAllocation.objects.create(
                payment=locked,
                loan=loan,
                allocation_type=PaymentAllocation.AllocationType.INTEREST,
                amount=locked.interest_component,
            )
        if locked.other_charges_component > ZERO:
            PaymentAllocation.objects.create(
                payment=locked,
                loan=loan,
                allocation_type=PaymentAllocation.AllocationType.OTHER_CHARGES,
                amount=locked.other_charges_component,
            )

        # Keep existing single-type FinancialTransaction / CashbookEntry aligned if present
        txns = list(FinancialTransaction.objects.filter(payment=locked))
        if len(txns) == 1:
            t = txns[0]
            t.transaction_date = locked.payment_date
            t.credit_amount = locked.total_amount
            t.principal_delta = -locked.principal_component
            t.interest_delta = -locked.interest_component
            t.payment_mode = locked.payment_mode
            t.reference_number = locked.reference_number
            t.save()

        cbs = list(CashbookEntry.objects.filter(payment=locked))
        if len(cbs) == 1:
            cb = cbs[0]
            cb.entry_date = locked.payment_date
            cb.amount = locked.total_amount
            cb.payment_mode = locked.payment_mode
            cb.reference_number = locked.reference_number
            cb.save()

        _reallocate_schedule_items_for_loan(loan)
        refresh_loan_status(loan)
        recalculate_customer_trust_score(
            locked.customer,
            reason=f"Payment {locked.payment_reference} modified by superuser.",
            changed_by=user,
        )
        log_audit_event(
            actor=user,
            action=AuditLog.Action.UPDATE,
            entity_type="Payment",
            entity_id=str(locked.id),
            description=f"Superuser edited payment {locked.payment_reference} (₹{locked.total_amount}).",
            before_state=before_state,
            after_state={
                "payment_date": locked.payment_date.isoformat(),
                "total_amount": str(locked.total_amount),
                "principal_component": str(locked.principal_component),
                "interest_component": str(locked.interest_component),
                "payment_mode": locked.payment_mode,
            },
            request=request,
        )
        return locked


def delete_payment(*, payment: Payment, user=None, request=None) -> dict:
    """Permanently delete a payment and its ledger/cashbook/receipt entries. Superuser only."""
    from django.db.models import Q
    from apps.imports.models import ImportRow
    from apps.loans.services import refresh_loan_status

    with transaction.atomic():
        locked = Payment.objects.select_for_update().select_related("loan", "customer").get(pk=payment.pk)
        loan = Loan.objects.select_for_update().get(pk=locked.loan_id)
        customer = locked.customer
        pay_id = str(locked.id)
        pay_ref = locked.payment_reference
        amount = str(locked.total_amount)

        txn_ids = list(FinancialTransaction.objects.filter(payment=locked).values_list("id", flat=True))
        cb_ids = list(
            CashbookEntry.objects.filter(Q(payment=locked) | Q(financial_transaction_id__in=txn_ids)).values_list("id", flat=True)
        )
        ImportRow.objects.filter(Q(created_payment=locked) | Q(created_transaction_id__in=txn_ids)).update(
            created_payment=None,
            created_transaction=None,
        )

        if cb_ids:
            CashbookEntry.objects.filter(reversed_by_entry_id__in=cb_ids).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(id__in=cb_ids).update(reversed_by_entry=None)
            CashbookEntry.objects.filter(id__in=cb_ids).delete()

        if txn_ids:
            FinancialTransaction.objects.filter(reverses_transaction_id__in=txn_ids).update(reverses_transaction=None)
            FinancialTransaction.objects.filter(id__in=txn_ids).update(reverses_transaction=None)
            FinancialTransaction.objects.filter(id__in=txn_ids).delete()

        Receipt.objects.filter(payment=locked).delete()
        PaymentAllocation.objects.filter(payment=locked).delete()
        Payment.objects.filter(parent_payment=locked).update(parent_payment=None)
        Payment.objects.filter(pk=locked.pk).update(parent_payment=None)
        Payment.objects.filter(pk=locked.pk).delete()

        _reallocate_schedule_items_for_loan(loan)
        refresh_loan_status(loan)
        recalculate_customer_trust_score(
            customer,
            reason=f"Payment {pay_ref} deleted by superuser.",
            changed_by=user,
        )
        log_audit_event(
            actor=user,
            action=AuditLog.Action.DELETE,
            entity_type="Payment",
            entity_id=pay_id,
            description=f"Superuser deleted payment {pay_ref} (₹{amount}) on loan {loan.loan_code}.",
            before_state={"payment_reference": pay_ref, "amount": amount, "loan_code": loan.loan_code},
            request=request,
        )
        return {"payment_id": pay_id, "payment_reference": pay_ref, "loan_id": str(loan.id)}
