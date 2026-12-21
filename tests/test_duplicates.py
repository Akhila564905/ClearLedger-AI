"""Unit tests for SQLite duplicate register and normalization."""

from __future__ import annotations

from pathlib import Path

from src.duplicate_checker import (
    DEFAULT_SEED_PATH,
    InvoiceRegister,
    normalize_invoice_number,
    normalize_vendor_name,
)


def test_normalization_rules():
    assert normalize_vendor_name("Greenleaf Parks Maintenance Ltd.") == "greenleaf parks maintenance"
    assert normalize_vendor_name("  greenleaf   parks & maintenance, LLC ") == "greenleaf parks and maintenance"
    assert normalize_invoice_number("GPM-2026-0142") == "gpm20260142"
    assert normalize_invoice_number(" gpm / 2026 0142 ") == "gpm20260142"


def test_seed_loads_demo_records(tmp_path: Path):
    reg = InvoiceRegister(db_path=tmp_path / "reg.db", seed_path=DEFAULT_SEED_PATH)
    records = reg.list_records()
    assert len(records) >= 5


def test_duplicate_detected_even_with_different_amount_and_date(tmp_path: Path):
    reg = InvoiceRegister(db_path=tmp_path / "reg.db", seed_path=DEFAULT_SEED_PATH)
    matches = reg.find_duplicates(
        vendor_name="Greenleaf Parks Maintenance Ltd.",
        invoice_number="gpm 2026-0142",
        invoice_date="2026-10-20",
        grand_total="1500.00",
    )
    assert len(matches) == 1
    assert matches[0].invoice_number == "GPM-2026-0142"
    assert "date differs" in matches[0].reason
    assert "amount differs" in matches[0].reason


def test_no_false_match_when_only_vendor_matches(tmp_path: Path):
    reg = InvoiceRegister(db_path=tmp_path / "reg.db", seed_path=DEFAULT_SEED_PATH)
    matches = reg.find_duplicates(
        vendor_name="Greenleaf Parks Maintenance Ltd",
        invoice_number="GPM-2026-9999",
    )
    assert matches == []


def test_add_record_and_detect_subsequent_upload(tmp_path: Path):
    reg = InvoiceRegister(db_path=tmp_path / "reg.db", seed_path=None)
    new_id = reg.add_record(
        vendor_name="Alderbrook Grounds Care Ltd",
        invoice_number="AGC-2026-1001",
        invoice_date="2026-10-18",
        grand_total="1008.00",
        currency="GBP",
    )
    assert new_id > 0
    matches = reg.find_duplicates("Alderbrook Grounds Care", "agc-2026/1001")
    assert len(matches) == 1
    assert matches[0].record_id == new_id
