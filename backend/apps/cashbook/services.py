import datetime
from decimal import Decimal
from django.db.models import Sum
from django.utils import timezone

from apps.core.decimal_utils import ZERO, round_money
from .models import CashbookEntry


def compute_cashbook_summary(
    *,
    date_from: datetime.date,
    date_to: datetime.date,
    payment_mode: str | None = None,
) -> dict:
    """
    Compute exact cashbook summary for any daily, monthly, or custom date range.
    Clearly separates Principal Received (capital recovery) from Interest Received (business income).
    """
    base_qs = CashbookEntry.objects.filter(is_reversed=False)
    if payment_mode and payment_mode != "ALL":
        base_qs = base_qs.filter(payment_mode=payment_mode)

    # Prior net balance before date_from forms the carried-forward opening balance,
    # plus any explicit OPENING_BALANCE entries on date_from itself.
    prior_qs = base_qs.filter(entry_date__lt=date_from)
    prior_opening = prior_qs.filter(flow_direction=CashbookEntry.FlowDirection.OPENING).aggregate(t=Sum("amount"))["t"] or ZERO
    prior_inflows = prior_qs.filter(flow_direction=CashbookEntry.FlowDirection.INFLOW).aggregate(t=Sum("amount"))["t"] or ZERO
    prior_outflows = prior_qs.filter(flow_direction=CashbookEntry.FlowDirection.OUTFLOW).aggregate(t=Sum("amount"))["t"] or ZERO

    period_qs = base_qs.filter(entry_date__gte=date_from, entry_date__lte=date_to)
    period_explicit_opening = (
        period_qs.filter(entry_type=CashbookEntry.EntryType.OPENING_BALANCE).aggregate(t=Sum("amount"))["t"] or ZERO
    )

    opening_cash = round_money(prior_opening + prior_inflows - prior_outflows + period_explicit_opening)

    new_loans_given = round_money(
        period_qs.filter(entry_type=CashbookEntry.EntryType.LOAN_DISBURSEMENT).aggregate(t=Sum("amount"))["t"] or ZERO
    )
    principal_received = round_money(
        period_qs.filter(entry_type=CashbookEntry.EntryType.PRINCIPAL_RECEIVED).aggregate(t=Sum("amount"))["t"] or ZERO
    )
    interest_received = round_money(
        period_qs.filter(entry_type=CashbookEntry.EntryType.INTEREST_RECEIVED).aggregate(t=Sum("amount"))["t"] or ZERO
    )
    other_inflows = round_money(
        period_qs.filter(entry_type=CashbookEntry.EntryType.OTHER_INFLOW).aggregate(t=Sum("amount"))["t"] or ZERO
    )
    other_outflows = round_money(
        period_qs.filter(entry_type=CashbookEntry.EntryType.OTHER_OUTFLOW).aggregate(t=Sum("amount"))["t"] or ZERO
    )

    total_inflows = round_money(principal_received + interest_received + other_inflows)
    total_outflows = round_money(new_loans_given + other_outflows)
    closing_cash = round_money(opening_cash + total_inflows - total_outflows)

    # Mode breakdown (Cash vs Digital)
    cash_in = period_qs.filter(payment_mode="CASH", flow_direction="INFLOW").aggregate(t=Sum("amount"))["t"] or ZERO
    cash_out = period_qs.filter(payment_mode="CASH", flow_direction="OUTFLOW").aggregate(t=Sum("amount"))["t"] or ZERO
    digital_in = period_qs.exclude(payment_mode="CASH").filter(flow_direction="INFLOW").aggregate(t=Sum("amount"))["t"] or ZERO
    digital_out = period_qs.exclude(payment_mode="CASH").filter(flow_direction="OUTFLOW").aggregate(t=Sum("amount"))["t"] or ZERO

    return {
        "date_from": date_from.isoformat(),
        "date_to": date_to.isoformat(),
        "payment_mode_filter": payment_mode or "ALL",
        "opening_cash": f"{opening_cash:.2f}",
        "new_loans_given": f"{new_loans_given:.2f}",
        "principal_received": f"{principal_received:.2f}",
        "interest_received": f"{interest_received:.2f}",
        "other_inflows": f"{other_inflows:.2f}",
        "other_outflows": f"{other_outflows:.2f}",
        "total_inflows": f"{total_inflows:.2f}",
        "total_outflows": f"{total_outflows:.2f}",
        "closing_cash": f"{closing_cash:.2f}",
        "business_interest_income": f"{interest_received:.2f}",
        "mode_breakdown": {
            "cash_inflow": f"{round_money(cash_in):.2f}",
            "cash_outflow": f"{round_money(cash_out):.2f}",
            "digital_inflow": f"{round_money(digital_in):.2f}",
            "digital_outflow": f"{round_money(digital_out):.2f}",
        },
    }
