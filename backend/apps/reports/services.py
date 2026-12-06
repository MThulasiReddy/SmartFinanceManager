"""
Unified Report Generator for Smart Money Manager.
Supports all 10 required reports in JSON, PDF (ReportLab), and Excel (openpyxl) formats.
"""
import datetime
from io import BytesIO

from django.db.models import Sum
from django.utils import timezone
import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from apps.cashbook.models import CashbookEntry
from apps.cashbook.services import compute_cashbook_summary
from apps.core.decimal_utils import ZERO, format_inr, round_money
from apps.customers.models import Customer
from apps.customers.services import compute_customer_portfolio_metrics
from apps.interest.engine import calculate_loan_financial_summary
from apps.loans.models import Loan
from apps.loans.services import refresh_loan_status
from apps.payments.models import Payment
from apps.transactions.models import FinancialTransaction
from apps.trust_score.models import CustomerTrustScore

REPORT_TYPES = {
    "customer": "Customer Report",
    "loan": "Loan Report",
    "payment": "Payment Report",
    "interest_collection": "Interest Collection Report",
    "finance_repayment": "Finance Repayment Report",
    "outstanding_principal": "Outstanding Principal Report",
    "renewal_maturity": "Renewal & Maturity Report",
    "overdue": "Overdue Report",
    "daily_cashbook": "Daily Cashbook Report",
    "monthly_business": "Monthly Business Report",
    "customer_ledger": "Customer Ledger Report",
    "trust_score": "Trust Score Report",
}


def _loan_type_label(loan: Loan) -> str:
    if loan.loan_type == Loan.LoanType.INTEREST_BASED:
        return "Interest-Based Loan"
    if loan.loan_type == Loan.LoanType.FINANCE:
        return "Finance Loan"
    return loan.get_loan_type_display()


def build_report_dataset(
    report_type: str,
    *,
    date_from: str | None = None,
    date_to: str | None = None,
    customer_id: str | None = None,
    loan_id: str | None = None,
) -> dict:
    today = timezone.localdate()
    title = REPORT_TYPES.get(report_type, "Business Report")
    d_from = datetime.date.fromisoformat(date_from) if date_from else None
    d_to = datetime.date.fromisoformat(date_to) if date_to else None

    columns: list[str] = []
    rows: list[list[str]] = []
    summary: dict[str, str] = {}

    if report_type == "customer":
        columns = ["Customer ID", "Name", "Mobile", "Active Loans", "Original Principal", "Principal Repaid", "Outstanding Principal", "Interest Collected", "Trust Score", "Status"]
        qs = Customer.objects.select_related("trust_score").all()
        if customer_id:
            qs = qs.filter(id=customer_id)
        tot_out = ZERO
        for c in qs:
            m = compute_customer_portfolio_metrics(c)
            tot_out += m["outstanding_principal"]
            rows.append([
                c.customer_code,
                c.full_name,
                c.primary_mobile or "-",
                str(m["active_loans_count"]),
                f"{m['total_original_principal']:.2f}",
                f"{m['total_principal_repaid']:.2f}",
                f"{m['outstanding_principal']:.2f}",
                f"{m['total_interest_collected']:.2f}",
                str(m["trust_score"]),
                c.status,
            ])
        summary = {"Total Customers": str(len(rows)), "Total Outstanding Principal": format_inr(tot_out)}

    elif report_type in ("loan", "outstanding_principal", "overdue"):
        columns = ["Loan ID", "Customer", "Type", "Start Date", "Due Date", "Principal", "Principal Repaid", "Outstanding Principal", "Interest / Total", "Collected", "Remaining Payable", "Status"]
        qs = Loan.objects.select_related("customer").all()
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if loan_id:
            qs = qs.filter(id=loan_id)
        if d_from:
            qs = qs.filter(loan_start_date__gte=d_from)
        if d_to:
            qs = qs.filter(loan_start_date__lte=d_to)

        tot_p = ZERO
        tot_out_p = ZERO
        tot_rem = ZERO
        for ln in qs:
            if ln.status not in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
                refresh_loan_status(ln, as_of_date=today)
            s = calculate_loan_financial_summary(ln, as_of_date=today)
            if report_type == "outstanding_principal" and s.outstanding_principal <= ZERO:
                continue
            if report_type == "overdue" and ln.status != Loan.Status.OVERDUE:
                continue
            tot_p += s.original_principal
            tot_out_p += s.outstanding_principal
            tot_rem += s.remaining_payable
            int_or_tot = (
                f"Total ₹{s.total_repayment_amount:.2f}"
                if ln.loan_type == Loan.LoanType.FINANCE
                else f"₹{s.monthly_interest_amount:.2f}/mo"
                if ln.loan_type == Loan.LoanType.INTEREST_BASED
                else f"Int ₹{s.accrued_interest:.2f}"
            )
            status_lbl = "Completed" if (ln.loan_type == Loan.LoanType.FINANCE and ln.status == Loan.Status.CLOSED) else ln.status
            rows.append([
                ln.loan_code,
                f"{ln.customer.full_name} ({ln.customer.customer_code})",
                _loan_type_label(ln),
                ln.loan_start_date.isoformat(),
                ln.due_date.isoformat() if ln.due_date else "-",
                f"{s.original_principal:.2f}",
                f"{s.principal_repaid:.2f}",
                f"{s.outstanding_principal:.2f}",
                int_or_tot,
                f"{s.total_collected:.2f}",
                f"{s.remaining_payable:.2f}",
                f"{status_lbl} (Renewed x{ln.renewal_count})" if ln.renewal_count > 0 else status_lbl,
            ])
        summary = {
            "Loans Listed": str(len(rows)),
            "Original Principal": format_inr(tot_p),
            "Outstanding Principal": format_inr(tot_out_p),
            "Total Remaining Payable": format_inr(tot_rem),
        }

    elif report_type == "renewal_maturity":
        columns = [
            "Loan ID",
            "Customer",
            "Start Date",
            "Orig. Maturity",
            "Current Maturity",
            "Renewals",
            "Outstanding Principal",
            "Monthly Int.",
            "Int. Collected",
            "Pending Int.",
            "Status",
        ]
        qs = Loan.objects.select_related("customer").filter(loan_type=Loan.LoanType.INTEREST_BASED).exclude(status=Loan.Status.CANCELLED)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if loan_id:
            qs = qs.filter(id=loan_id)
        if d_from:
            qs = qs.filter(loan_start_date__gte=d_from)
        if d_to:
            qs = qs.filter(loan_start_date__lte=d_to)

        cnt_active = 0
        cnt_due_soon = 0
        cnt_matured = 0
        cnt_renewed = 0
        tot_out_p = ZERO
        tot_int_col = ZERO
        tot_pend_int = ZERO
        for ln in qs:
            if ln.status not in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
                refresh_loan_status(ln, as_of_date=today)
            s = calculate_loan_financial_summary(ln, as_of_date=today)
            if ln.status in Loan.OPEN_STATUSES:
                cnt_active += 1
            if ln.status == Loan.Status.DUE_SOON:
                cnt_due_soon += 1
            if ln.status == Loan.Status.MATURED:
                cnt_matured += 1
            if ln.is_renewed or ln.renewal_count > 0:
                cnt_renewed += 1
            tot_out_p += s.outstanding_principal
            tot_int_col += s.interest_received
            tot_pend_int += s.outstanding_interest
            rows.append([
                ln.loan_code,
                f"{ln.customer.full_name} ({ln.customer.customer_code})",
                ln.loan_start_date.isoformat(),
                (ln.original_due_date or ln.due_date).isoformat() if (ln.original_due_date or ln.due_date) else "-",
                ln.due_date.isoformat() if ln.due_date else "-",
                str(ln.renewal_count),
                f"{s.outstanding_principal:.2f}",
                f"{s.monthly_interest_amount:.2f}",
                f"{s.interest_received:.2f}",
                f"{s.outstanding_interest:.2f}",
                f"{ln.get_status_display()} (x{ln.renewal_count})" if ln.renewal_count > 0 else ln.get_status_display(),
            ])
        summary = {
            "Active Loans": str(cnt_active),
            "Due Soon": str(cnt_due_soon),
            "Matured": str(cnt_matured),
            "Renewed": str(cnt_renewed),
            "Outstanding Principal": format_inr(tot_out_p),
            "Interest Collected": format_inr(tot_int_col),
            "Pending Interest": format_inr(tot_pend_int),
        }

    elif report_type == "finance_repayment":
        columns = ["Loan ID", "Customer", "Schedule", "Start Date", "Principal Given", "Agreed Profit", "Total Payable", "Total Collected", "Remaining Payable", "Status"]
        qs = Loan.objects.select_related("customer").filter(loan_type=Loan.LoanType.FINANCE)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if loan_id:
            qs = qs.filter(id=loan_id)
        if d_from:
            qs = qs.filter(loan_start_date__gte=d_from)
        if d_to:
            qs = qs.filter(loan_start_date__lte=d_to)

        tot_agreed = ZERO
        tot_collected = ZERO
        tot_remaining = ZERO
        for ln in qs:
            if ln.status not in (Loan.Status.CLOSED, Loan.Status.CANCELLED):
                refresh_loan_status(ln, as_of_date=today)
            s = calculate_loan_financial_summary(ln, as_of_date=today)
            tot_agreed += s.total_repayment_amount
            tot_collected += s.total_collected
            tot_remaining += s.remaining_payable
            rows.append([
                ln.loan_code,
                f"{ln.customer.full_name} ({ln.customer.customer_code})",
                ln.get_repayment_schedule_display(),
                ln.loan_start_date.isoformat(),
                f"{s.original_principal:.2f}",
                f"{s.agreed_interest_amount:.2f}",
                f"{s.total_repayment_amount:.2f}",
                f"{s.total_collected:.2f}",
                f"{s.remaining_payable:.2f}",
                "Completed" if ln.status == Loan.Status.CLOSED else ln.status,
            ])
        summary = {
            "Finance Loans": str(len(rows)),
            "Total Agreed Repayment": format_inr(tot_agreed),
            "Total Collected": format_inr(tot_collected),
            "Total Remaining Payable": format_inr(tot_remaining),
        }

    elif report_type in ("payment", "interest_collection"):
        columns = ["Payment Ref", "Date", "Customer", "Loan ID", "Mode", "Total Received", "Principal", "Interest", "Other", "Status"]
        qs = Payment.objects.select_related("customer", "loan").filter(status=Payment.Status.CONFIRMED)
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if loan_id:
            qs = qs.filter(loan_id=loan_id)
        if d_from:
            qs = qs.filter(payment_date__gte=d_from)
        if d_to:
            qs = qs.filter(payment_date__lte=d_to)
        if report_type == "interest_collection":
            qs = qs.filter(interest_component__gt=ZERO)

        tot_recv = ZERO
        tot_p = ZERO
        tot_i = ZERO
        for p in qs.order_by("-payment_date"):
            tot_recv += p.total_amount
            tot_p += p.principal_component
            tot_i += p.interest_component
            rows.append([
                p.payment_reference,
                p.payment_date.isoformat(),
                f"{p.customer.full_name} ({p.customer.customer_code})",
                p.loan.loan_code,
                p.payment_mode,
                f"{p.total_amount:.2f}",
                f"{p.principal_component:.2f}",
                f"{p.interest_component:.2f}",
                f"{p.other_charges_component:.2f}",
                p.status,
            ])
        summary = {
            "Payments Count": str(len(rows)),
            "Total Collected": format_inr(tot_recv),
            "Principal Returned": format_inr(tot_p),
            "Interest Income": format_inr(tot_i),
        }

    elif report_type == "daily_cashbook":
        eff_from = d_from or today
        eff_to = d_to or eff_from
        cb = compute_cashbook_summary(date_from=eff_from, date_to=eff_to)
        columns = ["Date", "Entry Type", "Direction", "Mode", "Customer", "Loan", "Description", "Amount"]
        entries = CashbookEntry.objects.select_related("customer", "loan").filter(
            entry_date__gte=eff_from,
            entry_date__lte=eff_to,
            is_reversed=False,
        ).order_by("entry_date", "created_at")
        for e in entries:
            rows.append([
                e.entry_date.isoformat(),
                e.get_entry_type_display(),
                e.flow_direction,
                e.payment_mode,
                e.customer.full_name if e.customer else "-",
                e.loan.loan_code if e.loan else "-",
                e.description,
                f"{e.amount:.2f}",
            ])
        summary = {
            "Opening Cash": format_inr(cb["opening_cash"]),
            "New Loans Given": format_inr(cb["new_loans_given"]),
            "Principal Received": format_inr(cb["principal_received"]),
            "Interest Received": format_inr(cb["interest_received"]),
            "Closing Cash": format_inr(cb["closing_cash"]),
        }

    elif report_type == "monthly_business":
        eff_from = d_from or today.replace(day=1)
        eff_to = d_to or today
        columns = ["Month", "Loans Disbursed", "Principal Collected", "Interest Collected", "Total Collections", "Net Flow"]
        txns = FinancialTransaction.objects.filter(transaction_date__gte=eff_from, transaction_date__lte=eff_to)
        month_map = {}
        for t in txns.order_by("transaction_date"):
            mkey = t.transaction_date.strftime("%Y-%m")
            b = month_map.setdefault(mkey, {"disb": ZERO, "prin": ZERO, "intr": ZERO})
            if t.transaction_type == FinancialTransaction.TransactionType.LOAN_DISBURSEMENT:
                b["disb"] += t.principal_delta
            elif t.transaction_type in (FinancialTransaction.TransactionType.PRINCIPAL_REPAYMENT, FinancialTransaction.TransactionType.PAYMENT_REVERSAL):
                b["prin"] -= t.principal_delta
            if t.transaction_type in (FinancialTransaction.TransactionType.INTEREST_PAYMENT, FinancialTransaction.TransactionType.PAYMENT_REVERSAL):
                b["intr"] -= t.interest_delta
        for mkey in sorted(month_map.keys()):
            b = month_map[mkey]
            tot_col = b["prin"] + b["intr"]
            net = tot_col - b["disb"]
            rows.append([
                mkey,
                f"{round_money(b['disb']):.2f}",
                f"{round_money(b['prin']):.2f}",
                f"{round_money(b['intr']):.2f}",
                f"{round_money(tot_col):.2f}",
                f"{round_money(net):.2f}",
            ])
        summary = {
            "Period": f"{eff_from.isoformat()} to {eff_to.isoformat()}",
            "Months Covered": str(len(rows)),
        }

    elif report_type == "customer_ledger":
        columns = ["Date", "Txn ID", "Customer", "Loan ID", "Type", "Description", "Debit", "Credit"]
        qs = FinancialTransaction.objects.select_related("customer", "loan").order_by("transaction_date", "created_at")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        if loan_id:
            qs = qs.filter(loan_id=loan_id)
        if d_from:
            qs = qs.filter(transaction_date__gte=d_from)
        if d_to:
            qs = qs.filter(transaction_date__lte=d_to)
        tot_d = ZERO
        tot_c = ZERO
        for t in qs:
            tot_d += t.debit_amount
            tot_c += t.credit_amount
            rows.append([
                t.transaction_date.isoformat(),
                t.transaction_code,
                f"{t.customer.full_name} ({t.customer.customer_code})",
                t.loan.loan_code if t.loan else "-",
                t.get_transaction_type_display(),
                t.description,
                f"{t.debit_amount:.2f}" if t.debit_amount > ZERO else "-",
                f"{t.credit_amount:.2f}" if t.credit_amount > ZERO else "-",
            ])
        summary = {
            "Transactions": str(len(rows)),
            "Total Debit": format_inr(tot_d),
            "Total Credit": format_inr(tot_c),
        }

    elif report_type == "trust_score":
        columns = ["Customer ID", "Customer Name", "Mobile", "Trust Score", "Category", "On-Time %", "Avg Delay (Days)", "Closed Loans", "Partial", "Late", "Missed"]
        qs = CustomerTrustScore.objects.select_related("customer").order_by("-score")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        for ts in qs:
            rows.append([
                ts.customer.customer_code,
                ts.customer.full_name,
                ts.customer.primary_mobile or "-",
                str(ts.score),
                ts.get_category_display(),
                f"{ts.on_time_ratio:.2f}%",
                f"{ts.average_delay_days:.2f}",
                str(ts.completed_loans_count),
                str(ts.partial_payments_count),
                str(ts.late_payments_count),
                str(ts.missed_payments_count),
            ])
        summary = {"Customers Scored": str(len(rows))}

    return {
        "report_type": report_type,
        "title": title,
        "generated_at": timezone.localtime().strftime("%Y-%m-%d %H:%M"),
        "columns": columns,
        "rows": rows,
        "summary": summary,
    }


def render_report_excel(dataset: dict) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = dataset["title"][:31]
    ws.append([dataset["title"], f"Generated: {dataset['generated_at']}"])
    ws["A1"].font = Font(bold=True, size=14)
    if dataset["summary"]:
        ws.append([f"{k}: {v}" for k, v in dataset["summary"].items()])
    ws.append([])
    ws.append(dataset["columns"])
    header_row = ws.max_row
    for cell in ws[header_row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    for r in dataset["rows"]:
        ws.append(r)

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(40, max(12, max_len + 3))

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render_report_pdf(dataset: dict) -> bytes:
    buf = BytesIO()
    pagesize = landscape(A4) if len(dataset["columns"]) > 7 else A4
    c = canvas.Canvas(buf, pagesize=pagesize)
    w, h = pagesize

    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(0, h - 24 * mm, w, 24 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(12 * mm, h - 12 * mm, f"Smart Money Manager — {dataset['title']}")
    c.setFont("Helvetica", 8.5)
    c.drawString(12 * mm, h - 18 * mm, f"Generated: {dataset['generated_at']}")

    y = h - 32 * mm
    if dataset["summary"]:
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold", 8.5)
        summary_line = "   |   ".join(f"{k}: {v}" for k, v in dataset["summary"].items())
        c.drawString(12 * mm, y, summary_line[:140])
        y -= 8 * mm

    cols = dataset["columns"]
    usable_w = w - 24 * mm
    col_w = usable_w / max(1, len(cols))

    def draw_header(curr_y):
        c.setFillColor(colors.HexColor("#2563EB"))
        c.rect(12 * mm, curr_y - 2 * mm, usable_w, 7 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 7.5)
        for idx, col_name in enumerate(cols):
            c.drawString(13 * mm + idx * col_w, curr_y, str(col_name)[:18])
        return curr_y - 7 * mm

    y = draw_header(y)
    c.setFont("Helvetica", 7.5)
    for row_idx, row in enumerate(dataset["rows"]):
        if y < 16 * mm:
            c.showPage()
            y = h - 18 * mm
            y = draw_header(y)
            c.setFont("Helvetica", 7.5)
        if row_idx % 2 == 1:
            c.setFillColor(colors.HexColor("#F8FAFC"))
            c.rect(12 * mm, y - 1.5 * mm, usable_w, 5.5 * mm, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#0F172A"))
        for idx, val in enumerate(row):
            c.drawString(13 * mm + idx * col_w, y, str(val)[:22])
        y -= 5.5 * mm

    c.showPage()
    c.save()
    return buf.getvalue()
