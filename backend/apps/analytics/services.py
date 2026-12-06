import calendar
import datetime
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from apps.cashbook.services import compute_cashbook_summary
from apps.core.decimal_utils import HUNDRED, ZERO, round_money
from apps.customers.models import Customer
from apps.interest.engine import add_months, calculate_loan_financial_summary
from apps.loans.models import Loan
from apps.loans.services import refresh_loan_status
from apps.payments.models import Payment, PaymentAllocation
from apps.transactions.models import FinancialTransaction
from apps.trust_score.models import CustomerTrustScore


def resolve_date_range(range_key: str, date_from_str: str | None, date_to_str: str | None) -> tuple[datetime.date, datetime.date]:
    today = timezone.localdate()
    if range_key == "custom" and date_from_str and date_to_str:
        return datetime.date.fromisoformat(date_from_str), datetime.date.fromisoformat(date_to_str)
    if range_key == "last_month":
        first_this = today.replace(day=1)
        last_prev = first_this - datetime.timedelta(days=1)
        return last_prev.replace(day=1), last_prev
    if range_key == "last_3_months":
        start = add_months(today.replace(day=1), -2)
        return start, today
    if range_key == "last_6_months":
        start = add_months(today.replace(day=1), -5)
        return start, today
    if range_key == "this_year":
        return datetime.date(today.year, 1, 1), today
    if range_key == "all_time":
        earliest_loan = Loan.objects.order_by("loan_start_date").values_list("loan_start_date", flat=True).first()
        earliest_txn = FinancialTransaction.objects.order_by("transaction_date").values_list("transaction_date", flat=True).first()
        candidates = [d for d in (earliest_loan, earliest_txn, today.replace(day=1)) if d]
        return min(candidates), today
    # Default: this_month
    return today.replace(day=1), today


def _month_buckets(date_from: datetime.date, date_to: datetime.date) -> list[tuple[datetime.date, datetime.date, str]]:
    """Build chronological month windows covering [date_from, date_to] (at least 6 months for readable trend charts)."""
    start_month = date_from.replace(day=1)
    end_month = date_to.replace(day=1)
    # Ensure at least 6 months of context on charts unless range is already wider
    six_back = add_months(end_month, -5)
    cursor = min(start_month, six_back)

    buckets = []
    while cursor <= end_month:
        last_day = calendar.monthrange(cursor.year, cursor.month)[1]
        bucket_end = datetime.date(cursor.year, cursor.month, last_day)
        label = cursor.strftime("%b %y")
        buckets.append((cursor, bucket_end, label))
        cursor = add_months(cursor, 1)
    return buckets


def build_dashboard_payload(range_key: str = "this_month", date_from_str: str | None = None, date_to_str: str | None = None) -> dict:
    today = timezone.localdate()
    date_from, date_to = resolve_date_range(range_key, date_from_str, date_to_str)

    all_loans = list(Loan.objects.select_related("customer").exclude(status=Loan.Status.CANCELLED))
    for ln in all_loans:
        if ln.status not in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
            refresh_loan_status(ln, as_of_date=today)

    # Portfolio totals as of today
    total_principal_outstanding = ZERO
    total_interest_outstanding = ZERO
    active_loans_count = 0
    overdue_loans_count = 0
    due_soon_loans_count = 0
    matured_loans_count = 0
    renewed_loans_count = 0
    approaching_maturity_loans = []
    renewed_loans_list = []

    for ln in all_loans:
        s = calculate_loan_financial_summary(ln, as_of_date=today)
        total_principal_outstanding += s.outstanding_principal
        total_interest_outstanding += s.outstanding_interest
        if ln.status in Loan.OPEN_STATUSES:
            active_loans_count += 1
        if ln.status == Loan.Status.OVERDUE:
            overdue_loans_count += 1
        if ln.status == Loan.Status.DUE_SOON:
            due_soon_loans_count += 1
        if ln.status == Loan.Status.MATURED:
            matured_loans_count += 1
        if ln.is_renewed or ln.renewal_count > 0 or ln.status == Loan.Status.RENEWED:
            renewed_loans_count += 1
            renewed_loans_list.append(
                {
                    "loan_id": str(ln.id),
                    "loan_code": ln.loan_code,
                    "customer_id": str(ln.customer_id),
                    "customer_code": ln.customer.customer_code,
                    "customer_name": ln.customer.full_name,
                    "customer_mobile": ln.customer.primary_mobile,
                    "renewal_count": ln.renewal_count,
                    "last_renewed_at": ln.last_renewed_at.isoformat() if ln.last_renewed_at else None,
                    "due_date": ln.due_date.isoformat() if ln.due_date else None,
                    "outstanding_principal": f"{s.outstanding_principal:.2f}",
                    "monthly_interest_amount": f"{s.monthly_interest_amount:.2f}",
                    "status": ln.status,
                }
            )
        if ln.status in (Loan.Status.DUE_SOON, Loan.Status.MATURED):
            approaching_maturity_loans.append(
                {
                    "loan_id": str(ln.id),
                    "loan_code": ln.loan_code,
                    "customer_id": str(ln.customer_id),
                    "customer_code": ln.customer.customer_code,
                    "customer_name": ln.customer.full_name,
                    "customer_mobile": ln.customer.primary_mobile,
                    "due_date": ln.due_date.isoformat() if ln.due_date else None,
                    "days_to_maturity": (ln.due_date - today).days if ln.due_date else None,
                    "status": ln.status,
                    "renewal_count": ln.renewal_count,
                    "outstanding_principal": f"{s.outstanding_principal:.2f}",
                    "monthly_interest_amount": f"{s.monthly_interest_amount:.2f}",
                    "outstanding_interest": f"{s.outstanding_interest:.2f}",
                }
            )

    approaching_maturity_loans.sort(key=lambda x: x["due_date"] or "9999-12-31")
    renewed_loans_list.sort(key=lambda x: x["last_renewed_at"] or "", reverse=True)

    # Period-filtered totals directly from FinancialTransaction ledger for 100% ledger parity
    period_txns = FinancialTransaction.objects.filter(
        transaction_date__gte=date_from,
        transaction_date__lte=date_to,
    )
    period_disbursed = round_money(
        period_txns.filter(transaction_type=FinancialTransaction.TransactionType.LOAN_DISBURSEMENT).aggregate(
            t=Sum("principal_delta")
        )["t"]
        or ZERO
    )
    # Net principal returned = negative of principal_delta on repayment/reversal rows
    principal_rep_sum = (
        period_txns.filter(
            transaction_type__in=[
                FinancialTransaction.TransactionType.PRINCIPAL_REPAYMENT,
                FinancialTransaction.TransactionType.PAYMENT_REVERSAL,
            ]
        ).aggregate(t=Sum("principal_delta"))["t"]
        or ZERO
    )
    period_principal_returned = round_money(-principal_rep_sum)

    interest_rep_sum = (
        period_txns.filter(
            transaction_type__in=[
                FinancialTransaction.TransactionType.INTEREST_PAYMENT,
                FinancialTransaction.TransactionType.PAYMENT_REVERSAL,
            ]
        ).aggregate(t=Sum("interest_delta"))["t"]
        or ZERO
    )
    period_interest_collected = round_money(-interest_rep_sum)

    # Today's collections from confirmed payments
    todays_collections = round_money(
        Payment.objects.filter(status=Payment.Status.CONFIRMED, payment_date=today).aggregate(t=Sum("total_amount"))["t"]
        or ZERO
    )

    active_customers_count = Customer.objects.filter(status=Customer.Status.ACTIVE).count()
    cashbook_summary = compute_cashbook_summary(date_from=today, date_to=today)
    available_cash_balance = cashbook_summary["closing_cash"]

    # Charts across month buckets
    buckets = _month_buckets(date_from, date_to)
    monthly_series = []
    for b_start, b_end, label in buckets:
        m_txns = FinancialTransaction.objects.filter(transaction_date__gte=b_start, transaction_date__lte=b_end)
        m_disbursed = round_money(
            m_txns.filter(transaction_type=FinancialTransaction.TransactionType.LOAN_DISBURSEMENT).aggregate(
                t=Sum("principal_delta")
            )["t"]
            or ZERO
        )
        m_p_delta = (
            m_txns.filter(
                transaction_type__in=[
                    FinancialTransaction.TransactionType.PRINCIPAL_REPAYMENT,
                    FinancialTransaction.TransactionType.PAYMENT_REVERSAL,
                ]
            ).aggregate(t=Sum("principal_delta"))["t"]
            or ZERO
        )
        m_principal_collected = round_money(-m_p_delta)
        m_i_delta = (
            m_txns.filter(
                transaction_type__in=[
                    FinancialTransaction.TransactionType.INTEREST_PAYMENT,
                    FinancialTransaction.TransactionType.PAYMENT_REVERSAL,
                ]
            ).aggregate(t=Sum("interest_delta"))["t"]
            or ZERO
        )
        m_interest_collected = round_money(-m_i_delta)
        m_incoming = round_money(m_principal_collected + m_interest_collected)

        # Cumulative principal outstanding as of month end from ledger
        cum_p = (
            FinancialTransaction.objects.filter(transaction_date__lte=b_end).aggregate(t=Sum("principal_delta"))["t"]
            or ZERO
        )
        monthly_series.append(
            {
                "month": label,
                "incoming": float(m_incoming),
                "outgoing": float(m_disbursed),
                "disbursements": float(m_disbursed),
                "repayments": float(m_incoming),
                "principal_collected": float(m_principal_collected),
                "interest_collected": float(m_interest_collected),
                "principal_outstanding": float(max(ZERO, round_money(cum_p))),
            }
        )

    # Trust score distribution
    category_counts = {
        "EXCELLENT": 0,
        "GOOD": 0,
        "AVERAGE": 0,
        "RISKY": 0,
        "VERY_RISKY": 0,
    }
    for ts in CustomerTrustScore.objects.all():
        if ts.category in category_counts:
            category_counts[ts.category] += 1
    trust_distribution = [
        {"category": "Excellent (90-100)", "key": "EXCELLENT", "count": category_counts["EXCELLENT"], "color": "#16A34A"},
        {"category": "Good (75-89)", "key": "GOOD", "count": category_counts["GOOD"], "color": "#2563EB"},
        {"category": "Average (50-74)", "key": "AVERAGE", "count": category_counts["AVERAGE"], "color": "#EA580C"},
        {"category": "Risky (30-49)", "key": "RISKY", "count": category_counts["RISKY"], "color": "#F97316"},
        {"category": "Very Risky (0-29)", "key": "VERY_RISKY", "count": category_counts["VERY_RISKY"], "color": "#DC2626"},
    ]

    return {
        "filter": {
            "range": range_key,
            "date_from": date_from.isoformat(),
            "date_to": date_to.isoformat(),
        },
        "cards": {
            "total_principal_disbursed": f"{period_disbursed:.2f}",
            "total_principal_returned": f"{period_principal_returned:.2f}",
            "total_principal_outstanding": f"{round_money(total_principal_outstanding):.2f}",
            "total_interest_collected": f"{period_interest_collected:.2f}",
            "outstanding_interest": f"{round_money(total_interest_outstanding):.2f}",
            "total_active_customers": active_customers_count,
            "active_loans": active_loans_count,
            "overdue_loans": overdue_loans_count,
            "due_soon_loans": due_soon_loans_count,
            "matured_loans": matured_loans_count,
            "renewed_loans": renewed_loans_count,
            "todays_collections": f"{todays_collections:.2f}",
            "available_cash_balance": available_cash_balance,
        },
        "approaching_maturity_loans": approaching_maturity_loans,
        "renewed_loans_list": renewed_loans_list,
        "charts": {
            "monthly_series": monthly_series,
            "trust_score_distribution": trust_distribution,
        },
    }


def build_business_health_payload() -> dict:
    today = timezone.localdate()
    month_start = today.replace(day=1)

    loans = list(Loan.objects.select_related("customer", "customer__trust_score").exclude(status=Loan.Status.CANCELLED))
    total_outstanding_principal = ZERO
    total_interest_collected = ZERO
    accrued_unpaid_interest = ZERO
    overdue_principal = ZERO
    overdue_interest = ZERO

    customer_exposure_map = {}
    loan_type_breakdown = {}

    for ln in loans:
        if ln.status != Loan.Status.CLOSED:
            refresh_loan_status(ln, as_of_date=today)
        s = calculate_loan_financial_summary(ln, as_of_date=today)
        total_outstanding_principal += s.outstanding_principal
        total_interest_collected += s.interest_received
        accrued_unpaid_interest += s.outstanding_interest

        if ln.status == Loan.Status.OVERDUE:
            overdue_principal += s.outstanding_principal
            overdue_interest += s.outstanding_interest

        if ln.loan_type == Loan.LoanType.INTEREST_BASED:
            lt_label = "Interest-Based Loan"
        elif ln.loan_type == Loan.LoanType.FINANCE:
            lt_label = "Finance Loan"
        else:
            lt_label = ln.get_loan_type_display()
        if lt_label not in loan_type_breakdown:
            loan_type_breakdown[lt_label] = {"loan_type": lt_label, "count": 0, "outstanding_principal": ZERO}
        loan_type_breakdown[lt_label]["count"] += 1
        loan_type_breakdown[lt_label]["outstanding_principal"] += s.outstanding_principal

        cid = str(ln.customer_id)
        if cid not in customer_exposure_map:
            ts = getattr(ln.customer, "trust_score", None)
            customer_exposure_map[cid] = {
                "customer_id": cid,
                "customer_code": ln.customer.customer_code,
                "customer_name": ln.customer.full_name,
                "primary_mobile": ln.customer.primary_mobile,
                "active_loans_count": 0,
                "overdue_loans_count": 0,
                "total_loans_count": 0,
                "outstanding_principal": ZERO,
                "outstanding_interest": ZERO,
                "trust_score": ts.score if ts else 75,
                "trust_category": ts.category if ts else "GOOD",
            }
        entry = customer_exposure_map[cid]
        entry["total_loans_count"] += 1
        if ln.status in Loan.OPEN_STATUSES:
            entry["active_loans_count"] += 1
        if ln.status == Loan.Status.OVERDUE:
            entry["overdue_loans_count"] += 1
        entry["outstanding_principal"] += s.outstanding_principal
        entry["outstanding_interest"] += s.outstanding_interest

    # Monthly collection efficiency = collected this month / (collected this month + overdue + due this month)
    monthly_collected = (
        Payment.objects.filter(
            status=Payment.Status.CONFIRMED,
            payment_date__gte=month_start,
            payment_date__lte=today,
        ).aggregate(t=Sum("total_amount"))["t"]
        or ZERO
    )
    monthly_disbursement = (
        Loan.objects.filter(
            loan_start_date__gte=month_start,
            loan_start_date__lte=today,
        )
        .exclude(status=Loan.Status.CANCELLED)
        .aggregate(t=Sum("principal_amount"))["t"]
        or ZERO
    )
    overdue_total = overdue_principal + overdue_interest
    denom = monthly_collected + overdue_total
    collection_efficiency = (
        round_money((monthly_collected / denom) * HUNDRED) if denom > ZERO else Decimal("100.00")
    )

    cash_summary = compute_cashbook_summary(date_from=today, date_to=today)

    exposure_ranking = sorted(
        customer_exposure_map.values(),
        key=lambda x: x["outstanding_principal"],
        reverse=True,
    )
    formatted_ranking = [
        {
            **item,
            "outstanding_principal": f"{round_money(item['outstanding_principal']):.2f}",
            "outstanding_interest": f"{round_money(item['outstanding_interest']):.2f}",
            "has_multiple_active_loans": item["active_loans_count"] > 1,
        }
        for item in exposure_ranking
        if item["outstanding_principal"] > ZERO or item["active_loans_count"] > 0
    ]

    multi_loan_customers = [c for c in formatted_ranking if c["has_multiple_active_loans"]]

    portfolio_trends = [
        {
            "loan_type": v["loan_type"],
            "count": v["count"],
            "outstanding_principal": float(round_money(v["outstanding_principal"])),
        }
        for v in loan_type_breakdown.values()
    ]

    return {
        "metrics": {
            "total_outstanding_principal": f"{round_money(total_outstanding_principal):.2f}",
            "total_interest_collected": f"{round_money(total_interest_collected):.2f}",
            "accrued_unpaid_interest": f"{round_money(accrued_unpaid_interest):.2f}",
            "overdue_principal": f"{round_money(overdue_principal):.2f}",
            "overdue_interest": f"{round_money(overdue_interest):.2f}",
            "cash_availability": cash_summary["closing_cash"],
            "monthly_collection_efficiency": f"{collection_efficiency:.2f}",
            "monthly_collections": f"{round_money(monthly_collected):.2f}",
            "monthly_disbursement": f"{round_money(monthly_disbursement):.2f}",
        },
        "customer_exposure_ranking": formatted_ranking,
        "multi_loan_customers": multi_loan_customers,
        "portfolio_by_loan_type": portfolio_trends,
    }
