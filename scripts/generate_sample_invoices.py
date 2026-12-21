"""Generate synthetic, entirely fictional test invoices for InvoiceGuard AI.

Creates 8 test PDFs in ``data/sample_invoices/`` and an expected-results
fixture file at ``tests/expected_fixtures.json``.

All supplier names, addresses, invoice numbers, and monetary amounts are
completely fictional.
"""

from __future__ import annotations

import io
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_ROOT / "data" / "sample_invoices"
FIXTURE_PATH = PROJECT_ROOT / "tests" / "expected_fixtures.json"


def _draw_standard_invoice(
    path: Path,
    vendor: str,
    vendor_addr: str,
    invoice_number: str,
    invoice_date: str,
    due_date: str,
    currency_symbol: str,
    items: list[tuple[str, str, str, str]],
    subtotal: str,
    tax_label: str | None,
    tax_amount: str | None,
    grand_total: str,
    note: str = "",
) -> None:
    """Create a clean, structured text-based invoice PDF using ReportLab."""
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    left = 20 * mm
    y = height - 22 * mm

    # Vendor header
    c.setFont("Helvetica-Bold", 16)
    c.setFillColor(colors.HexColor("#1B365D"))
    c.drawString(left, y, vendor)
    y -= 6 * mm

    c.setFont("Helvetica", 9.5)
    c.setFillColor(colors.HexColor("#334155"))
    c.drawString(left, y, vendor_addr)
    y -= 10 * mm

    # Invoice title
    c.setFont("Helvetica-Bold", 14)
    c.setFillColor(colors.black)
    c.drawString(left, y, "TAX INVOICE")
    y -= 8 * mm

    # Metadata block
    c.setFont("Helvetica", 10)
    c.drawString(left, y, f"Bill To: Oakbridge City Council — Accounts Payable (Fictional Demo)")
    y -= 7 * mm

    meta_lines = [
        f"Invoice Number: {invoice_number}" if invoice_number else "Invoice Number:",
        f"Invoice Date: {invoice_date}",
        f"Due Date: {due_date}",
    ]
    for line in meta_lines:
        c.drawString(left, y, line)
        y -= 5.5 * mm

    y -= 5 * mm

    # Line item table (single-line style text underneath as well for clean extraction)
    data = [["Description", "Qty", "Unit Price", "Amount"]]
    for desc, qty, unit_price, amount in items:
        data.append([desc, qty, f"{currency_symbol}{unit_price}", f"{currency_symbol}{amount}"])

    table = Table(data, colWidths=[95 * mm, 20 * mm, 28 * mm, 28 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    _, table_h = table.wrapOn(c, width - 40 * mm, height)
    table.drawOn(c, left, y - table_h)
    y -= table_h + 10 * mm

    # Totals
    c.setFont("Helvetica", 10)
    c.drawRightString(width - 55 * mm, y, "Subtotal:")
    c.drawRightString(width - 20 * mm, y, f"{currency_symbol}{subtotal}")
    y -= 6 * mm

    if tax_label is not None and tax_amount is not None:
        c.drawRightString(width - 55 * mm, y, f"{tax_label}:")
        c.drawRightString(width - 20 * mm, y, f"{currency_symbol}{tax_amount}")
        y -= 7 * mm

    c.setFont("Helvetica-Bold", 11.5)
    c.setFillColor(colors.HexColor("#1B365D"))
    c.drawRightString(width - 55 * mm, y, "Grand Total:")
    c.drawRightString(width - 20 * mm, y, f"{currency_symbol}{grand_total}")
    y -= 12 * mm

    if note:
        c.setFont("Helvetica-Oblique", 8.5)
        c.setFillColor(colors.HexColor("#64748B"))
        c.drawString(left, y, note)

    c.save()


def _create_messy_invoice(path: Path) -> None:
    """TEST 6: Messy formatting, inconsistent spacing, missing tax line."""
    c = canvas.Canvas(str(path), pagesize=A4)
    width, height = A4
    y = height - 25 * mm
    c.setFont("Courier", 10)
    lines = [
        "***  riverstone   signage  works  ***",
        "   unit 4, harbour estate  (fictional vendor)",
        "",
        "   invoice... sort of...",
        "inv#   RSW/2026-99A",
        "date:  12/10/2026      pay by:  11/11/2026",
        "bill to: oakbridge city council",
        "",
        "DESCRIPTION                         QTY    RATE      TOTAL",
        "------------------------------------------------------------",
        "Park noticeboard repair              2     180.00    360.00",
        "Vinyl lettering kit                 3x     45.00     135.00",
        "------------------------------------------------------------",
        "sub-total:                          GBP 495.00",
        "note: vat status not itemized on this draft sheet",
        "total due  :   GBP  594.00",
        "",
        "pls send payment after checking",
    ]
    for line in lines:
        c.drawString(20 * mm, y, line)
        y -= 6 * mm
    c.save()


def _load_font(size: int) -> ImageFont.ImageFont:
    """Load a readable font with safe fallback."""
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def _create_scanned_invoice_pdf(path: Path) -> None:
    """TEST 5: Image-only scanned PDF with NO embedded text layer."""
    rng = random.Random(42)
    img_w, img_h = 1240, 1754
    img = Image.new("RGB", (img_w, img_h), color=(248, 247, 242))
    draw = ImageDraw.Draw(img)

    title_font = _load_font(40)
    heading_font = _load_font(30)
    body_font = _load_font(26)

    y = 90
    draw.text((80, y), "Meadowbrook Electrical Services Ltd", fill=(35, 38, 45), font=title_font)
    y += 58
    draw.text((80, y), "18 Mill Lane, Oakbridge (Fictional Supplier)", fill=(70, 72, 78), font=body_font)
    y += 78
    draw.text((80, y), "INVOICE", fill=(25, 28, 35), font=heading_font)
    y += 55
    draw.text((80, y), "Invoice Number: MES-2026-508", fill=(30, 30, 30), font=body_font)
    y += 42
    draw.text((80, y), "Invoice Date: 2026-10-14", fill=(30, 30, 30), font=body_font)
    y += 42
    draw.text((80, y), "Due Date: 2026-11-13", fill=(30, 30, 30), font=body_font)
    y += 65

    draw.line((80, y, 1140, y), fill=(90, 90, 95), width=2)
    y += 20
    draw.text((80, y), "Description                          Qty    Unit Price    Amount", fill=(25, 25, 25), font=body_font)
    y += 42
    draw.line((80, y, 1140, y), fill=(90, 90, 95), width=2)
    y += 24
    draw.text((80, y), "Town Hall Lamp Inspection             4      85.00        340.00", fill=(35, 35, 35), font=body_font)
    y += 44
    draw.text((80, y), "Emergency Fuse Kit                    2      60.00        120.00", fill=(35, 35, 35), font=body_font)
    y += 68
    draw.line((80, y, 1140, y), fill=(90, 90, 95), width=2)
    y += 28
    draw.text((700, y), "Subtotal:  GBP 460.00", fill=(30, 30, 30), font=body_font)
    y += 44
    draw.text((700, y), "VAT (20%): GBP 92.00", fill=(30, 30, 30), font=body_font)
    y += 48
    draw.text((700, y), "Grand Total: GBP 552.00", fill=(20, 20, 20), font=heading_font)

    # Simulate slight scan rotation and subtle speckle/blur
    img = img.rotate(0.6, resample=Image.Resampling.BICUBIC, fillcolor=(244, 243, 238))
    pixels = img.load()
    for _ in range(3500):
        px = rng.randint(0, img_w - 1)
        py = rng.randint(0, img_h - 1)
        shade = rng.randint(185, 235)
        pixels[px, py] = (shade, shade, shade - 3)
    img = img.filter(ImageFilter.GaussianBlur(radius=0.35))

    # Wrap raster image inside a PDF with NO text layer using PyMuPDF (JPEG-compressed
    # so the sample file stays small and loads quickly on cloud hosting).
    import pymupdf

    img_bytes_io = io.BytesIO()
    img.save(img_bytes_io, format="JPEG", quality=82, optimize=True)
    img_bytes = img_bytes_io.getvalue()

    doc = pymupdf.open()
    page = doc.new_page(width=A4[0], height=A4[1])
    page.insert_image(page.rect, stream=img_bytes)
    doc.save(str(path), deflate=True)
    doc.close()


def generate_all() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)

    # TEST 1: Clean text-based PDF with correct calculations
    _draw_standard_invoice(
        OUT_DIR / "test1_clean_text.pdf",
        vendor="Alderbrook Grounds Care Ltd",
        vendor_addr="12 Willow Park, Oakbridge (Fictional Supplier)",
        invoice_number="AGC-2026-1001",
        invoice_date="2026-10-18",
        due_date="2026-11-17",
        currency_symbol="£",
        items=[
            ("Sports Field Mowing Service", "4", "150.00", "600.00"),
            ("Hedge Trimming North Park", "2", "120.00", "240.00"),
        ],
        subtotal="840.00",
        tax_label="VAT (20%)",
        tax_amount="168.00",
        grand_total="1008.00",
        note="Synthetic test invoice #1 — clean embedded text PDF.",
    )

    # TEST 2: Duplicate matching sample register record #1 (different amount & date!)
    _draw_standard_invoice(
        OUT_DIR / "test2_duplicate.pdf",
        vendor="Greenleaf Parks Maintenance Ltd.",
        vendor_addr="8 Fern Way, Oakbridge (Fictional Supplier)",
        invoice_number="GPM-2026-0142",
        invoice_date="2026-10-20",
        due_date="2026-11-19",
        currency_symbol="£",
        items=[
            ("Lawn Restoration Package", "5", "250.00", "1250.00"),
        ],
        subtotal="1250.00",
        tax_label="VAT (20%)",
        tax_amount="250.00",
        grand_total="1500.00",
        note="Synthetic test invoice #2 — matches register vendor+invoice# with changed amount/date.",
    )

    # TEST 3: Incorrect arithmetic (line item mismatch + subtotal mismatch + grand total mismatch)
    _draw_standard_invoice(
        OUT_DIR / "test3_bad_arithmetic.pdf",
        vendor="Stonebridge Waste Solutions Ltd",
        vendor_addr="45 Quarry Road, Oakbridge (Fictional Supplier)",
        invoice_number="SWS-2026-224",
        invoice_date="2026-10-16",
        due_date="2026-11-15",
        currency_symbol="£",
        items=[
            ("Commercial Bin Collection", "6", "75.00", "490.00"),  # Should be 450.00
            ("Recycling Transfer Fee", "2", "110.00", "220.00"),
        ],
        subtotal="700.00",  # Sum of lines is 710.00
        tax_label="VAT (20%)",
        tax_amount="140.00",
        grand_total="890.00",  # 700 + 140 = 840.00
        note="Synthetic test invoice #3 — contains deliberate arithmetic errors.",
    )

    # TEST 4: Missing invoice number
    _draw_standard_invoice(
        OUT_DIR / "test4_missing_invoice_number.pdf",
        vendor="Westgate Stationery Depot",
        vendor_addr="9 Market Square, Oakbridge (Fictional Supplier)",
        invoice_number="",
        invoice_date="2026-10-19",
        due_date="2026-11-18",
        currency_symbol="£",
        items=[
            ("A4 Recycled Paper Boxes", "10", "22.50", "225.00"),
            ("Printer Toner Cartridges", "3", "65.00", "195.00"),
        ],
        subtotal="420.00",
        tax_label="VAT (20%)",
        tax_amount="84.00",
        grand_total="504.00",
        note="Synthetic test invoice #4 — invoice number intentionally omitted.",
    )

    # TEST 5: Scanned image-only PDF
    _create_scanned_invoice_pdf(OUT_DIR / "test5_scanned_invoice.pdf")

    # TEST 6: Messy formatting / missing tax breakdown
    _create_messy_invoice(OUT_DIR / "test6_messy_formatting.pdf")

    # TEST 7: Multiple line items (5 items) and VAT calculation
    _draw_standard_invoice(
        OUT_DIR / "test7_multi_item_tax.pdf",
        vendor="Highland Civic Engineering Ltd",
        vendor_addr="72 Station Approach, Oakbridge (Fictional Supplier)",
        invoice_number="HCE-2026-7712",
        invoice_date="2026-10-11",
        due_date="2026-11-10",
        currency_symbol="£",
        items=[
            ("Pothole Cold Patch Repair", "8", "95.00", "760.00"),
            ("Traffic Cone Rental", "20", "4.50", "90.00"),
            ("Drain Cover Replacement", "3", "210.00", "630.00"),
            ("Safety Barrier Delivery", "2", "135.00", "270.00"),
            ("Site Inspection Callout", "1.5", "110.00", "165.00"),
        ],
        subtotal="1915.00",
        tax_label="VAT (20%)",
        tax_amount="383.00",
        grand_total="2298.00",
        note="Synthetic test invoice #7 — 5 line items with fractional quantity and 20% VAT.",
    )

    # TEST 8 (bonus edge case): Due date earlier than invoice date + negative amount
    _draw_standard_invoice(
        OUT_DIR / "test8_bad_date_and_negative.pdf",
        vendor="Redhill Facility Cleaners",
        vendor_addr="3 Abbey Street, Oakbridge (Fictional Supplier)",
        invoice_number="RFC-2026-019",
        invoice_date="2026-10-25",
        due_date="2026-10-01",
        currency_symbol="£",
        items=[
            ("Library Deep Cleaning", "1", "300.00", "300.00"),
            ("Disputed Fee Adjustment", "1", "-50.00", "-50.00"),
        ],
        subtotal="250.00",
        tax_label="VAT (20%)",
        tax_amount="50.00",
        grand_total="300.00",
        note="Synthetic test invoice #8 — due date before invoice date and negative line item.",
    )

    fixtures = {
        "test1_clean_text.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Alderbrook Grounds Care Ltd",
            "expected_invoice_number": "AGC-2026-1001",
            "expected_grand_total": "1008.00",
            "expected_line_item_count": 2,
            "expected_status": "CHECKS PASSED",
            "expected_failed_checks": [],
        },
        "test2_duplicate.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Greenleaf Parks Maintenance Ltd.",
            "expected_invoice_number": "GPM-2026-0142",
            "expected_grand_total": "1500.00",
            "expected_line_item_count": 1,
            "expected_status": "MANUAL REVIEW REQUIRED",
            "expected_failed_checks": ["CHECK_11_DUPLICATE"],
        },
        "test3_bad_arithmetic.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Stonebridge Waste Solutions Ltd",
            "expected_invoice_number": "SWS-2026-224",
            "expected_grand_total": "890.00",
            "expected_line_item_count": 2,
            "expected_status": "MANUAL REVIEW REQUIRED",
            "expected_failed_checks": [
                "CHECK_08_LINE_ITEM_MATH",
                "CHECK_09_SUBTOTAL_MATH",
                "CHECK_10_GRAND_TOTAL_MATH",
            ],
        },
        "test4_missing_invoice_number.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Westgate Stationery Depot",
            "expected_invoice_number": "",
            "expected_grand_total": "504.00",
            "expected_line_item_count": 2,
            "expected_status": "MANUAL REVIEW REQUIRED",
            "expected_failed_checks": ["CHECK_02_INVOICE_NUMBER"],
        },
        "test5_scanned_invoice.pdf": {
            "expected_method": "ocr_scanned_pdf_or_unavailable",
            "expected_status": "MANUAL REVIEW REQUIRED",
            "note": "No embedded text layer; triggers OCR fallback when Tesseract is installed.",
        },
        "test6_messy_formatting.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_invoice_number": "RSW/2026-99A",
            "expected_status": "MANUAL REVIEW REQUIRED",
            "note": "Missing itemized tax line must leave grand total math as not_verified.",
        },
        "test7_multi_item_tax.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Highland Civic Engineering Ltd",
            "expected_invoice_number": "HCE-2026-7712",
            "expected_grand_total": "2298.00",
            "expected_line_item_count": 5,
            "expected_status": "CHECKS PASSED",
            "expected_failed_checks": [],
        },
        "test8_bad_date_and_negative.pdf": {
            "expected_method": "embedded_pdf_text",
            "expected_vendor": "Redhill Facility Cleaners",
            "expected_invoice_number": "RFC-2026-019",
            "expected_status": "MANUAL REVIEW REQUIRED",
            "expected_failed_checks": ["CHECK_06_DATE_ORDER", "CHECK_07_NEGATIVE_AMOUNTS"],
        },
    }
    FIXTURE_PATH.write_text(json.dumps(fixtures, indent=2), encoding="utf-8")
    print(f"Generated {len(fixtures)} synthetic invoices in {OUT_DIR}")


if __name__ == "__main__":
    generate_all()
