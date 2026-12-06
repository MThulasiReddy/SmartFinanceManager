from io import BytesIO
from django.http import HttpResponse
import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from apps.core.decimal_utils import ZERO, format_inr
from apps.transactions.models import FinancialTransaction


def build_customer_ledger_rows(customer, date_from=None, date_to=None, loan_id=None, txn_type=None):
    qs = FinancialTransaction.objects.select_related("loan").filter(customer=customer).order_by(
        "transaction_date", "created_at"
    )
    if date_from:
        qs = qs.filter(transaction_date__gte=date_from)
    if date_to:
        qs = qs.filter(transaction_date__lte=date_to)
    if loan_id:
        qs = qs.filter(loan_id=loan_id)
    if txn_type:
        qs = qs.filter(transaction_type=txn_type)

    running = ZERO
    rows = []
    for txn in qs:
        running = running + txn.debit_amount - txn.credit_amount
        rows.append(
            {
                "id": str(txn.id),
                "transaction_code": txn.transaction_code,
                "date": txn.transaction_date.isoformat(),
                "description": txn.description,
                "loan_id": str(txn.loan_id) if txn.loan_id else None,
                "loan_code": txn.loan.loan_code if txn.loan else "-",
                "transaction_type": txn.transaction_type,
                "transaction_type_display": txn.get_transaction_type_display(),
                "payment_mode": txn.payment_mode or "-",
                "debit": f"{txn.debit_amount:.2f}" if txn.debit_amount > ZERO else None,
                "credit": f"{txn.credit_amount:.2f}" if txn.credit_amount > ZERO else None,
                "running_balance": f"{running:.2f}",
                "is_reversal": txn.is_reversal,
            }
        )
    return rows


def render_customer_ledger_response(customer, rows: list[dict], export_format: str = "pdf") -> HttpResponse:
    fmt = (export_format or "pdf").lower()
    if fmt == "xlsx":
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Customer Ledger"
        ws.append(["Customer", f"{customer.full_name} ({customer.customer_code})", "Mobile", customer.primary_mobile])
        ws.append([])
        headers = ["Date", "Txn ID", "Loan ID", "Description", "Mode", "Debit (₹)", "Credit (₹)", "Balance (₹)"]
        ws.append(headers)
        for cell in ws[3]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        for r in rows:
            ws.append([
                r["date"],
                r["transaction_code"],
                r["loan_code"],
                r["description"],
                r["payment_mode"],
                float(r["debit"]) if r["debit"] else "",
                float(r["credit"]) if r["credit"] else "",
                float(r["running_balance"]),
            ])
        buf = BytesIO()
        wb.save(buf)
        resp = HttpResponse(
            buf.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp["Content-Disposition"] = f'attachment; filename="{customer.customer_code}_ledger.xlsx"'
        return resp

    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(0, h - 28 * mm, w, 28 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(16 * mm, h - 13 * mm, f"Customer Financial Ledger — {customer.full_name}")
    c.setFont("Helvetica", 9)
    c.drawString(16 * mm, h - 20 * mm, f"ID: {customer.customer_code} | Mobile: {customer.primary_mobile or '-'}")

    y = h - 38 * mm
    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(14 * mm, y, "Date")
    c.drawString(36 * mm, y, "Loan")
    c.drawString(54 * mm, y, "Description")
    c.drawRightString(148 * mm, y, "Debit")
    c.drawRightString(172 * mm, y, "Credit")
    c.drawRightString(196 * mm, y, "Balance")
    y -= 4 * mm
    c.line(14 * mm, y, 196 * mm, y)
    y -= 5 * mm

    c.setFont("Helvetica", 8)
    for r in rows:
        if y < 20 * mm:
            c.showPage()
            y = h - 20 * mm
            c.setFont("Helvetica", 8)
        c.drawString(14 * mm, y, r["date"])
        c.drawString(36 * mm, y, r["loan_code"])
        c.drawString(54 * mm, y, (r["description"] or "")[:45])
        c.drawRightString(148 * mm, y, format_inr(r["debit"]) if r["debit"] else "-")
        c.drawRightString(172 * mm, y, format_inr(r["credit"]) if r["credit"] else "-")
        c.drawRightString(196 * mm, y, format_inr(r["running_balance"]))
        y -= 5.5 * mm

    c.showPage()
    c.save()
    resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{customer.customer_code}_ledger.pdf"'
    return resp
