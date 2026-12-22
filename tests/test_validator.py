"""Unit tests for all validation rules, Decimal math, dates, and statuses."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from src.duplicate_checker import InvoiceRegister
from src.models import (
    CHECK_FAILED,
    CHECK_NOT_VERIFIED,
    CHECK_PASSED,
    ExtractionResult,
    InvoiceData,
    LineItem,
    METHOD_PDF_TEXT,
    STATUS_CHECKS_PASSED,
    STATUS_MANUAL_REVIEW,
    STATUS_REVIEWED_BY_CLERK,
)
from src.validator import parse_invoice_date, validate_invoice


def _make_register(tmp_path: Path) -> InvoiceRegister:
    return InvoiceRegister(db_path=tmp_path / "test_reg.db", seed_path=None)


def _good_extraction() -> ExtractionResult:
    return ExtractionResult(
        success=True,
        raw_text="Sample invoice text with enough characters to satisfy extraction check.",
        method=METHOD_PDF_TEXT,
        method_label="Embedded PDF Text (PyMuPDF)",
        page_count=1,
        char_count=70,
    )


def _clean_invoice() -> InvoiceData:
    return InvoiceData(
        vendor_name="Alderbrook Grounds Care Ltd",
        invoice_number="AGC-2026-1001",
        invoice_date="2026-10-18",
        due_date="2026-11-17",
        currency="GBP",
        line_items=[
            LineItem("Mowing", Decimal("4"), Decimal("150.00"), Decimal("600.00")),
            LineItem("Trimming", Decimal("2"), Decimal("120.00"), Decimal("240.00")),
        ],
        subtotal=Decimal("840.00"),
        tax_amount=Decimal("168.00"),
        grand_total=Decimal("1008.00"),
        raw_text="Sample invoice text with enough characters to satisfy extraction check.",
    )


def test_clean_invoice_passes_checks(tmp_path: Path):
    report = validate_invoice(_clean_invoice(), _good_extraction(), _make_register(tmp_path))
    assert report.overall_status == STATUS_CHECKS_PASSED
    assert report.arithmetic_line_items_status == CHECK_PASSED
    assert report.arithmetic_subtotal_status == CHECK_PASSED
    assert report.arithmetic_grand_total_status == CHECK_PASSED


def test_clerk_review_status_overrides_warning(tmp_path: Path):
    inv = _clean_invoice()
    inv.invoice_number = ""
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path), reviewed_by_clerk=True)
    assert report.overall_status == STATUS_REVIEWED_BY_CLERK
    assert report.check_results["CHECK_02_INVOICE_NUMBER"] == CHECK_FAILED


def test_missing_critical_fields_flagged(tmp_path: Path):
    inv = InvoiceData(raw_text="Minimal text that is still long enough to be read clearly.")
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report.overall_status == STATUS_MANUAL_REVIEW
    assert report.check_results["CHECK_01_VENDOR"] == CHECK_FAILED
    assert report.check_results["CHECK_02_INVOICE_NUMBER"] == CHECK_FAILED
    assert report.check_results["CHECK_03_INVOICE_DATE"] == CHECK_FAILED
    assert report.check_results["CHECK_04_GRAND_TOTAL"] == CHECK_FAILED
    # Missing arithmetic components must be NOT VERIFIED, never PASSED
    assert report.arithmetic_line_items_status == CHECK_NOT_VERIFIED
    assert report.arithmetic_subtotal_status == CHECK_NOT_VERIFIED
    assert report.arithmetic_grand_total_status == CHECK_NOT_VERIFIED


def test_missing_tax_marks_grand_total_not_verified(tmp_path: Path):
    inv = _clean_invoice()
    inv.tax_amount = None
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report.arithmetic_grand_total_status == CHECK_NOT_VERIFIED
    assert report.overall_status == STATUS_MANUAL_REVIEW


def test_decimal_tolerance_applied_correctly(tmp_path: Path):
    inv = _clean_invoice()
    inv.grand_total = Decimal("1008.01")  # within ±0.01
    report_ok = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_ok.arithmetic_grand_total_status == CHECK_PASSED

    inv.grand_total = Decimal("1008.02")  # outside ±0.01
    report_fail = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_fail.arithmetic_grand_total_status == CHECK_FAILED
    assert report_fail.overall_status == STATUS_MANUAL_REVIEW


def test_decimal_avoids_float_precision_bug(tmp_path: Path):
    inv = _clean_invoice()
    inv.line_items = [
        LineItem("Item A", Decimal("1"), Decimal("0.10"), Decimal("0.10")),
        LineItem("Item B", Decimal("1"), Decimal("0.20"), Decimal("0.20")),
    ]
    inv.subtotal = Decimal("0.30")
    inv.tax_amount = Decimal("0.00")
    inv.grand_total = Decimal("0.30")
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report.arithmetic_subtotal_status == CHECK_PASSED
    assert report.overall_status == STATUS_CHECKS_PASSED


def test_line_item_and_subtotal_mismatch_caught(tmp_path: Path):
    inv = _clean_invoice()
    inv.line_items[0].amount = Decimal("610.00")  # 4 * 150 = 600
    inv.subtotal = Decimal("840.00")  # 610 + 240 = 850
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report.check_results["CHECK_08_LINE_ITEM_MATH"] == CHECK_FAILED
    assert report.check_results["CHECK_09_SUBTOTAL_MATH"] == CHECK_FAILED
    assert report.overall_status == STATUS_MANUAL_REVIEW


def test_date_parsing_and_order_validation(tmp_path: Path):
    assert parse_invoice_date("2026-10-18") is not None
    assert parse_invoice_date("18/10/2026") is not None
    assert parse_invoice_date("32/13/2026") is None

    inv = _clean_invoice()
    inv.invoice_date = "32/13/2026"
    report_invalid = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_invalid.check_results["CHECK_05_INVALID_DATES"] == CHECK_FAILED

    inv = _clean_invoice()
    inv.invoice_date = "2026-10-25"
    inv.due_date = "2026-10-01"
    report_order = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_order.check_results["CHECK_06_DATE_ORDER"] == CHECK_FAILED


def test_negative_amounts_flagged(tmp_path: Path):
    inv = _clean_invoice()
    inv.line_items[1].unit_price = Decimal("-50.00")
    inv.line_items[1].amount = Decimal("-100.00")
    report = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report.check_results["CHECK_07_NEGATIVE_AMOUNTS"] == CHECK_FAILED
    assert report.overall_status == STATUS_MANUAL_REVIEW


def test_invalid_and_missing_currency_flagged(tmp_path: Path):
    inv = _clean_invoice()
    inv.currency = "XYZ"
    report_invalid = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_invalid.check_results["CHECK_13_CURRENCY"] == CHECK_FAILED
    assert report_invalid.overall_status == STATUS_MANUAL_REVIEW

    inv.currency = ""
    report_blank = validate_invoice(inv, _good_extraction(), _make_register(tmp_path))
    assert report_blank.check_results["CHECK_13_CURRENCY"] == CHECK_NOT_VERIFIED
    assert report_blank.overall_status == STATUS_MANUAL_REVIEW
