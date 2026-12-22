"""ClearLedger AI — Smart Invoice Intelligence & Human Verification.

Every invoice checked. Every decision accountable.

Uses PyMuPDF for embedded PDF text, Tesseract OCR for scanned PDFs/images,
deterministic rule-based parsing (NOT an LLM or generative AI), Decimal
validation, and a local SQLite demonstration invoice register.

No invoice is ever automatically approved or paid.
"""

from __future__ import annotations

import html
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
    "CHECK_13_CURRENCY": {
        "friendly_title": "Invalid or Missing Currency",
        "why": "Without a valid currency code (such as GBP, USD, EUR, or INR), invoice totals could be misinterpreted or mispaid.",
        "action": "Check the currency symbol or code on the original invoice, update the Currency field, and click Recheck Invoice.",
    },
}


def _apply_styles() -> None:
    """Apply clean fintech styling that adapts safely to both light and dark themes."""
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 1.4rem;
            padding-bottom: 2.5rem;
            max-width: 1180px;
        }
        /* Top brand banner */
        .cl-hero {
            background: linear-gradient(135deg, #0F2942 0%, #1B4978 100%);
            color: #FFFFFF;
            padding: 1.75rem 2rem;
            border-radius: 14px;
            margin-bottom: 1.15rem;
            box-shadow: 0 6px 20px rgba(15, 41, 66, 0.14);
        }
        .cl-brand-row {
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 0.75rem;
        }
        .cl-hero h1 {
            color: #FFFFFF !important;
            margin: 0;
            font-size: 2.05rem;
            font-weight: 700;
            letter-spacing: -0.025em;
            line-height: 1.15;
        }
        .cl-hero .cl-subtitle {
            color: #DBEAFE;
            font-size: 1.05rem;
            margin: 0.3rem 0 0.25rem 0;
            font-weight: 600;
        }
        .cl-hero .cl-tagline {
            color: #93C5FD;
            font-size: 0.9rem;
            font-style: italic;
            margin: 0 0 0.7rem 0;
        }
        .cl-hero .cl-desc {
            color: #F1F5F9;
            font-size: 0.96rem;
            margin: 0.6rem 0 0 0;
            max-width: 680px;
            line-height: 1.5;
        }
        .cl-pill {
            display: inline-flex;
            align-items: center;
            background: rgba(255, 255, 255, 0.14);
            color: #FFFFFF;
            padding: 0.3rem 0.78rem;
            border-radius: 999px;
            font-size: 0.78rem;
            font-weight: 500;
            border: 1px solid rgba(255, 255, 255, 0.26);
            white-space: nowrap;
        }
        /* 4-step workflow bar (theme-aware) */
        .cl-stepper {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 0.65rem;
            margin: 0.5rem 0 1.25rem 0;
        }
        .cl-step {
            background: var(--secondary-background-color);
            border: 1px solid rgba(100, 116, 139, 0.28);
            border-radius: 10px;
            padding: 0.7rem 0.9rem;
            font-size: 0.86rem;
            color: var(--text-color);
            opacity: 0.82;
            text-align: center;
            font-weight: 500;
        }
        .cl-step .cl-step-num {
            display: inline-block;
            font-weight: 700;
            margin-right: 0.28rem;
        }
        .cl-step.active {
            border-color: #2563EB;
            background: rgba(37, 99, 235, 0.10);
            opacity: 1;
            font-weight: 700;
        }
        .cl-step.done {
            border-color: #15803D;
            background: rgba(21, 128, 61, 0.11);
            opacity: 1;
            font-weight: 700;
        }
        /* Simple process cards on landing page */
        .cl-process-wrap {
            margin: 1.15rem 0 1.1rem 0;
        }
        .cl-process-grid {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 0.8rem;
            margin-top: 0.5rem;
        }
        .cl-process-card {
            background: var(--secondary-background-color);
            border: 1px solid rgba(100, 116, 139, 0.25);
            border-radius: 12px;
            padding: 0.95rem 1rem;
        }
        .cl-process-badge {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 1.65rem;
            height: 1.65rem;
            border-radius: 999px;
            background: #0F2942;
            color: #FFFFFF;
            font-size: 0.82rem;
            font-weight: 700;
            margin-bottom: 0.45rem;
        }
        .cl-process-title {
            font-size: 0.98rem;
            font-weight: 700;
            color: var(--text-color);
            margin-bottom: 0.2rem;
        }
        .cl-process-copy {
            font-size: 0.84rem;
            color: var(--text-color);
            opacity: 0.78;
            line-height: 1.4;
        }
        /* Verification status banners (high contrast in light & dark modes) */
        .cl-status {
            border-radius: 12px;
            padding: 1rem 1.25rem;
            margin: 0.65rem 0 1rem 0;
            border: 1px solid;
            border-left-width: 6px;
            color: var(--text-color);
        }
        .cl-status-passed {
            background: rgba(21, 128, 61, 0.11);
            border-color: #15803D;
        }
        .cl-status-review {
            background: rgba(180, 83, 9, 0.12);
            border-color: #B45309;
        }
        .cl-status-critical {
            background: rgba(185, 28, 28, 0.11);
            border-color: #B91C1C;
        }
        .cl-status-reviewed {
            background: rgba(37, 99, 235, 0.11);
            border-color: #2563EB;
        }
        .cl-status-title {
            font-size: 1.12rem;
            font-weight: 700;
            margin-bottom: 0.2rem;
            color: var(--text-color);
        }
        .cl-status-body {
            font-size: 0.93rem;
            line-height: 1.45;
            color: var(--text-color);
        }
        /* Explainable warning cards (theme-aware) */
        .cl-issue {
            background: var(--secondary-background-color);
            border: 1px solid rgba(100, 116, 139, 0.26);
            border-left: 5px solid #64748B;
            border-radius: 10px;
            padding: 0.85rem 1.05rem;
            margin-bottom: 0.65rem;
            font-size: 0.91rem;
            line-height: 1.5;
            color: var(--text-color);
        }
        .cl-issue.critical {
            border-left-color: #B91C1C;
            background: rgba(185, 28, 28, 0.08);
        }
        .cl-issue.warning {
            border-left-color: #B45309;
            background: rgba(180, 83, 9, 0.09);
        }
        .cl-issue.passed {
            border-left-color: #15803D;
            background: rgba(21, 128, 61, 0.08);
        }
        .cl-issue-head {
            font-weight: 700;
            margin-bottom: 0.25rem;
            color: var(--text-color);
        }
        .cl-badge {
            display: inline-block;
            font-size: 0.72rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            padding: 0.14rem 0.48rem;
            border-radius: 999px;
            margin-right: 0.4rem;
            color: #FFFFFF;
            vertical-align: middle;
        }
        .cl-badge-critical { background: #B91C1C; }
        .cl-badge-warning { background: #B45309; }
        .cl-badge-passed { background: #15803D; }
        .cl-missing-hint {
            color: #B45309;
            font-size: 0.8rem;
            margin-top: -0.45rem;
            margin-bottom: 0.45rem;
            font-weight: 600;
        }
        /* Metric strip styling */
        div[data-testid="stMetric"] {
            background: var(--secondary-background-color);
            border: 1px solid rgba(100, 116, 139, 0.24);
            border-radius: 10px;
            padding: 0.7rem 0.9rem;
        }
        div[data-testid="stMetricValue"] {
            font-size: 1.45rem !important;
            line-height: 1.25 !important;
            white-space: normal !important;
            overflow-wrap: anywhere;
        }
        /* Button polish */
        div.stButton > button,
        div.stDownloadButton > button {
            border-radius: 9px;
            font-weight: 600;
        }
        /* Explicit dark-mode safeguard */
        @media (prefers-color-scheme: dark) {
            .cl-process-badge {
                background: #2563EB;
            }
            .cl-missing-hint {
                color: #FBBF24;
            }
        }
        /* Responsive breakpoints for tablets & mobile */
        @media (max-width: 820px) {
            .cl-stepper,
            .cl-process-grid {
                grid-template-columns: repeat(2, 1fr);
            }
            .cl-hero {
                padding: 1.3rem 1.25rem;
            }
            .cl-hero h1 {
                font-size: 1.65rem;
            }
        }
        @media (max-width: 520px) {
            .cl-stepper,
            .cl-process-grid {
                grid-template-columns: 1fr;
            }
            .block-container {
                padding-left: 0.9rem;
                padding-right: 0.9rem;
            }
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
        "recheck_warnings": [],
        "reviewed_by_clerk": False,
        "reviewed_at": "",
        "clerk_note": "",
        "saved_to_register": False,
        "saved_record_id": None,
        "preview_bytes": None,
        "uploader_version": 0,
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
    st.session_state["recheck_warnings"] = []
    st.session_state["reviewed_by_clerk"] = False
    st.session_state["reviewed_at"] = ""
    st.session_state["clerk_note"] = ""
    st.session_state["saved_to_register"] = False
    st.session_state["saved_record_id"] = None
    st.session_state["preview_bytes"] = None
    st.session_state["uploader_version"] += 1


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
    st.session_state["recheck_warnings"] = []
    st.session_state["reviewed_by_clerk"] = False
    st.session_state["reviewed_at"] = ""
    st.session_state["clerk_note"] = ""
    st.session_state["saved_to_register"] = False
    st.session_state["saved_record_id"] = None
    st.session_state["preview_bytes"] = preview_bytes


def _render_stepper(has_document: bool, reviewed: bool) -> None:
    """Render a simple 4-step workflow bar."""
    if not has_document:
        return  # Landing screen renders the clean 1-4 process overview below the actions
    elif reviewed:
        states = ["done", "done", "done", "done"]
    else:
        states = ["done", "active", "active", ""]

    steps = [
        ("1", "Upload"),
        ("2", "Extract"),
        ("3", "Verify"),
        ("4", "Review"),
    ]
    cols_html = []
    for (num, label), cls in zip(steps, states):
        prefix = "✓" if cls == "done" else f"{num}."
        cols_html.append(f'<div class="cl-step {cls}"><span class="cl-step-num">{prefix}</span>{label}</div>')
    st.markdown(f'<div class="cl-stepper">{"".join(cols_html)}</div>', unsafe_allow_html=True)


def _render_status_card(status: str, critical_count: int, warning_count: int) -> None:
    """Render a clear, human-readable verification status banner."""
    if status == STATUS_REVIEWED_BY_CLERK:
        css, title = "cl-status-reviewed", "Reviewed by Clerk"
        body = (
            "Prototype human review confirmation recorded. "
            "This confirmation does not authorize or execute payment."
        )
    elif status == STATUS_CHECKS_PASSED:
        css, title = "cl-status-passed", "Checks Passed"
        body = (
            "Automated checks found no calculation errors, missing fields, or matches in the "
            "sample register. This does not mean payment is approved — human review is still required."
        )
    elif critical_count > 0:
        css, title = "cl-status-critical", "Manual Review Required"
        body = (
            f"Found {critical_count} serious issue(s) and {warning_count} item(s) needing verification. "
            "Check the warnings below against the original invoice before confirming review."
        )
    else:
        css, title = "cl-status-review", "Manual Review Required"
        body = (
            f"Found {warning_count} item(s) that could not be fully verified automatically. "
            "Verify them against the original invoice before confirming review."
        )

    st.markdown(
        f"""
        <div class="cl-status {css}">
            <div class="cl-status-title">{html.escape(title)}</div>
            <div class="cl-status-body">{html.escape(body)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _arith_label(status: str) -> str:
    if status == CHECK_PASSED:
        return "Passed"
    if status == CHECK_FAILED:
        return "Mismatch"
    return "Not verified"


def _render_issue_card(issue: ValidationIssue) -> None:
    """Render one validation finding with What went wrong / Why it matters / What to verify next."""
    guidance = CHECK_GUIDANCE.get(issue.check_id, {})
    if issue.status == CHECK_PASSED:
        st.markdown(
            f"""
            <div class="cl-issue passed">
                <div class="cl-issue-head"><span class="cl-badge cl-badge-passed">Passed</span>{html.escape(issue.title)}</div>
                <div>{html.escape(issue.message)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    css_cls = "critical" if issue.severity == "critical" else "warning"
    badge_cls = "cl-badge-critical" if issue.severity == "critical" else "cl-badge-warning"
    badge_label = "Action Required" if issue.severity == "critical" else "Not Verified"
    title = guidance.get("friendly_title", issue.title) if issue.status == CHECK_FAILED else f"Not Verified — {issue.title}"
    why = guidance.get("why", "This item should be confirmed against the original invoice before payment.")
    action = guidance.get("action", "Inspect the original invoice preview and correct the field if needed.")

    st.markdown(
        f"""
        <div class="cl-issue {css_cls}">
            <div class="cl-issue-head"><span class="cl-badge {badge_cls}">{badge_label}</span>{html.escape(title)}</div>
            <div><strong>What went wrong:</strong> {html.escape(issue.message)}</div>
            <div><strong>Why it matters:</strong> {html.escape(why)}</div>
            <div><strong>What to verify next:</strong> {html.escape(action)}</div>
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
            "Exported from ClearLedger AI prototype (SmartDocs challenge: 'The Invoice That Almost Got Paid'). "
            "This summary does NOT authorize or approve payment and is not an audited financial record."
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
                    "- **Windows (winget):** `winget install --id UB-Mannheim.TesseractOCR`\n"
                    "- **Windows (Chocolatey):** `choco install tesseract`\n"
                    "- **Custom path:** Set `TESSERACT_CMD` to your `tesseract.exe` path\n"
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
    """Opening screen with immediate Upload / Try Demo actions and simple 4-step process."""
    col_upload, col_demo = st.columns([1.05, 1.0], gap="large")

    with col_upload:
        with st.container(border=True):
            st.subheader("Upload Invoice")
            st.write("Select a PDF or image invoice to extract and check its details.")
            limit_mb = int(MAX_FILE_SIZE_BYTES / (1024 * 1024))
            uploaded = st.file_uploader(
                f"PDF, PNG, JPG, or JPEG (up to {limit_mb} MB)",
                type=["pdf", "png", "jpg", "jpeg"],
                help="Please do not upload real confidential financial documents to this prototype.",
                key=f"main_file_uploader_{st.session_state['uploader_version']}",
            )
            if uploaded is not None:
                data = uploaded.getvalue()
                key = f"upload:{uploaded.name}:{len(data)}"
                _process_document(uploaded.name, data, key, is_demo=False)
                st.rerun()
            st.caption("Supports digital PDFs immediately. Scanned PDFs and photos use OCR when available.")

    with col_demo:
        with st.container(border=True):
            st.subheader("Try Demo Invoice")
            st.write("Explore real extraction and checking using fictional sample invoices.")
            available_demos = [
                item for item in DEMO_CATALOG if (SAMPLE_INVOICES_DIR / item["filename"]).exists()
            ]
            if not available_demos:
                st.warning("Sample invoices not found. Run `python scripts/generate_sample_invoices.py`.")
            else:
                labels = [item["label"] for item in available_demos]
                chosen_label = st.selectbox(
                    "Choose a synthetic sample invoice",
                    options=labels,
                    key="demo_selector",
                )
                chosen_item = next(i for i in available_demos if i["label"] == chosen_label)
                st.caption(f"**Scenario:** {chosen_item['summary']}")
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

    st.markdown(
        """
        <div class="cl-process-wrap">
            <div class="cl-process-grid">
                <div class="cl-process-card">
                    <div class="cl-process-badge">1</div>
                    <div class="cl-process-title">Upload</div>
                    <div class="cl-process-copy">Drop in a supplier PDF or scanned image (up to 10 MB).</div>
                </div>
                <div class="cl-process-card">
                    <div class="cl-process-badge">2</div>
                    <div class="cl-process-title">Extract</div>
                    <div class="cl-process-copy">Read invoice details, dates, totals, and line items automatically.</div>
                </div>
                <div class="cl-process-card">
                    <div class="cl-process-badge">3</div>
                    <div class="cl-process-title">Verify</div>
                    <div class="cl-process-copy">Spot missing fields, math errors, and possible duplicates clearly.</div>
                </div>
                <div class="cl-process-card">
                    <div class="cl-process-badge">4</div>
                    <div class="cl-process-title">Review</div>
                    <div class="cl-process-copy">Correct mistakes and confirm manual review before payment outside this tool.</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("About this prototype"):
        st.markdown(
            """
            - **Challenge:** Built for SmartDocs — *"The Invoice That Almost Got Paid"*.
            - **How reading works:** Text-based PDFs use **PyMuPDF** embedded text extraction; scanned PDFs and images use **Tesseract OCR** (machine-learning-based text recognition). Structured field extraction uses **deterministic rule-based logic** — not generative AI or an LLM.
            - **How checks work:** 13 deterministic checks using exact Python `Decimal` arithmetic (`±0.01` rounding tolerance). Missing or unverified items are marked **Not verified**, never assumed valid.
            - **Duplicate detection:** Uses a **synthetic local SQLite sample register** (not the council's live payment database). SmartDocs' answer on database access is **pending**. Matches normalized vendor name and invoice number even if date or amount differs.
            - **Safety boundary:** ClearLedger AI never automatically approves or pays an invoice. Review confirmation is for demonstration only (no authentication).
            """
        )


def _render_extraction_failure(extraction: ExtractionResult, filename: str, preview_bytes: Optional[bytes]) -> None:
    """Display a concise, helpful message when extraction fails (e.g., scanned PDF without OCR)."""
    st.error(extraction.error or "This document could not be read automatically.")

    if not extraction.ocr_available:
        with st.expander("How to enable scanned PDF & image support (Tesseract OCR)"):
            st.markdown(
                "Text-based PDFs work right now via **PyMuPDF**. To enable scanned PDF and image OCR locally:\n"
                "- **Windows (winget):** `winget install --id UB-Mannheim.TesseractOCR`\n"
                "- **Windows (Chocolatey):** `choco install tesseract`\n"
                "- **Custom path:** Set environment variable `TESSERACT_CMD` to `tesseract.exe`\n"
                "- **macOS:** `brew install tesseract`\n"
                "- **Debian/Ubuntu:** `sudo apt-get install tesseract-ocr tesseract-ocr-eng`\n"
                "- **Streamlit Community Cloud:** Configured automatically via `packages.txt`."
            )

    if preview_bytes is not None:
        st.info(
            "Because text could not be extracted, this invoice is automatically marked **Manual Review Required**. "
            "Use the **Original Invoice Preview** inside **Review Extracted Details** below to enter values manually."
        )
    else:
        st.info(
            "Because text could not be extracted, this invoice is automatically marked **Manual Review Required**. "
            "You can enter details manually below or choose another file."
        )


def main() -> None:
    st.set_page_config(
        page_title="ClearLedger AI — Invoice Verification",
        page_icon="📘",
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
        <div class="cl-hero">
            <div class="cl-brand-row">
                <div>
                    <h1>ClearLedger AI</h1>
                    <div class="cl-subtitle">Smart Invoice Intelligence &amp; Human Verification</div>
                    <div class="cl-tagline">Every invoice checked. Every decision accountable.</div>
                </div>
                <span class="cl-pill">Human review required · Never auto-approves payment</span>
            </div>
            <p class="cl-desc">Upload an invoice, verify its details, identify possible errors, and review it safely.</p>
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
            "Review Extracted Details",
            f"Check Warnings ({len(report.critical_issues) + len(report.warning_issues)})",
            "Complete Human Review",
        ]
    )

    # ------------------------------------------------------------------
    # TAB 1: Review & Edit Extracted Details + Document Preview
    # ------------------------------------------------------------------
    with tab_details:
        left_col, right_col = st.columns([1.42, 0.88], gap="large")
        ver = st.session_state["editor_version"]
        fk = st.session_state["loaded_file_key"]

        with left_col:
            st.markdown("#### Extracted Fields")
            st.caption("Missing values are left blank instead of guessed. Correct any field below, then click **Recheck Invoice**.")

            vendor_val = st.text_input("Vendor Name", value=invoice.vendor_name, key=f"f_vendor_{fk}_{ver}")
            if not vendor_val.strip():
                st.markdown('<div class="cl-missing-hint">Missing — required for duplicate check</div>', unsafe_allow_html=True)

            fc1, fc2 = st.columns(2)
            with fc1:
                inv_date_val = st.text_input("Invoice Date", value=invoice.invoice_date, key=f"f_invdate_{fk}_{ver}", help="e.g. 2026-10-18 or 18/10/2026")
                if not inv_date_val.strip():
                    st.markdown('<div class="cl-missing-hint">Missing — enter issue date</div>', unsafe_allow_html=True)

                currency_val = st.text_input("Currency", value=invoice.currency, key=f"f_currency_{fk}_{ver}", help="e.g. GBP, USD, EUR, INR")
                if not currency_val.strip():
                    st.markdown('<div class="cl-missing-hint">Missing — enter ISO currency code</div>', unsafe_allow_html=True)

            with fc2:
                inv_num_val = st.text_input("Invoice Number", value=invoice.invoice_number, key=f"f_invnum_{fk}_{ver}")
                if not inv_num_val.strip():
                    st.markdown('<div class="cl-missing-hint">Missing — required for duplicate check</div>', unsafe_allow_html=True)

                due_date_val = st.text_input("Due Date", value=invoice.due_date, key=f"f_duedate_{fk}_{ver}", help="e.g. 2026-11-17 or 17/11/2026")

            tc1, tc2, tc3 = st.columns(3)
            with tc1:
                subtotal_val = st.text_input("Subtotal", value=_fmt_decimal_input(invoice.subtotal), key=f"f_sub_{fk}_{ver}")
            with tc2:
                tax_val = st.text_input("Tax / VAT", value=_fmt_decimal_input(invoice.tax_amount), key=f"f_tax_{fk}_{ver}")
                if not tax_val.strip():
                    st.markdown('<div class="cl-missing-hint">Not extracted</div>', unsafe_allow_html=True)
            with tc3:
                total_val = st.text_input("Grand Total", value=_fmt_decimal_input(invoice.grand_total), key=f"f_total_{fk}_{ver}")
                if not total_val.strip():
                    st.markdown('<div class="cl-missing-hint">Missing — required</div>', unsafe_allow_html=True)

            st.markdown("#### Line Items")
            edited_df = st.data_editor(
                st.session_state["line_items_df"],
                num_rows="dynamic",
                width="stretch",
                hide_index=True,
                column_config={
                    "Description": st.column_config.TextColumn("Description", width=210),
                    "Quantity": st.column_config.TextColumn("Qty", width=65),
                    "Unit Price": st.column_config.TextColumn("Unit Price", width=100),
                    "Amount": st.column_config.TextColumn("Amount", width=100),
                },
                key=f"f_items_{fk}_{ver}",
            )

            # Detect unsaved changes so clerks never mistake stale check results for current ones
            has_unsaved = (
                vendor_val.strip() != (invoice.vendor_name or "").strip()
                or inv_num_val.strip() != (invoice.invoice_number or "").strip()
                or inv_date_val.strip() != (invoice.invoice_date or "").strip()
                or due_date_val.strip() != (invoice.due_date or "").strip()
                or currency_val.strip().upper() != (invoice.currency or "").strip().upper()
                or subtotal_val.strip() != _fmt_decimal_input(invoice.subtotal)
                or tax_val.strip() != _fmt_decimal_input(invoice.tax_amount)
                or total_val.strip() != _fmt_decimal_input(invoice.grand_total)
                or not edited_df.fillna("").astype(str).equals(
                    st.session_state["line_items_df"].fillna("").astype(str)
                )
            )
            if has_unsaved:
                st.warning("Unsaved changes detected — click **Recheck Invoice** to recalculate validation results.")

            if st.button("Recheck Invoice", type="primary", width="stretch"):
                parse_warnings: list[str] = []

                def _parse_field(label: str, raw: str) -> Optional[Decimal]:
                    if not raw.strip():
                        return None
                    parsed = parse_decimal_amount(raw)
                    if parsed is None:
                        parse_warnings.append(f"{label} ('{raw}') could not be read as a valid number and was cleared.")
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
                st.session_state["recheck_warnings"] = parse_warnings
                st.session_state["reviewed_by_clerk"] = False
                st.session_state["reviewed_at"] = ""
                st.rerun()

            for pw in st.session_state["recheck_warnings"]:
                st.warning(pw)
            if st.session_state["clerk_edits"]:
                st.success(f"Applied {len(st.session_state['clerk_edits'])} clerk correction(s) and rechecked invoice.")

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
            st.markdown("#### Possible Duplicate")
            for match in report.duplicate_matches:
                with st.container(border=True):
                    st.error(
                        f"**Possible Duplicate — Matches Sample Register Record #{match.record_id}** — "
                        "This supplier and invoice number already appear in the sample register. "
                        "Recommended action: compare both invoices side-by-side before proceeding."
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
                    st.caption("Any fields you update in **Review Extracted Details** and apply with **Recheck Invoice** will be listed here automatically.")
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
                    notes=st.session_state["clerk_note"] or "Reviewed via ClearLedger AI prototype",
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
                "Download Summary (JSON)",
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
