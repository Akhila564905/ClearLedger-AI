"""InvoiceGuard AI — Guided Human-in-the-Loop Invoice Review Application.

Uses PyMuPDF for embedded PDF text, Tesseract OCR for scanned PDFs/images,
deterministic rule-based parsing (NOT an LLM), Decimal validation, and a
local SQLite demonstration invoice register.

No invoice is ever automatically approved or paid.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional

import pandas as pd
import streamlit as st

from src.duplicate_checker import DEFAULT_DB_PATH, InvoiceRegister
from src.extractor import (
    MAX_FILE_SIZE_BYTES,
    check_tesseract_available,
    extract_text_from_document,
    render_document_preview,
)
from src.models import (
    CHECK_FAILED,
    CHECK_NOT_VERIFIED,
    CHECK_PASSED,
    ExtractionResult,
    InvoiceData,
    LineItem,
    STATUS_CHECKS_PASSED,
    STATUS_MANUAL_REVIEW,
    STATUS_REVIEWED_BY_CLERK,
    ValidationIssue,
)
from src.parser import parse_decimal_amount, parse_invoice_text
from src.validator import DEFAULT_CURRENCY_TOLERANCE, validate_invoice

PROJECT_ROOT = Path(__file__).resolve().parent
SAMPLE_INVOICES_DIR = PROJECT_ROOT / "data" / "sample_invoices"

# Friendly demo invoice catalog (runs through the exact same real pipeline as uploads)
DEMO_CATALOG = [
    {
        "label": "1. Clean Invoice",
        "filename": "test1_clean_text.pdf",
        "summary": "Text-based PDF with valid fields and exact calculations. Expect: Checks Passed.",
    },
    {
        "label": "2. Possible Duplicate",
        "filename": "test2_duplicate.pdf",
        "summary": "Matches a sample register record by vendor + invoice number with a changed date and amount.",
    },
    {
        "label": "3. Incorrect Total",
        "filename": "test3_bad_arithmetic.pdf",
        "summary": "Contains deliberate line-item, subtotal, and grand-total calculation errors.",
    },
    {
        "label": "4. Missing Invoice Number",
        "filename": "test4_missing_invoice_number.pdf",
        "summary": "Invoice number is blank — tests missing-field highlighting and manual correction.",
    },
    {
        "label": "5. Scanned Invoice",
        "filename": "test5_scanned_invoice.pdf",
        "summary": "Image-only PDF with no text layer — tests OCR fallback (or honest missing-OCR notice).",
    },
    {
        "label": "6. Messy Invoice",
        "filename": "test6_messy_formatting.pdf",
        "summary": "Inconsistent layout without an itemized tax line — grand total stays Not Verified.",
    },
    {
        "label": "7. Multiple Line Items",
        "filename": "test7_multi_item_tax.pdf",
        "summary": "Five line items (including fractional quantity 1.5) and 20% VAT verification.",
    },
    {
        "label": "8. Bad Date & Negative Line",
        "filename": "test8_bad_date_and_negative.pdf",
        "summary": "Due date earlier than invoice date plus a negative fee adjustment (£-50.00).",
    },
]

# Plain-language guidance for each validation check (what / why / what to check)
CHECK_GUIDANCE: dict[str, dict[str, str]] = {
    "CHECK_01_VENDOR": {
        "friendly_title": "Missing Information — Vendor Name",
        "why": "Without the supplier name, we cannot match the invoice to the right vendor or check for duplicates.",
        "action": "Check the top of the original invoice, enter the vendor name in Review Details, and re-run checks.",
    },
    "CHECK_02_INVOICE_NUMBER": {
        "friendly_title": "Missing Information — Invoice Number",
        "why": "Duplicate detection relies on the invoice number. Paying without it risks double payment.",
        "action": "Read the invoice number from the original document and enter it in Review Details (or request a corrected invoice).",
    },
    "CHECK_03_INVOICE_DATE": {
        "friendly_title": "Missing Information — Invoice Date",
        "why": "The issue date controls payment terms, reporting periods, and duplicate comparisons.",
        "action": "Find the invoice issue date on the original document and add it before completing review.",
    },
    "CHECK_04_GRAND_TOTAL": {
        "friendly_title": "Missing Information — Grand Total",
        "why": "We cannot verify the payable amount or catch overbilling if the grand total is missing.",
        "action": "Enter the exact total payable from the original invoice and re-run checks.",
    },
    "CHECK_05_INVALID_DATES": {
        "friendly_title": "Invalid or Unrecognized Date",
        "why": "An unreadable or impossible calendar date (such as 32/13/2026) may point to an OCR typo or data issue.",
        "action": "Verify the date format on the original invoice and enter a valid date (e.g., YYYY-MM-DD or DD/MM/YYYY).",
    },
    "CHECK_06_DATE_ORDER": {
        "friendly_title": "Date Order Problem",
        "why": "A due date earlier than the invoice date can cause incorrect late-payment handling or indicates a date error.",
        "action": "Compare both dates against the original invoice and confirm terms with the supplier if accurate.",
    },
    "CHECK_07_NEGATIVE_AMOUNTS": {
        "friendly_title": "Negative or Invalid Amount",
        "why": "Negative prices or totals may be a credit note, a disputed fee adjustment, or a parsing error.",
        "action": "Confirm on the original document whether this item is an authorized credit or adjustment before proceeding.",
    },
    "CHECK_08_LINE_ITEM_MATH": {
        "friendly_title": "Calculation Mismatch — Line Item",
        "why": "Quantity multiplied by unit price should equal the line amount. Differences may indicate overbilling or OCR errors.",
        "action": "Compare the quantity, unit price, and line total against the original invoice preview and recalculate.",
    },
    "CHECK_09_SUBTOTAL_MATH": {
        "friendly_title": "Calculation Mismatch — Subtotal",
        "why": "The sum of line items should match the subtotal so hidden charges or missing lines are caught.",
        "action": "Check whether a line item, discount, or fee was missed during extraction and update the table if needed.",
    },
    "CHECK_10_GRAND_TOTAL_MATH": {
        "friendly_title": "Calculation Mismatch — Grand Total",
        "why": "Subtotal plus tax should equal the grand total. Missing tax is never assumed to be zero.",
        "action": "Verify the tax/VAT breakdown and final total on the original invoice, then re-run checks.",
    },
    "CHECK_11_DUPLICATE": {
        "friendly_title": "Possible Duplicate Invoice",
        "why": "This vendor and invoice number match an existing record in the local demonstration invoice register. Paying twice is a major financial loss risk.",
        "action": "Compare both invoices side-by-side (including date, amount, and work description) before proceeding.",
    },
    "CHECK_12_EXTRACTION": {
        "friendly_title": "Document Readability Check",
        "why": "Unreadable, blank, or low-quality scans can hide errors or produce wrong values.",
        "action": "Inspect the original invoice preview carefully and enter or verify every field manually.",
    },
}


def _apply_styles() -> None:
    """Apply minimal, high-contrast CSS that complements Streamlit's native theme."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1180px;
        }
        .ig-hero {
            background: linear-gradient(135deg, #142C4C 0%, #1E4273 100%);
            color: #FFFFFF;
            padding: 1.5rem 1.75rem;
            border-radius: 10px;
            margin-bottom: 1.1rem;
        }
        .ig-hero h1 {
            color: #FFFFFF;
            margin: 0;
            font-size: 1.9rem;
            letter-spacing: -0.02em;
        }
        .ig-hero .subtitle {
            color: #DBEAFE;
            font-size: 1.05rem;
            margin: 0.3rem 0 0.45rem 0;
            font-weight: 500;
        }
        .ig-hero .desc {
            color: #E2E8F0;
            font-size: 0.94rem;
            margin: 0;
        }
        .ig-pill {
            display: inline-block;
            background: rgba(255, 255, 255, 0.14);
            color: #F8FAFC;
            padding: 0.22rem 0.65rem;
            border-radius: 999px;
            font-size: 0.78rem;
            margin-top: 0.7rem;
            border: 1px solid rgba(255, 255, 255, 0.22);
        }
        .ig-stepper {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 0.6rem;
            margin: 0.6rem 0 1.25rem 0;
        }
        @media (max-width: 720px) {
            .ig-stepper {
                grid-template-columns: repeat(2, 1fr);
            }
        }
        .ig-step {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 8px;
            padding: 0.6rem 0.8rem;
            font-size: 0.84rem;
            color: #64748B;
        }
        .ig-step.active {
            border-color: #142C4C;
            background: #EFF6FF;
            color: #142C4C;
            font-weight: 600;
        }
        .ig-step.done {
            border-color: #157347;
            background: #ECFDF3;
            color: #157347;
            font-weight: 600;
        }
        .ig-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 1.05rem 1.2rem;
            margin-bottom: 0.85rem;
        }
        .ig-status {
            border-radius: 10px;
            padding: 1rem 1.25rem;
            margin: 0.75rem 0 1rem 0;
            border-left: 6px solid;
        }
        .ig-status-passed {
            background: #ECFDF3;
            border-color: #157347;
            color: #0F5132;
        }
        .ig-status-review {
            background: #FFF8EB;
            border-color: #A16207;
            color: #713F12;
        }
        .ig-status-critical {
            background: #FEF2F2;
            border-color: #B42318;
            color: #7A271A;
        }
        .ig-status-reviewed {
            background: #EFF6FF;
            border-color: #142C4C;
            color: #142C4C;
        }
        .ig-status-title {
            font-size: 1.12rem;
            font-weight: 700;
            margin-bottom: 0.2rem;
        }
        .ig-issue {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-left: 5px solid #94A3B8;
            border-radius: 8px;
            padding: 0.8rem 1rem;
            margin-bottom: 0.6rem;
            font-size: 0.91rem;
            color: #1E293B;
        }
        .ig-issue.critical { border-left-color: #B42318; background: #FEF6F6; }
        .ig-issue.warning { border-left-color: #A16207; background: #FFFBEB; }
        .ig-issue.passed { border-left-color: #157347; background: #F4FBF6; }
        .ig-missing-hint {
            color: #A16207;
            font-size: 0.8rem;
            margin-top: -0.5rem;
            margin-bottom: 0.5rem;
            font-weight: 500;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _get_register() -> InvoiceRegister:
    return InvoiceRegister(db_path=DEFAULT_DB_PATH)


def _init_session_state() -> None:
    defaults = {
        "loaded_file_key": None,
        "loaded_filename": "",
        "loaded_file_bytes": None,
        "is_demo_file": False,
        "demo_summary": "",
        "extraction": None,
        "initial_invoice": None,
        "invoice_data": None,
        "line_items_df": None,
        "editor_version": 0,
        "clerk_edits": [],
        "reviewed_by_clerk": False,
        "reviewed_at": "",
        "clerk_note": "",
        "saved_to_register": False,
        "saved_record_id": None,
        "preview_bytes": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _clear_workspace() -> None:
    """Reset the active invoice review without resetting the SQLite register."""
    st.session_state["loaded_file_key"] = None
    st.session_state["loaded_filename"] = ""
    st.session_state["loaded_file_bytes"] = None
    st.session_state["is_demo_file"] = False
    st.session_state["demo_summary"] = ""
    st.session_state["extraction"] = None
    st.session_state["initial_invoice"] = None
    st.session_state["invoice_data"] = None
    st.session_state["line_items_df"] = None
    st.session_state["clerk_edits"] = []
    st.session_state["reviewed_by_clerk"] = False
    st.session_state["reviewed_at"] = ""
    st.session_state["clerk_note"] = ""
    st.session_state["saved_to_register"] = False
    st.session_state["saved_record_id"] = None
    st.session_state["preview_bytes"] = None


def _line_items_to_df(items: list[LineItem]) -> pd.DataFrame:
    rows = [
        {
            "Description": item.description,
            "Quantity": "" if item.quantity is None else str(item.quantity),
            "Unit Price": "" if item.unit_price is None else f"{item.unit_price:.2f}",
            "Amount": "" if item.amount is None else f"{item.amount:.2f}",
        }
        for item in items
    ]
    if not rows:
        return pd.DataFrame(columns=["Description", "Quantity", "Unit Price", "Amount"])
    return pd.DataFrame(rows)


def _df_to_line_items(df: pd.DataFrame) -> list[LineItem]:
    items: list[LineItem] = []
    if df is None or df.empty:
        return items
    for _, row in df.iterrows():
        desc = "" if pd.isna(row.get("Description")) else str(row.get("Description", "")).strip()
        qty_raw = "" if pd.isna(row.get("Quantity")) else str(row.get("Quantity", "")).strip()
        unit_raw = "" if pd.isna(row.get("Unit Price")) else str(row.get("Unit Price", "")).strip()
        amt_raw = "" if pd.isna(row.get("Amount")) else str(row.get("Amount", "")).strip()
        if not any([desc, qty_raw, unit_raw, amt_raw]):
            continue
        items.append(
            LineItem(
                description=desc,
                quantity=parse_decimal_amount(qty_raw),
                unit_price=parse_decimal_amount(unit_raw),
                amount=parse_decimal_amount(amt_raw),
            )
        )
    return items


def _fmt_decimal_input(value: Optional[Decimal]) -> str:
    return "" if value is None else f"{value:.2f}"


def _diff_invoice_fields(before: InvoiceData, after: InvoiceData) -> list[str]:
    """Summarize which fields a clerk modified relative to initial extraction."""
    changes: list[str] = []
    pairs = [
        ("Vendor Name", before.vendor_name, after.vendor_name),
        ("Invoice Number", before.invoice_number, after.invoice_number),
        ("Invoice Date", before.invoice_date, after.invoice_date),
        ("Due Date", before.due_date, after.due_date),
        ("Currency", before.currency, after.currency),
        ("Subtotal", _fmt_decimal_input(before.subtotal), _fmt_decimal_input(after.subtotal)),
        ("Tax / VAT", _fmt_decimal_input(before.tax_amount), _fmt_decimal_input(after.tax_amount)),
        ("Grand Total", _fmt_decimal_input(before.grand_total), _fmt_decimal_input(after.grand_total)),
    ]
    for label, old_val, new_val in pairs:
        if (old_val or "").strip() != (new_val or "").strip():
            changes.append(f"{label}: '{old_val or 'blank'}' → '{new_val or 'blank'}'")

    if len(before.line_items) != len(after.line_items):
        changes.append(f"Line items count: {len(before.line_items)} → {len(after.line_items)}")
    else:
        for idx, (b_item, a_item) in enumerate(zip(before.line_items, after.line_items), start=1):
            b_tuple = (
                b_item.description,
                "" if b_item.quantity is None else str(b_item.quantity),
                _fmt_decimal_input(b_item.unit_price),
                _fmt_decimal_input(b_item.amount),
            )
            a_tuple = (
                a_item.description,
                "" if a_item.quantity is None else str(a_item.quantity),
                _fmt_decimal_input(a_item.unit_price),
                _fmt_decimal_input(a_item.amount),
            )
            if b_tuple != a_tuple:
                changes.append(f"Line item #{idx} updated")
    return changes


def _process_document(
    filename: str,
    file_bytes: bytes,
    source_key: str,
    is_demo: bool = False,
    demo_summary: str = "",
) -> None:
    """Run extraction, preview rendering, and parsing through the shared pipeline."""
    with st.spinner("Reading invoice and checking details..."):
        extraction = extract_text_from_document(filename, file_bytes)
        invoice_data = parse_invoice_text(extraction.raw_text) if extraction.success else InvoiceData()
        preview_bytes = render_document_preview(filename, file_bytes)

    st.session_state["loaded_file_key"] = source_key
    st.session_state["loaded_filename"] = filename
    st.session_state["loaded_file_bytes"] = file_bytes
    st.session_state["is_demo_file"] = is_demo
    st.session_state["demo_summary"] = demo_summary
    st.session_state["extraction"] = extraction
    st.session_state["initial_invoice"] = InvoiceData(
        vendor_name=invoice_data.vendor_name,
        invoice_number=invoice_data.invoice_number,
        invoice_date=invoice_data.invoice_date,
        due_date=invoice_data.due_date,
        currency=invoice_data.currency,
        line_items=[
            LineItem(i.description, i.quantity, i.unit_price, i.amount, i.raw_line)
            for i in invoice_data.line_items
        ],
        subtotal=invoice_data.subtotal,
        tax_amount=invoice_data.tax_amount,
        grand_total=invoice_data.grand_total,
        raw_text=invoice_data.raw_text,
    )
    st.session_state["invoice_data"] = invoice_data
    st.session_state["line_items_df"] = _line_items_to_df(invoice_data.line_items)
    st.session_state["editor_version"] += 1
    st.session_state["clerk_edits"] = []
    st.session_state["reviewed_by_clerk"] = False
    st.session_state["reviewed_at"] = ""
    st.session_state["clerk_note"] = ""
    st.session_state["saved_to_register"] = False
    st.session_state["saved_record_id"] = None
    st.session_state["preview_bytes"] = preview_bytes


def _render_stepper(has_document: bool, reviewed: bool) -> None:
    """Render a simple 4-step workflow bar."""
    if not has_document:
        states = ["active", "", "", ""]
    elif reviewed:
        states = ["done", "done", "done", "done"]
    else:
        states = ["done", "active", "active", ""]

    steps = [
        ("1", "Upload Invoice"),
        ("2", "Review Details"),
        ("3", "Check Warnings"),
        ("4", "Complete Review"),
    ]
    cols_html = []
    for (num, label), cls in zip(steps, states):
        prefix = "✓ " if cls == "done" else f"{num}. "
        cols_html.append(f'<div class="ig-step {cls}">{prefix}{label}</div>')
    st.markdown(f'<div class="ig-stepper">{"".join(cols_html)}</div>', unsafe_allow_html=True)


def _render_status_card(status: str, critical_count: int, warning_count: int) -> None:
    """Render a clear, human-readable verification status banner."""
    if status == STATUS_REVIEWED_BY_CLERK:
        css, title = "ig-status-reviewed", "Reviewed by Clerk"
        body = (
            "Prototype human review confirmation recorded. "
            "This does not authorize or execute payment."
        )
    elif status == STATUS_CHECKS_PASSED:
        css, title = "ig-status-passed", "Checks Passed"
        body = (
            "Automated checks found no calculation errors, missing fields, or matches in the "
            "sample register. Human review is still required before payment."
        )
    elif critical_count > 0:
        css, title = "ig-status-critical", "Needs Manual Review"
        body = (
            f"Found {critical_count} serious issue(s) and {warning_count} item(s) needing verification. "
            "Please review the Warnings tab before confirming."
        )
    else:
        css, title = "ig-status-review", "Needs Manual Review"
        body = (
            f"Found {warning_count} item(s) that could not be fully verified automatically. "
            "Check them against the original invoice before confirming."
        )

    st.markdown(
        f"""
        <div class="ig-status {css}">
            <div class="ig-status-title">{title}</div>
            <div>{body}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _arith_label(status: str) -> str:
    if status == CHECK_PASSED:
        return "Passed"
    if status == CHECK_FAILED:
        return "Mismatch"
    return "Not Verified"


def _render_issue_card(issue: ValidationIssue) -> None:
    """Render one validation finding with What / Why / Action guidance."""
    guidance = CHECK_GUIDANCE.get(issue.check_id, {})
    if issue.status == CHECK_PASSED:
        css_cls = "passed"
        badge = "Passed"
        title = issue.title
        st.markdown(
            f"""
            <div class="ig-issue {css_cls}">
                <strong>[{badge}] {title}</strong><br/>
                {issue.message}
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    css_cls = "critical" if issue.severity == "critical" else "warning"
    badge = "Action Required" if issue.severity == "critical" else "Needs Verification"
    title = guidance.get("friendly_title", issue.title) if issue.status == CHECK_FAILED else f"Not Verified — {issue.title}"
    why = guidance.get("why", "This item should be confirmed against the original invoice before payment.")
    action = guidance.get("action", "Inspect the original invoice preview and correct the field if needed.")

    st.markdown(
        f"""
        <div class="ig-issue {css_cls}">
            <strong>[{badge}] {title}</strong><br/>
            <strong>What was detected:</strong> {issue.message}<br/>
            <strong>Why it matters:</strong> {why}<br/>
            <strong>What to check:</strong> {action}
        </div>
        """,
        unsafe_allow_html=True,
    )


def _build_review_export_json(
    filename: str,
    extraction: ExtractionResult,
    invoice: InvoiceData,
    report,
    clerk_edits: list[str],
    clerk_note: str,
    reviewed_by_clerk: bool,
    reviewed_at: str,
) -> str:
    payload = {
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "prototype_notice": (
            "Exported from InvoiceGuard AI prototype. This summary does NOT authorize or "
            "approve payment and is not an audited financial record."
        ),
        "document": {
            "filename": filename,
            "extraction_method": extraction.method_label,
            "pages": extraction.page_count,
            "ocr_mean_word_score": extraction.ocr_mean_confidence,
        },
        "verification": {
            "status": report.overall_status,
            "reviewed_by_clerk": reviewed_by_clerk,
            "reviewed_at": reviewed_at or None,
            "clerk_note": clerk_note,
            "clerk_edits": clerk_edits,
            "tolerance_used": str(report.tolerance_used),
        },
        "invoice": {
            "vendor_name": invoice.vendor_name,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date,
            "due_date": invoice.due_date,
            "currency": invoice.currency,
            "subtotal": None if invoice.subtotal is None else f"{invoice.subtotal:.2f}",
            "tax_amount": None if invoice.tax_amount is None else f"{invoice.tax_amount:.2f}",
            "grand_total": None if invoice.grand_total is None else f"{invoice.grand_total:.2f}",
            "line_items": [
                {
                    "description": i.description,
                    "quantity": None if i.quantity is None else str(i.quantity),
                    "unit_price": None if i.unit_price is None else f"{i.unit_price:.2f}",
                    "amount": None if i.amount is None else f"{i.amount:.2f}",
                }
                for i in invoice.line_items
            ],
        },
        "checks": [
            {
                "id": issue.check_id,
                "title": issue.title,
                "status": issue.status,
                "severity": issue.severity,
                "message": issue.message,
            }
            for issue in report.issues
        ],
    }
    return json.dumps(payload, indent=2)


def _render_sidebar(register: InvoiceRegister) -> None:
    """Keep secondary admin & register tools neatly tucked in a collapsed sidebar."""
    with st.sidebar:
        st.header("Register & System")
        ocr_ok, ocr_info = check_tesseract_available()
        st.write("**PDF text extraction:** Ready (PyMuPDF)")
        if ocr_ok:
            st.write("**Scanned PDF/image OCR:** Ready (Tesseract)")
        else:
            st.write("**Scanned PDF/image OCR:** Not installed locally")
            with st.expander("How to enable OCR"):
                st.caption(ocr_info)
                st.markdown(
                    "- **Windows:** Install UB Mannheim Tesseract and add `tesseract.exe` to `PATH`.\n"
                    "- **macOS:** `brew install tesseract`\n"
                    "- **Linux:** `sudo apt-get install tesseract-ocr tesseract-ocr-eng`\n"
                    "- **Streamlit Cloud:** Configured automatically via `packages.txt`."
                )

        st.divider()
        records = register.list_records()
        st.subheader(f"Demo Invoice Register ({len(records)})")
        st.caption(
            "Synthetic sample register only — not connected to the council's real payment database. "
            "Free cloud hosting may reset local SQLite storage on restart."
        )
        if records:
            reg_df = pd.DataFrame(records)[
                ["id", "vendor_name", "invoice_number", "invoice_date", "currency", "grand_total"]
            ]
            st.dataframe(reg_df, hide_index=True, width="stretch")

        if st.button("Reset Demo Register", width="stretch"):
            count = register.reset_to_seed()
            st.session_state["saved_to_register"] = False
            st.session_state["saved_record_id"] = None
            st.success(f"Register reset to {count} synthetic records.")
            st.rerun()


def _render_landing_screen() -> None:
    """First screen with two clear choices: Upload Invoice or Try Demo Invoice."""
    col_upload, col_demo = st.columns([1.05, 1.0], gap="large")

    with col_upload:
        with st.container(border=True):
            st.subheader("1. Upload Invoice")
            st.write("Upload a PDF or image invoice from your computer to begin review.")
            limit_mb = int(MAX_FILE_SIZE_BYTES / (1024 * 1024))
            uploaded = st.file_uploader(
                f"PDF, PNG, JPG, or JPEG (up to {limit_mb} MB)",
                type=["pdf", "png", "jpg", "jpeg"],
                help="Please do not upload real confidential financial documents to this prototype.",
                key="main_file_uploader",
            )
            if uploaded is not None:
                data = uploaded.getvalue()
                key = f"upload:{uploaded.name}:{len(data)}"
                _process_document(uploaded.name, data, key, is_demo=False)
                st.rerun()
            st.caption("Text-based PDFs extract instantly via PyMuPDF. Scanned PDFs and images use Tesseract OCR when installed.")

    with col_demo:
        with st.container(border=True):
            st.subheader("2. Try Demo Invoice")
            st.write("Test the real extraction and validation pipeline with synthetic sample data.")
            available_demos = [
                item for item in DEMO_CATALOG if (SAMPLE_INVOICES_DIR / item["filename"]).exists()
            ]
            if not available_demos:
                st.warning("Sample invoices not found. Run `python scripts/generate_sample_invoices.py`.")
            else:
                labels = [item["label"] for item in available_demos]
                chosen_label = st.selectbox(
                    "Choose a synthetic test invoice",
                    options=labels,
                    key="demo_selector",
                )
                chosen_item = next(i for i in available_demos if i["label"] == chosen_label)
                st.caption(f"**What this tests:** {chosen_item['summary']}")
                if st.button("Load Demo Invoice", type="primary", width="stretch"):
                    sample_path = SAMPLE_INVOICES_DIR / chosen_item["filename"]
                    data = sample_path.read_bytes()
                    _process_document(
                        filename=chosen_item["filename"],
                        file_bytes=data,
                        source_key=f"demo:{chosen_item['filename']}:{len(data)}",
                        is_demo=True,
                        demo_summary=chosen_item["summary"],
                    )
                    st.rerun()

    with st.expander("About this prototype"):
        st.markdown(
            """
            - **Purpose:** Decision-support prototype built for the SmartDocs *\"The Invoice That Almost Got Paid\"* challenge.
            - **Extraction method:** Text-based PDFs use **PyMuPDF** embedded text extraction; scanned PDFs and images use **Tesseract OCR** (machine-learning text recognition). Field extraction uses **deterministic rule-based rules** — not an LLM or generative AI.
            - **Validation:** 12 checks using Python `Decimal` arithmetic (`±0.01` rounding tolerance). Unknown or missing values are marked **Not Verified**, never assumed valid.
            - **Duplicate detection:** Uses a **synthetic local SQLite register** while the hiring team's answer on database access is **Pending**. Matches normalized vendor name and invoice number even if the date or amount differs.
            - **Safety boundary:** No invoice is automatically approved or paid. All review confirmations are prototype actions (no user authentication yet).
            """
        )


def _render_extraction_failure(extraction: ExtractionResult, filename: str, preview_bytes: Optional[bytes]) -> None:
    """Display a concise, helpful message when extraction fails (e.g., scanned PDF without OCR)."""
    st.error(extraction.error or "This document could not be read automatically.")

    if not extraction.ocr_available:
        with st.expander("How to enable scanned PDF & image support (Tesseract OCR)"):
            st.markdown(
                "Text-based PDFs work right now via **PyMuPDF**. To process scanned PDFs and images locally:\n"
                "- **Windows:** Install Tesseract OCR from UB Mannheim and add `tesseract.exe` to `PATH`.\n"
                "- **macOS:** `brew install tesseract`\n"
                "- **Debian/Ubuntu:** `sudo apt-get install tesseract-ocr tesseract-ocr-eng`\n"
                "- **Streamlit Community Cloud:** Included automatically via `packages.txt`."
            )

    if preview_bytes is not None:
        st.info(
            "Because text could not be extracted, this invoice is automatically marked **Needs Manual Review**. "
            "Use the **Original Invoice Preview** inside **Step 2 · Review Extracted Details** below to enter values manually."
        )
    else:
        st.info(
            "Because text could not be extracted, this invoice is automatically marked **Needs Manual Review**. "
            "You can enter details manually below or choose another file."
        )


def main() -> None:
    st.set_page_config(
        page_title="InvoiceGuard AI",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    _apply_styles()
    _init_session_state()

    register = _get_register()
    _render_sidebar(register)

    # Hero header
    st.markdown(
        """
        <div class="ig-hero">
            <h1>InvoiceGuard AI</h1>
            <div class="subtitle">Extract, verify, and review invoices with confidence.</div>
            <p class="desc">Upload an invoice to extract important details, check for errors, and identify items that need human review.</p>
            <span class="ig-pill">Human review required · No automatic payment approval</span>
        </div>
        """,
        unsafe_allow_html=True,
    )

    extraction: Optional[ExtractionResult] = st.session_state["extraction"]
    invoice: Optional[InvoiceData] = st.session_state["invoice_data"]
    has_doc = extraction is not None and invoice is not None

    _render_stepper(has_document=has_doc, reviewed=st.session_state["reviewed_by_clerk"])

    if not has_doc:
        _render_landing_screen()
        return

    # Loaded document header bar
    filename = st.session_state["loaded_filename"]
    top_left, top_right = st.columns([3.2, 1.0])
    with top_left:
        tag = "Synthetic Demo" if st.session_state["is_demo_file"] else "Uploaded File"
        source_label = extraction.method_label if extraction.success else "Needs Manual Entry / OCR Unavailable"
        st.markdown(f"**Document:** `{filename}` · **{tag}** · Source: *{source_label}*")
        if st.session_state["demo_summary"]:
            st.caption(st.session_state["demo_summary"])
    with top_right:
        if st.button("Upload Different Invoice", width="stretch"):
            _clear_workspace()
            st.rerun()

    # Validate current state (recomputed on every rerun so edits & register updates stay accurate)
    report = validate_invoice(
        invoice=invoice,
        extraction=extraction,
        register=register,
        tolerance=DEFAULT_CURRENCY_TOLERANCE,
        reviewed_by_clerk=st.session_state["reviewed_by_clerk"],
    )

    _render_status_card(
        report.overall_status,
        critical_count=len(report.critical_issues),
        warning_count=len(report.warning_issues),
    )

    if not extraction.success:
        _render_extraction_failure(extraction, filename, st.session_state["preview_bytes"])

    # Quick-glance metric strip
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Line Item Math", _arith_label(report.arithmetic_line_items_status))
    m2.metric("Subtotal Math", _arith_label(report.arithmetic_subtotal_status))
    m3.metric("Grand Total Math", _arith_label(report.arithmetic_grand_total_status))
    m4.metric("Issues to Review", len(report.critical_issues) + len(report.warning_issues))

    # Guided 3-tab review workspace (Steps 2, 3, 4)
    tab_details, tab_warnings, tab_review = st.tabs(
        [
            "Step 2 · Review Extracted Details",
            f"Step 3 · Check Warnings ({len(report.critical_issues) + len(report.warning_issues)})",
            "Step 4 · Complete Human Review",
        ]
    )

    # ------------------------------------------------------------------
    # TAB 1: Review & Edit Extracted Details + Document Preview
    # ------------------------------------------------------------------
    with tab_details:
        left_col, right_col = st.columns([1.25, 0.95], gap="large")
        ver = st.session_state["editor_version"]
        fk = st.session_state["loaded_file_key"]

        with left_col:
            st.markdown("#### Extracted Fields")
            st.caption("Missing values are left blank instead of guessed. Correct any field below, then click **Apply Edits & Re-run Checks**.")

            fc1, fc2 = st.columns(2)
            with fc1:
                vendor_val = st.text_input("Vendor Name", value=invoice.vendor_name, key=f"f_vendor_{fk}_{ver}")
                if not vendor_val.strip():
                    st.markdown('<div class="ig-missing-hint">Missing — required for duplicate check</div>', unsafe_allow_html=True)

                inv_date_val = st.text_input("Invoice Date", value=invoice.invoice_date, key=f"f_invdate_{fk}_{ver}", help="e.g. 2026-10-18 or 18/10/2026")
                if not inv_date_val.strip():
                    st.markdown('<div class="ig-missing-hint">Missing — enter issue date</div>', unsafe_allow_html=True)

                currency_val = st.text_input("Currency", value=invoice.currency, key=f"f_currency_{fk}_{ver}", help="e.g. GBP, USD, EUR, INR")

            with fc2:
                inv_num_val = st.text_input("Invoice Number", value=invoice.invoice_number, key=f"f_invnum_{fk}_{ver}")
                if not inv_num_val.strip():
                    st.markdown('<div class="ig-missing-hint">Missing — required for duplicate check</div>', unsafe_allow_html=True)

                due_date_val = st.text_input("Due Date", value=invoice.due_date, key=f"f_duedate_{fk}_{ver}", help="e.g. 2026-11-17 or 17/11/2026")

            tc1, tc2, tc3 = st.columns(3)
            with tc1:
                subtotal_val = st.text_input("Subtotal", value=_fmt_decimal_input(invoice.subtotal), key=f"f_sub_{fk}_{ver}")
            with tc2:
                tax_val = st.text_input("Tax / VAT", value=_fmt_decimal_input(invoice.tax_amount), key=f"f_tax_{fk}_{ver}")
                if not tax_val.strip():
                    st.markdown('<div class="ig-missing-hint">Not extracted</div>', unsafe_allow_html=True)
            with tc3:
                total_val = st.text_input("Grand Total", value=_fmt_decimal_input(invoice.grand_total), key=f"f_total_{fk}_{ver}")
                if not total_val.strip():
                    st.markdown('<div class="ig-missing-hint">Missing — required</div>', unsafe_allow_html=True)

            st.markdown("#### Line Items")
            edited_df = st.data_editor(
                st.session_state["line_items_df"],
                num_rows="dynamic",
                width="stretch",
                hide_index=True,
                key=f"f_items_{fk}_{ver}",
            )

            if st.button("Apply Edits & Re-run Checks", type="primary", width="stretch"):
                parse_warnings: list[str] = []

                def _parse_field(label: str, raw: str) -> Optional[Decimal]:
                    if not raw.strip():
                        return None
                    parsed = parse_decimal_amount(raw)
                    if parsed is None:
                        parse_warnings.append(f"{label} ('{raw}') could not be read as a valid number.")
                    return parsed

                updated = InvoiceData(
                    vendor_name=vendor_val.strip(),
                    invoice_number=inv_num_val.strip(),
                    invoice_date=inv_date_val.strip(),
                    due_date=due_date_val.strip(),
                    currency=currency_val.strip().upper(),
                    line_items=_df_to_line_items(edited_df),
                    subtotal=_parse_field("Subtotal", subtotal_val),
                    tax_amount=_parse_field("Tax / VAT", tax_val),
                    grand_total=_parse_field("Grand Total", total_val),
                    raw_text=extraction.raw_text,
                )
                st.session_state["invoice_data"] = updated
                st.session_state["line_items_df"] = edited_df.copy()
                st.session_state["editor_version"] += 1
                st.session_state["clerk_edits"] = _diff_invoice_fields(st.session_state["initial_invoice"], updated)
                st.session_state["reviewed_by_clerk"] = False
                st.session_state["reviewed_at"] = ""
                if parse_warnings:
                    for pw in parse_warnings:
                        st.warning(pw)
                st.rerun()

            if st.session_state["clerk_edits"]:
                st.success(f"Applied {len(st.session_state['clerk_edits'])} clerk correction(s) and re-ran validation.")

        with right_col:
            st.markdown("#### Original Invoice Preview")
            preview_bytes = st.session_state["preview_bytes"]
            if preview_bytes is not None:
                st.image(preview_bytes, caption=f"{filename} (Page 1)", width="stretch")
                if extraction.page_count > 1:
                    st.caption(f"Showing page 1 of {extraction.page_count}.")
            else:
                st.info("Preview is not available for this file.")

            if extraction.ocr_mean_confidence is not None:
                st.caption(
                    f"OCR average word recognition score: **{extraction.ocr_mean_confidence}%** "
                    f"({extraction.ocr_word_count} words). This is **not** guaranteed field-level accuracy."
                )

            if extraction.success and extraction.raw_text:
                with st.expander("View raw extracted text (technical)"):
                    st.text_area(
                        "Raw text",
                        value=extraction.raw_text,
                        height=220,
                        disabled=True,
                        label_visibility="collapsed",
                    )

    # ------------------------------------------------------------------
    # TAB 2: Validation Results & Duplicate Comparison
    # ------------------------------------------------------------------
    with tab_warnings:
        if report.duplicate_matches:
            st.markdown("#### Possible Duplicate Invoice")
            for match in report.duplicate_matches:
                with st.container(border=True):
                    st.error(
                        f"**Matches Sample Register Record #{match.record_id}** — "
                        "This vendor and invoice number already appear in the demonstration invoice register. "
                        "Please compare both invoices before proceeding."
                    )
                    dc1, dc2 = st.columns(2)
                    with dc1:
                        st.markdown("**Uploaded Invoice**")
                        st.markdown(f"- **Vendor:** {invoice.vendor_name or 'N/A'}")
                        st.markdown(f"- **Invoice #:** {invoice.invoice_number or 'N/A'}")
                        st.markdown(f"- **Date:** {invoice.invoice_date or 'N/A'}")
                        st.markdown(f"- **Total:** {invoice.currency} {_fmt_decimal_input(invoice.grand_total) or 'N/A'}")
                    with dc2:
                        st.markdown("**Existing Sample Register Record**")
                        st.markdown(f"- **Vendor:** {match.vendor_name}")
                        st.markdown(f"- **Invoice #:** {match.invoice_number}")
                        st.markdown(f"- **Date:** {match.invoice_date or 'N/A'}")
                        st.markdown(f"- **Total:** {match.currency} {match.grand_total or 'N/A'}")
                    st.caption(f"{match.reason} Scope: checks the local synthetic sample register only, not the council's live payment database.")

        critical_and_warn = report.critical_issues + report.warning_issues
        if critical_and_warn:
            st.markdown("#### Items Requiring Attention")
            for issue in critical_and_warn:
                _render_issue_card(issue)
        else:
            st.success("No warnings or errors detected by automated checks against the sample register.")

        with st.expander(f"Passed Checks ({len(report.passed_checks)})", expanded=not bool(critical_and_warn)):
            st.caption(f"Arithmetic uses exact Python Decimal math with tolerance ±{report.tolerance_used:.2f}.")
            for issue in report.passed_checks:
                _render_issue_card(issue)

    # ------------------------------------------------------------------
    # TAB 3: Complete Human Review (Prototype Sign-Off & Export)
    # ------------------------------------------------------------------
    with tab_review:
        st.caption(
            "Prototype confirmation only: there is no user login or connection to a live payment system. "
            "Confirming review here never approves or triggers payment."
        )

        sc1, sc2 = st.columns(2, gap="large")
        with sc1:
            with st.container(border=True):
                st.markdown("#### Automated Checks Summary")
                st.write(f"**Current status:** {report.overall_status}")
                st.write(f"**Serious issues:** {len(report.critical_issues)}")
                st.write(f"**Warnings / Not Verified:** {len(report.warning_issues)}")
                st.write(f"**Passed checks:** {len(report.passed_checks)}")

        with sc2:
            with st.container(border=True):
                st.markdown("#### Clerk Corrections Made")
                if st.session_state["clerk_edits"]:
                    for edit_line in st.session_state["clerk_edits"]:
                        st.write(f"- {edit_line}")
                else:
                    st.write("No manual field edits recorded yet.")
                    st.caption("Any fields you update in **Step 2 · Review Extracted Details** and apply will be listed here automatically.")
                    st.caption("Automated checks and human corrections are kept separate for clarity.")

        st.markdown("#### Human Review Confirmation")
        note_val = st.text_area(
            "Reviewer note (optional)",
            value=st.session_state["clerk_note"],
            placeholder="Example: Verified invoice number and VAT breakdown against original PDF.",
        )

        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("Confirm Human Review", type="primary", width="stretch"):
                st.session_state["reviewed_by_clerk"] = True
                st.session_state["reviewed_at"] = datetime.now().isoformat(timespec="seconds")
                st.session_state["clerk_note"] = note_val.strip()
                st.rerun()

        with b2:
            can_save = (
                st.session_state["reviewed_by_clerk"]
                and bool(invoice.vendor_name.strip())
                and bool(invoice.invoice_number.strip())
                and not st.session_state["saved_to_register"]
            )
            if st.button(
                "Save to Demo Register",
                disabled=not can_save,
                width="stretch",
                help="After confirming review, saves this invoice to the local SQLite sample register so future uploads check against it.",
            ):
                rec_id = register.add_record(
                    vendor_name=invoice.vendor_name,
                    invoice_number=invoice.invoice_number,
                    invoice_date=invoice.invoice_date,
                    grand_total=_fmt_decimal_input(invoice.grand_total),
                    currency=invoice.currency,
                    status=STATUS_REVIEWED_BY_CLERK,
                    notes=st.session_state["clerk_note"] or "Reviewed via InvoiceGuard AI prototype",
                )
                st.session_state["saved_to_register"] = True
                st.session_state["saved_record_id"] = rec_id
                st.rerun()

        with b3:
            export_json = _build_review_export_json(
                filename=filename,
                extraction=extraction,
                invoice=invoice,
                report=report,
                clerk_edits=st.session_state["clerk_edits"],
                clerk_note=note_val.strip() or st.session_state["clerk_note"],
                reviewed_by_clerk=st.session_state["reviewed_by_clerk"],
                reviewed_at=st.session_state["reviewed_at"],
            )
            st.download_button(
                "Download Review Summary (JSON)",
                data=export_json,
                file_name=f"review_{Path(filename).stem}.json",
                mime="application/json",
                width="stretch",
            )

        if st.session_state["reviewed_by_clerk"]:
            st.success(
                f"Prototype review confirmation recorded at `{st.session_state['reviewed_at']}`. "
                "Payment approval still occurs outside this application."
            )
        if st.session_state["saved_to_register"]:
            st.info(
                f"Saved to the local demonstration SQLite register as Record #{st.session_state['saved_record_id']}. "
                "Re-uploading this invoice will now trigger a Possible Duplicate warning."
            )


if __name__ == "__main__":
    main()
