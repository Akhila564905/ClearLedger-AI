"""Invoice validation engine implementing all 13 deterministic checks.

Uses Python's ``Decimal`` for exact base-10 currency arithmetic with a clearly
documented rounding tolerance (default: ``0.01`` currency units).

Key safety rules:
- Unknown or missing data is NEVER treated as valid.
- If line items or tax details cannot be extracted, arithmetic checks are
  marked ``not_verified`` (not ``passed``) and trigger manual review.
- Passing all automated checks does NOT approve payment.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Optional

from src.duplicate_checker import InvoiceRegister
from src.models import (
    CHECK_FAILED,
    CHECK_NOT_VERIFIED,
    CHECK_PASSED,
    DuplicateMatch,
    ExtractionResult,
    InvoiceData,
    ValidationIssue,
    ValidationReport,
)
from src.status import determine_verification_status

# Documented currency rounding tolerance (1 penny / 1 cent)
DEFAULT_CURRENCY_TOLERANCE = Decimal("0.01")

# Supported ISO-4217 currency codes for explicit currency validation
SUPPORTED_CURRENCIES = {
    "GBP", "USD", "EUR", "INR", "CAD", "AUD", "NZD", "CHF", "JPY", "SGD",
}

# Supported date formats for deterministic parsing (UK/DMY prioritized over MDY
# because the business problem references a city council; ambiguous dates are
# parsed consistently and documented in QUESTIONS_AND_ASSUMPTIONS.md).
DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d/%m/%y",
    "%d-%m-%y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%m/%d/%Y",
    "%m-%d-%Y",
)


def parse_invoice_date(raw_date: str) -> Optional[date]:
    """Parse a date string using explicit supported formats.

    Returns ``None`` if the date string is blank or invalid (e.g. 32/13/2026).
    """
    if not raw_date or not raw_date.strip():
        return None
    cleaned = " ".join(raw_date.strip().split())
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _is_valid_decimal(value: Optional[Decimal]) -> bool:
    """Return True if value is a finite Decimal."""
    if value is None:
        return False
    if not isinstance(value, Decimal):
        return False
    try:
        return value.is_finite()
    except InvalidOperation:
        return False


def _fmt_money(value: Optional[Decimal], currency: str = "") -> str:
    """Format a Decimal cleanly for user-facing messages."""
    if not _is_valid_decimal(value):
        return "N/A"
    prefix = f"{currency} " if currency else ""
    return f"{prefix}{value:.2f}"


def validate_invoice(
    invoice: InvoiceData,
    extraction: Optional[ExtractionResult] = None,
    register: Optional[InvoiceRegister] = None,
    tolerance: Decimal = DEFAULT_CURRENCY_TOLERANCE,
    reviewed_by_clerk: bool = False,
) -> ValidationReport:
    """Run all 13 validation checks and return a structured ``ValidationReport``."""
    issues: list[ValidationIssue] = []
    check_results: dict[str, str] = {}
    duplicate_matches: list[DuplicateMatch] = []

    line_items_status = CHECK_NOT_VERIFIED
    subtotal_status = CHECK_NOT_VERIFIED
    grand_total_status = CHECK_NOT_VERIFIED

    currency = invoice.currency or ""

    def record(check_id: str, title: str, severity: str, status: str, message: str) -> None:
        check_results[check_id] = status
        issues.append(
            ValidationIssue(
                check_id=check_id,
                title=title,
                severity=severity,
                status=status,
                message=message,
            )
        )

    # ------------------------------------------------------------------
    # Check 12: Unreadable or incomplete extraction
    # ------------------------------------------------------------------
    if extraction is not None:
        extraction_problems: list[str] = []
        if not extraction.success:
            extraction_problems.append(extraction.error or "Document text extraction failed.")
        elif len("".join(extraction.raw_text.split())) < 30:
            extraction_problems.append(
                f"Extracted text is very short ({len(''.join(extraction.raw_text.split()))} non-whitespace characters)."
            )
        if extraction.ocr_mean_confidence is not None and extraction.ocr_mean_confidence < 70:
            extraction_problems.append(
                f"OCR mean word confidence is low ({extraction.ocr_mean_confidence}%)."
            )
        if extraction.warnings:
            extraction_problems.extend(extraction.warnings)

        if not extraction.success or len("".join(extraction.raw_text.split())) < 30:
            record(
                "CHECK_12_EXTRACTION",
                "Extraction completeness & readability",
                "critical",
                CHECK_FAILED,
                "Unreadable or incomplete extraction: " + " ".join(extraction_problems),
            )
        elif extraction.ocr_mean_confidence is not None and extraction.ocr_mean_confidence < 70:
            record(
                "CHECK_12_EXTRACTION",
                "Extraction completeness & readability",
                "warning",
                CHECK_NOT_VERIFIED,
                "OCR output may be noisy: " + " ".join(extraction_problems),
            )
        elif extraction.used_ocr_fallback:
            record(
                "CHECK_12_EXTRACTION",
                "Extraction completeness & readability",
                "warning",
                CHECK_NOT_VERIFIED,
                "Text was extracted via OCR fallback (scanned PDF). Please visually verify fields against the original.",
            )
        else:
            record(
                "CHECK_12_EXTRACTION",
                "Extraction completeness & readability",
                "info",
                CHECK_PASSED,
                f"Text extracted via {extraction.method_label} ({extraction.char_count} characters).",
            )
    elif not invoice.raw_text.strip():
        record(
            "CHECK_12_EXTRACTION",
            "Extraction completeness & readability",
            "warning",
            CHECK_NOT_VERIFIED,
            "No raw extracted text is attached to verify field extraction against the source document.",
        )
    else:
        record(
            "CHECK_12_EXTRACTION",
            "Extraction completeness & readability",
            "info",
            CHECK_PASSED,
            f"Raw text available ({len(invoice.raw_text)} characters).",
        )

    # ------------------------------------------------------------------
    # Check 1: Missing vendor name
    # ------------------------------------------------------------------
    if not invoice.vendor_name.strip():
        record(
            "CHECK_01_VENDOR",
            "Vendor name present",
            "critical",
            CHECK_FAILED,
            "Vendor name is missing. Enter the supplier name manually before review.",
        )
    else:
        record(
            "CHECK_01_VENDOR",
            "Vendor name present",
            "info",
            CHECK_PASSED,
            f"Vendor name detected: '{invoice.vendor_name.strip()}'.",
        )

    # ------------------------------------------------------------------
    # Check 2: Missing invoice number
    # ------------------------------------------------------------------
    if not invoice.invoice_number.strip():
        record(
            "CHECK_02_INVOICE_NUMBER",
            "Invoice number present",
            "critical",
            CHECK_FAILED,
            "Invoice number is missing. Duplicate checking cannot run reliably without an invoice number.",
        )
    else:
        record(
            "CHECK_02_INVOICE_NUMBER",
            "Invoice number present",
            "info",
            CHECK_PASSED,
            f"Invoice number detected: '{invoice.invoice_number.strip()}'.",
        )

    # ------------------------------------------------------------------
    # Check 3: Missing invoice date & Check 5: Invalid dates
    # ------------------------------------------------------------------
    parsed_inv_date: Optional[date] = None
    parsed_due_date: Optional[date] = None

    if not invoice.invoice_date.strip():
        record(
            "CHECK_03_INVOICE_DATE",
            "Invoice date present",
            "critical",
            CHECK_FAILED,
            "Invoice date is missing. Please verify the issue date from the original document.",
        )
    else:
        record(
            "CHECK_03_INVOICE_DATE",
            "Invoice date present",
            "info",
            CHECK_PASSED,
            f"Invoice date detected: '{invoice.invoice_date.strip()}'.",
        )
        parsed_inv_date = parse_invoice_date(invoice.invoice_date)

    invalid_date_msgs: list[str] = []
    if invoice.invoice_date.strip() and parsed_inv_date is None:
        invalid_date_msgs.append(f"Invoice date '{invoice.invoice_date}' is not a valid/recognized date.")
    if invoice.due_date.strip():
        parsed_due_date = parse_invoice_date(invoice.due_date)
        if parsed_due_date is None:
            invalid_date_msgs.append(f"Due date '{invoice.due_date}' is not a valid/recognized date.")

    if invalid_date_msgs:
        record(
            "CHECK_05_INVALID_DATES",
            "Date format validity",
            "critical",
            CHECK_FAILED,
            " ".join(invalid_date_msgs),
        )
    elif not invoice.invoice_date.strip():
        record(
            "CHECK_05_INVALID_DATES",
            "Date format validity",
            "warning",
            CHECK_NOT_VERIFIED,
            "Date validity could not be fully verified because the invoice date is missing.",
        )
    else:
        record(
            "CHECK_05_INVALID_DATES",
            "Date format validity",
            "info",
            CHECK_PASSED,
            "Extracted date(s) are valid calendar dates.",
        )

    # ------------------------------------------------------------------
    # Check 6: Due date earlier than invoice date
    # ------------------------------------------------------------------
    if parsed_inv_date is not None and parsed_due_date is not None:
        if parsed_due_date < parsed_inv_date:
            record(
                "CHECK_06_DATE_ORDER",
                "Due date chronological order",
                "critical",
                CHECK_FAILED,
                f"Due date ({parsed_due_date.isoformat()}) is earlier than invoice date ({parsed_inv_date.isoformat()}).",
            )
        else:
            record(
                "CHECK_06_DATE_ORDER",
                "Due date chronological order",
                "info",
                CHECK_PASSED,
                f"Due date ({parsed_due_date.isoformat()}) is on or after invoice date ({parsed_inv_date.isoformat()}).",
            )
    else:
        record(
            "CHECK_06_DATE_ORDER",
            "Due date chronological order",
            "info" if not invoice.due_date.strip() else "warning",
            CHECK_NOT_VERIFIED,
            "Due date order was not verified (invoice date or due date missing/invalid).",
        )

    # ------------------------------------------------------------------
    # Check 4: Missing invoice total
    # ------------------------------------------------------------------
    if not _is_valid_decimal(invoice.grand_total):
        record(
            "CHECK_04_GRAND_TOTAL",
            "Invoice total present",
            "critical",
            CHECK_FAILED,
            "Grand total is missing or could not be parsed reliably.",
        )
    else:
        record(
            "CHECK_04_GRAND_TOTAL",
            "Invoice total present",
            "info",
            CHECK_PASSED,
            f"Grand total detected: {_fmt_money(invoice.grand_total, currency)}.",
        )

    # ------------------------------------------------------------------
    # Check 7: Negative or invalid amounts
    # ------------------------------------------------------------------
    negative_msgs: list[str] = []
    for label, val in [
        ("Subtotal", invoice.subtotal),
        ("Tax amount", invoice.tax_amount),
        ("Grand total", invoice.grand_total),
    ]:
        if val is not None:
            if not _is_valid_decimal(val):
                negative_msgs.append(f"{label} is not a valid finite decimal number.")
            elif val < Decimal("0"):
                negative_msgs.append(f"{label} is negative ({_fmt_money(val, currency)}).")

    for idx, item in enumerate(invoice.line_items, start=1):
        for field_name, val in [
            ("quantity", item.quantity),
            ("unit price", item.unit_price),
            ("amount", item.amount),
        ]:
            if val is not None:
                if not _is_valid_decimal(val):
                    negative_msgs.append(f"Line item #{idx} {field_name} is invalid.")
                elif val < Decimal("0"):
                    negative_msgs.append(f"Line item #{idx} {field_name} is negative ({val}).")

    if negative_msgs:
        record(
            "CHECK_07_NEGATIVE_AMOUNTS",
            "Non-negative & valid monetary amounts",
            "critical",
            CHECK_FAILED,
            " ".join(negative_msgs),
        )
    elif invoice.grand_total is None and invoice.subtotal is None and not invoice.line_items:
        record(
            "CHECK_07_NEGATIVE_AMOUNTS",
            "Non-negative & valid monetary amounts",
            "warning",
            CHECK_NOT_VERIFIED,
            "No monetary amounts were available to validate.",
        )
    else:
        record(
            "CHECK_07_NEGATIVE_AMOUNTS",
            "Non-negative & valid monetary amounts",
            "info",
            CHECK_PASSED,
            "All extracted monetary amounts and quantities are valid non-negative numbers.",
        )

    # ------------------------------------------------------------------
    # Check 8: Quantity * Unit Price == Line Item Amount
    # ------------------------------------------------------------------
    if not invoice.line_items:
        line_items_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_08_LINE_ITEM_MATH",
            "Line item arithmetic (Qty × Unit Price = Amount)",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: no line items were extracted from this document. Enter line items manually to verify.",
        )
    else:
        mismatch_msgs: list[str] = []
        incomplete_rows: list[int] = []
        verified_rows = 0

        for idx, item in enumerate(invoice.line_items, start=1):
            if (
                _is_valid_decimal(item.quantity)
                and _is_valid_decimal(item.unit_price)
                and _is_valid_decimal(item.amount)
            ):
                expected = item.quantity * item.unit_price
                diff = abs(expected - item.amount)
                if diff > tolerance:
                    mismatch_msgs.append(
                        f"Line #{idx} ('{item.description[:35]}'): "
                        f"{item.quantity} × {item.unit_price:.2f} = {expected:.2f}, "
                        f"but line amount is {item.amount:.2f} (diff {diff:.2f})."
                    )
                else:
                    verified_rows += 1
            else:
                incomplete_rows.append(idx)

        if mismatch_msgs:
            line_items_status = CHECK_FAILED
            record(
                "CHECK_08_LINE_ITEM_MATH",
                "Line item arithmetic (Qty × Unit Price = Amount)",
                "critical",
                CHECK_FAILED,
                " ".join(mismatch_msgs),
            )
        elif incomplete_rows:
            line_items_status = CHECK_NOT_VERIFIED
            record(
                "CHECK_08_LINE_ITEM_MATH",
                "Line item arithmetic (Qty × Unit Price = Amount)",
                "warning",
                CHECK_NOT_VERIFIED,
                f"Not verified: row(s) {incomplete_rows} are missing quantity, unit price, or amount.",
            )
        else:
            line_items_status = CHECK_PASSED
            record(
                "CHECK_08_LINE_ITEM_MATH",
                "Line item arithmetic (Qty × Unit Price = Amount)",
                "info",
                CHECK_PASSED,
                f"All {verified_rows} line item(s) match Qty × Unit Price within tolerance ±{tolerance:.2f}.",
            )

    # ------------------------------------------------------------------
    # Check 9: Sum of line items == Subtotal
    # ------------------------------------------------------------------
    all_line_amounts = [item.amount for item in invoice.line_items if _is_valid_decimal(item.amount)]
    if not invoice.line_items:
        subtotal_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_09_SUBTOTAL_MATH",
            "Sum of line items matches subtotal",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: no line items extracted to compare against subtotal.",
        )
    elif len(all_line_amounts) != len(invoice.line_items):
        subtotal_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_09_SUBTOTAL_MATH",
            "Sum of line items matches subtotal",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: one or more line items are missing an amount.",
        )
    elif not _is_valid_decimal(invoice.subtotal):
        subtotal_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_09_SUBTOTAL_MATH",
            "Sum of line items matches subtotal",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: subtotal could not be extracted from the invoice.",
        )
    else:
        line_sum = sum(all_line_amounts, Decimal("0"))
        diff = abs(line_sum - invoice.subtotal)
        if diff > tolerance:
            subtotal_status = CHECK_FAILED
            record(
                "CHECK_09_SUBTOTAL_MATH",
                "Sum of line items matches subtotal",
                "critical",
                CHECK_FAILED,
                (
                    f"Sum of line items ({_fmt_money(line_sum, currency)}) does not match "
                    f"subtotal ({_fmt_money(invoice.subtotal, currency)}); difference is "
                    f"{diff:.2f} (tolerance ±{tolerance:.2f})."
                ),
            )
        else:
            subtotal_status = CHECK_PASSED
            record(
                "CHECK_09_SUBTOTAL_MATH",
                "Sum of line items matches subtotal",
                "info",
                CHECK_PASSED,
                f"Sum of line items ({_fmt_money(line_sum, currency)}) matches subtotal within ±{tolerance:.2f}.",
            )

    # ------------------------------------------------------------------
    # Check 10: Subtotal + Tax == Grand Total
    # ------------------------------------------------------------------
    if not _is_valid_decimal(invoice.subtotal) or not _is_valid_decimal(invoice.grand_total):
        grand_total_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_10_GRAND_TOTAL_MATH",
            "Subtotal + Tax matches grand total",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: subtotal or grand total is missing.",
        )
    elif not _is_valid_decimal(invoice.tax_amount):
        grand_total_status = CHECK_NOT_VERIFIED
        record(
            "CHECK_10_GRAND_TOTAL_MATH",
            "Subtotal + Tax matches grand total",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: tax amount was not extracted (cannot assume zero tax without human confirmation).",
        )
    else:
        expected_total = invoice.subtotal + invoice.tax_amount
        diff = abs(expected_total - invoice.grand_total)
        if diff > tolerance:
            grand_total_status = CHECK_FAILED
            record(
                "CHECK_10_GRAND_TOTAL_MATH",
                "Subtotal + Tax matches grand total",
                "critical",
                CHECK_FAILED,
                (
                    f"Subtotal ({invoice.subtotal:.2f}) + Tax ({invoice.tax_amount:.2f}) = "
                    f"{expected_total:.2f}, which does not match grand total "
                    f"({invoice.grand_total:.2f}); difference is {diff:.2f} "
                    f"(tolerance ±{tolerance:.2f})."
                ),
            )
        else:
            grand_total_status = CHECK_PASSED
            record(
                "CHECK_10_GRAND_TOTAL_MATH",
                "Subtotal + Tax matches grand total",
                "info",
                CHECK_PASSED,
                (
                    f"Subtotal ({invoice.subtotal:.2f}) + Tax ({invoice.tax_amount:.2f}) "
                    f"matches grand total ({invoice.grand_total:.2f}) within ±{tolerance:.2f}."
                ),
            )

    # ------------------------------------------------------------------
    # Check 13: Currency validity (blank -> not_verified, invalid -> failed)
    # ------------------------------------------------------------------
    clean_currency = currency.strip().upper()
    if not clean_currency:
        record(
            "CHECK_13_CURRENCY",
            "Currency code validity",
            "warning",
            CHECK_NOT_VERIFIED,
            "Currency could not be detected. Confirm the invoice currency (e.g., GBP, USD, EUR, INR).",
        )
    elif clean_currency not in SUPPORTED_CURRENCIES:
        record(
            "CHECK_13_CURRENCY",
            "Currency code validity",
            "critical",
            CHECK_FAILED,
            (
                f"Currency '{currency.strip()}' is not a recognized supported code. "
                f"Expected one of: {', '.join(sorted(SUPPORTED_CURRENCIES))}."
            ),
        )
    else:
        record(
            "CHECK_13_CURRENCY",
            "Currency code validity",
            "info",
            CHECK_PASSED,
            f"Currency code '{clean_currency}' is valid and supported.",
        )

    # ------------------------------------------------------------------
    # Check 11: Possible duplicate invoice (sample SQLite register)
    # ------------------------------------------------------------------
    if register is None:
        record(
            "CHECK_11_DUPLICATE",
            "Duplicate check (sample local register)",
            "warning",
            CHECK_NOT_VERIFIED,
            "Duplicate register was not provided; duplicate check did not run.",
        )
    elif not invoice.vendor_name.strip() or not invoice.invoice_number.strip():
        record(
            "CHECK_11_DUPLICATE",
            "Duplicate check (sample local register)",
            "warning",
            CHECK_NOT_VERIFIED,
            "Not verified: both vendor name and invoice number are required to check for duplicates.",
        )
    else:
        total_str = f"{invoice.grand_total:.2f}" if _is_valid_decimal(invoice.grand_total) else ""
        duplicate_matches = register.find_duplicates(
            vendor_name=invoice.vendor_name,
            invoice_number=invoice.invoice_number,
            invoice_date=invoice.invoice_date,
            grand_total=total_str,
        )
        if duplicate_matches:
            first = duplicate_matches[0]
            record(
                "CHECK_11_DUPLICATE",
                "Duplicate check (sample local register)",
                "critical",
                CHECK_FAILED,
                (
                    f"POSSIBLE DUPLICATE: Found {len(duplicate_matches)} matching record(s) in the "
                    f"sample local register. Latest match: #{first.record_id} ({first.vendor_name} / "
                    f"{first.invoice_number}, {first.currency} {first.grand_total}, dated {first.invoice_date}). "
                    "Note: this only checks the local demo register, not the council's live payment database."
                ),
            )
        else:
            record(
                "CHECK_11_DUPLICATE",
                "Duplicate check (sample local register)",
                "info",
                CHECK_PASSED,
                (
                    "No match found in the local sample invoice register. "
                    "Remember: this does not check the council's live payment database."
                ),
            )

    overall_status = determine_verification_status(issues, reviewed_by_clerk=reviewed_by_clerk)

    critical_count = sum(1 for i in issues if i.severity == "critical")
    warning_count = sum(1 for i in issues if i.severity == "warning")
    if overall_status == "REVIEWED BY CLERK":
        summary = "Invoice marked as reviewed by clerk. Payment approval still takes place outside this prototype."
    elif overall_status == "CHECKS PASSED":
        summary = (
            "All automated checks passed on the sample register. "
            "This is NOT payment approval — human verification is still required before payment."
        )
    else:
        summary = (
            f"Manual review required: {critical_count} critical issue(s) and "
            f"{warning_count} warning/unverified item(s) found."
        )

    return ValidationReport(
        overall_status=overall_status,
        issues=issues,
        check_results=check_results,
        duplicate_matches=duplicate_matches,
        arithmetic_line_items_status=line_items_status,
        arithmetic_subtotal_status=subtotal_status,
        arithmetic_grand_total_status=grand_total_status,
        tolerance_used=tolerance,
        summary_message=summary,
    )
