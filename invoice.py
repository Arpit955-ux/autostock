from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
from reportlab.lib.enums import TA_CENTER, TA_RIGHT, TA_LEFT
import io
from datetime import datetime

def generate_invoice(sale, customer=None, invoice_no=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4,
                            rightMargin=15*mm, leftMargin=15*mm,
                            topMargin=15*mm, bottomMargin=15*mm)

    styles = getSampleStyleSheet()
    elements = []

    # ── Header ────────────────────────────────────────────────────────────────
    header_style = ParagraphStyle("header", fontSize=22, fontName="Helvetica-Bold",
                                  textColor=colors.HexColor("#FF4B4B"), alignment=TA_LEFT)
    sub_style    = ParagraphStyle("sub", fontSize=9, fontName="Helvetica",
                                  textColor=colors.grey, alignment=TA_LEFT)
    right_style  = ParagraphStyle("right", fontSize=9, fontName="Helvetica", alignment=TA_RIGHT)
    bold_style   = ParagraphStyle("bold", fontSize=10, fontName="Helvetica-Bold")
    normal_style = ParagraphStyle("normal", fontSize=9, fontName="Helvetica")

    inv_no   = invoice_no or f"INV-{datetime.now().strftime('%Y%m%d%H%M%S')}"
    inv_date = datetime.now().strftime("%d %B %Y")

    header_data = [
        [Paragraph("🚗 AutoStock", header_style),
         Paragraph(f"<b>INVOICE</b><br/># {inv_no}<br/>Date: {inv_date}", right_style)]
    ]
    header_table = Table(header_data, colWidths=[95*mm, 85*mm])
    header_table.setStyle(TableStyle([("VALIGN", (0,0), (-1,-1), "TOP")]))
    elements.append(header_table)
    elements.append(Paragraph("Vehicle & Parts Inventory", sub_style))
    elements.append(Spacer(1, 4*mm))
    elements.append(HRFlowable(width="100%", thickness=1.5, color=colors.HexColor("#FF4B4B")))
    elements.append(Spacer(1, 4*mm))

    # ── Bill To ───────────────────────────────────────────────────────────────
    if customer:
        bill_data = [[
            Paragraph("<b>Bill To:</b>", bold_style),
            Paragraph("", normal_style)
        ],[
            Paragraph(customer.get("name","—"), bold_style),
            Paragraph("", normal_style)
        ],[
            Paragraph(customer.get("phone",""), normal_style),
            Paragraph("", normal_style)
        ],[
            Paragraph(customer.get("email",""), normal_style),
            Paragraph("", normal_style)
        ],[
            Paragraph(customer.get("address",""), normal_style),
            Paragraph("", normal_style)
        ]]
        bill_table = Table(bill_data, colWidths=[95*mm, 85*mm])
        bill_table.setStyle(TableStyle([("VALIGN",(0,0),(-1,-1),"TOP")]))
        elements.append(bill_table)
        elements.append(Spacer(1, 4*mm))

    # ── Items table ───────────────────────────────────────────────────────────
    table_data = [["Item", "Type", "Qty", "Unit Price (₹)", "Total (₹)"]]
    table_data.append([
        sale["name"],
        sale["type"],
        str(sale["qty"]),
        f"₹{sale['price']:,.0f}",
        f"₹{sale['total']:,.0f}"
    ])

    col_widths = [70*mm, 25*mm, 15*mm, 35*mm, 35*mm]
    item_table = Table(table_data, colWidths=col_widths)
    item_table.setStyle(TableStyle([
        ("BACKGROUND",   (0,0), (-1,0),  colors.HexColor("#FF4B4B")),
        ("TEXTCOLOR",    (0,0), (-1,0),  colors.white),
        ("FONTNAME",     (0,0), (-1,0),  "Helvetica-Bold"),
        ("FONTSIZE",     (0,0), (-1,0),  9),
        ("ALIGN",        (2,0), (-1,-1), "RIGHT"),
        ("ALIGN",        (0,0), (1,-1),  "LEFT"),
        ("FONTNAME",     (0,1), (-1,-1), "Helvetica"),
        ("FONTSIZE",     (0,1), (-1,-1), 9),
        ("ROWBACKGROUNDS",(0,1),(-1,-1), [colors.white, colors.HexColor("#FFF5F5")]),
        ("GRID",         (0,0), (-1,-1), 0.5, colors.HexColor("#DDDDDD")),
        ("TOPPADDING",   (0,0), (-1,-1), 5),
        ("BOTTOMPADDING",(0,0), (-1,-1), 5),
    ]))
    elements.append(item_table)
    elements.append(Spacer(1, 4*mm))

    # ── Total ─────────────────────────────────────────────────────────────────
    total_data = [
        ["", "Subtotal:", f"₹{sale['total']:,.0f}"],
        ["", "Tax (0%):", "₹0"],
        ["", "Grand Total:", f"₹{sale['total']:,.0f}"],
    ]
    total_table = Table(total_data, colWidths=[95*mm, 40*mm, 45*mm])
    total_table.setStyle(TableStyle([
        ("ALIGN",       (1,0), (-1,-1), "RIGHT"),
        ("FONTNAME",    (0,0), (-1,-1), "Helvetica"),
        ("FONTSIZE",    (0,0), (-1,-1), 9),
        ("FONTNAME",    (1,2), (-1,2),  "Helvetica-Bold"),
        ("FONTSIZE",    (1,2), (-1,2),  11),
        ("TEXTCOLOR",   (1,2), (-1,2),  colors.HexColor("#FF4B4B")),
        ("LINEABOVE",   (1,2), (-1,2),  1, colors.HexColor("#FF4B4B")),
        ("TOPPADDING",  (0,0), (-1,-1), 3),
        ("BOTTOMPADDING",(0,0),(-1,-1), 3),
    ]))
    elements.append(total_table)
    elements.append(Spacer(1, 8*mm))
    elements.append(HRFlowable(width="100%", thickness=0.5, color=colors.grey))
    elements.append(Spacer(1, 3*mm))

    # ── Footer ────────────────────────────────────────────────────────────────
    footer_style = ParagraphStyle("footer", fontSize=8, fontName="Helvetica",
                                  textColor=colors.grey, alignment=TA_CENTER)
    elements.append(Paragraph("Thank you for your business! | AutoStock Inventory Manager", footer_style))

    doc.build(elements)
    buffer.seek(0)
    return buffer
