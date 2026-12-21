"""End-to-end integration tests across all synthetic test invoices."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.duplicate_checker import DEFAULT_SEED_PATH, InvoiceRegister
from src.extractor import extract_text_from_document
from src.parser import parse_invoice_text
from src.validator import validate_invoice

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLES_DIR = PROJECT_ROOT / "data" / "sample_invoices"
FIXTURES_PATH = PROJECT_ROOT / "tests" / "expected_fixtures.json"


def _load_fixtures() -> dict:
    return json.loads(FIXTURES_PATH.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "filename",
    [
        "test1_clean_text.pdf",
        "test2_duplicate.pdf",
        "test3_bad_arithmetic.pdf",
        "test4_missing_invoice_number.pdf",
        "test5_scanned_invoice.pdf",
        "test6_messy_formatting.pdf",
        "test7_multi_item_tax.pdf",
        "test8_bad_date_and_negative.pdf",
    ],
)
def test_end_to_end_sample_invoice(filename: str, tmp_path: Path):
    fixtures = _load_fixtures()
    expected = fixtures[filename]
    pdf_path = SAMPLES_DIR / filename
    assert pdf_path.exists(), f"Missing sample invoice: {pdf_path}"

    reg = InvoiceRegister(db_path=tmp_path / "e2e_reg.db", seed_path=DEFAULT_SEED_PATH)
    extraction = extract_text_from_document(filename, pdf_path.read_bytes())
    invoice = parse_invoice_text(extraction.raw_text) if extraction.success else None

    from src.models import InvoiceData

    report = validate_invoice(
        invoice=invoice if invoice is not None else InvoiceData(),
        extraction=extraction,
        register=reg,
    )

    if "expected_status" in expected:
        assert report.overall_status == expected["expected_status"], (
            f"{filename}: expected {expected['expected_status']}, got {report.overall_status}. "
            f"Issues: {[(i.check_id, i.status, i.message) for i in report.issues]}"
        )

    if "expected_vendor" in expected and invoice is not None:
        assert invoice.vendor_name == expected["expected_vendor"]

    if "expected_invoice_number" in expected and invoice is not None:
        assert invoice.invoice_number == expected["expected_invoice_number"]

    if "expected_grand_total" in expected and invoice is not None:
        assert invoice.grand_total is not None
        assert f"{invoice.grand_total:.2f}" == expected["expected_grand_total"]

    if "expected_line_item_count" in expected and invoice is not None:
        assert len(invoice.line_items) == expected["expected_line_item_count"]

    for failed_check in expected.get("expected_failed_checks", []):
        assert report.check_results.get(failed_check) == "failed", (
            f"{filename}: expected {failed_check} to fail, got {report.check_results.get(failed_check)}"
        )
