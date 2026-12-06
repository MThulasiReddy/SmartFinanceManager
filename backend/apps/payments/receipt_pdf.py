from decimal import Decimal
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from apps.core.decimal_utils import format_inr, to_decimal


def build_receipt_pdf_bytes(receipt) -> bytes:
    """Generate a clean, professional fintech PDF payment receipt from immutable snapshot_data."""
    data = receipt.snapshot_data or {}
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    # Header bar
    c.setFillColor(colors.HexColor("#0F172A"))
    c.rect(0, height - 34 * mm, width, 34 * mm, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(20 * mm, height - 16 * mm, data.get("business_name", "Smart Money Manager"))
    c.setFont("Helvetica", 10)
    c.drawString(20 * mm, height - 23 * mm, "OFFICIAL PAYMENT RECEIPT")

    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(width - 20 * mm, height - 16 * mm, f"Receipt #{data.get('receipt_number', receipt.receipt_number)}")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 20 * mm, height - 23 * mm, f"Version v{receipt.version} | {data.get('payment_status', 'CONFIRMED')}")

    y = height - 48 * mm

    # Summary Amount Highlight Card
    c.setStrokeColor(colors.HexColor("#E2E8F0"))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.roundRect(20 * mm, y - 22 * mm, width - 40 * mm, 24 * mm, 4, fill=1, stroke=1)

    c.setFillColor(colors.HexColor("#64748B"))
    c.setFont("Helvetica", 9)
    c.drawString(26 * mm, y - 6 * mm, "TOTAL AMOUNT RECEIVED")

    c.setFillColor(colors.HexColor("#16A34A"))
    c.setFont("Helvetica-Bold", 20)
    c.drawString(26 * mm, y - 16 * mm, format_inr(to_decimal(data.get("amount_received"))))

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(width - 26 * mm, y - 8 * mm, f"Date: {data.get('payment_date', '')}")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - 26 * mm, y - 15 * mm, f"Ref: {data.get('payment_reference', '')}")

    y -= 34 * mm

    def draw_row(label: str, value: str, bold: bool = False):
        nonlocal y
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 10)
        c.drawString(22 * mm, y, label)
        c.setFillColor(colors.HexColor("#0F172A"))
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        c.drawRightString(width - 22 * mm, y, str(value or "-"))
        c.setStrokeColor(colors.HexColor("#F1F5F9"))
        c.line(22 * mm, y - 3 * mm, width - 22 * mm, y - 3 * mm)
        y -= 9 * mm

    c.setFillColor(colors.HexColor("#2563EB"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(22 * mm, y, "Customer & Loan Details")
    y -= 7 * mm

    draw_row("Customer Name", data.get("customer_name", ""), bold=True)
    draw_row("Customer ID", data.get("customer_code", ""))
    draw_row("Mobile Number", data.get("customer_mobile", "-") or "-")
    draw_row("Loan ID", data.get("loan_code", ""), bold=True)
    draw_row("Loan Type", data.get("loan_type_display", "-") or "-")
    draw_row("Payment Category", data.get("payment_category", "Payment") or "Payment")
    if data.get("for_months_label"):
        draw_row("Interest Month(s)", data.get("for_months_label"))
    draw_row("Payment Method", data.get("payment_mode", ""))
    draw_row("Transaction Reference", data.get("transaction_reference", "-") or "-")

    y -= 4 * mm
    c.setFillColor(colors.HexColor("#2563EB"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(22 * mm, y, "Payment Breakdown")
    y -= 7 * mm

    if data.get("loan_type") == "FINANCE":
        draw_row("Installment Paid", format_inr(to_decimal(data.get("amount_received"))), bold=True)
        draw_row("Total Repayment Agreed", format_inr(to_decimal(data.get("total_repayment_amount"))))
        draw_row("Total Collected So Far", format_inr(to_decimal(data.get("total_collected"))))
    else:
        draw_row("Principal Component", format_inr(to_decimal(data.get("principal_component"))))
        draw_row("Interest Component", format_inr(to_decimal(data.get("interest_component"))))
        draw_row("Other Agreed Charges", format_inr(to_decimal(data.get("other_charges_component"))))
        draw_row("Total Received", format_inr(to_decimal(data.get("amount_received"))), bold=True)

    y -= 4 * mm
    c.setFillColor(colors.HexColor("#2563EB"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(22 * mm, y, "Remaining Loan Balance (After Payment)")
    y -= 7 * mm

    if data.get("loan_type") == "FINANCE":
        draw_row("Remaining Payable Amount", format_inr(to_decimal(data.get("remaining_payable"))), bold=True)
    else:
        if data.get("original_principal"):
            draw_row("Original Loan Principal", format_inr(to_decimal(data.get("original_principal"))))
        draw_row("Remaining Pending Principal", format_inr(to_decimal(data.get("remaining_principal"))), bold=True)
        if data.get("loan_type") == "INTEREST_BASED" and data.get("monthly_interest_amount") is not None:
            draw_row("Current Monthly Interest", format_inr(to_decimal(data.get("monthly_interest_amount"))))
        draw_row("Pending Interest", format_inr(to_decimal(data.get("remaining_interest"))), bold=True)

    if data.get("notes"):
        y -= 4 * mm
        c.setFillColor(colors.HexColor("#64748B"))
        c.setFont("Helvetica", 9)
        c.drawString(22 * mm, y, f"Notes: {str(data.get('notes'))[:110]}")

    c.setFillColor(colors.HexColor("#94A3B8"))
    c.setFont("Helvetica", 8)
    c.drawCentredString(
        width / 2,
        18 * mm,
        "Generated digitally by Smart Money Manager. Historical receipt versions are preserved for audit accuracy.",
    )

    c.showPage()
    c.save()
    return buffer.getvalue()
