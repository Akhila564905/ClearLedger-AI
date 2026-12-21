"""Unit tests for rule-based invoice parsing."""

from __future__ import annotations

from decimal import Decimal

from src.parser import parse_decimal_amount, parse_invoice_text


def test_parse_decimal_amount_variants():
    assert parse_decimal_amount("£1,234.56") == Decimal("1234.56")
    assert parse_decimal_amount("GBP 450.00") == Decimal("450.00")
    assert parse_decimal_amount("-50.00") == Decimal("-50.00")
    assert parse_decimal_amount("£-50.00") == Decimal("-50.00")
    assert parse_decimal_amount("-£50.00") == Decimal("-50.00")
    assert parse_decimal_amount("(120.25)") == Decimal("-120.25")
    assert parse_decimal_amount("") is None
    assert parse_decimal_amount("not-a-number") is None


def test_parse_complete_invoice_text():
    raw = """
    Alderbrook Grounds Care Ltd
    12 Willow Park
    TAX INVOICE
    Invoice Number: AGC-2026-1001
    Invoice Date: 2026-10-18
    Due Date: 2026-11-17
    Description Qty Unit Price Amount
    Sports Field Mowing 4 £150.00 £600.00
    Hedge Trimming 2 £120.00 £240.00
    Subtotal: £840.00
    VAT (20%): £168.00
    Grand Total: £1,008.00
    """
    inv = parse_invoice_text(raw)
    assert inv.vendor_name == "Alderbrook Grounds Care Ltd"
    assert inv.invoice_number == "AGC-2026-1001"
    assert inv.invoice_date == "2026-10-18"
    assert inv.due_date == "2026-11-17"
    assert inv.currency == "GBP"
    assert len(inv.line_items) == 2
    assert inv.subtotal == Decimal("840.00")
    assert inv.tax_amount == Decimal("168.00")
    assert inv.grand_total == Decimal("1008.00")


def test_missing_invoice_number_stays_blank():
    raw = """
    Westgate Stationery Depot
    Invoice Number:
    Invoice Date: 2026-10-19
    Due Date: 2026-11-18
    Subtotal: £420.00
    VAT (20%): £84.00
    Grand Total: £504.00
    """
    inv = parse_invoice_text(raw)
    assert inv.invoice_number == ""
    assert inv.vendor_name == "Westgate Stationery Depot"


def test_blank_text_returns_empty_invoice_without_inventing_values():
    inv = parse_invoice_text("   \n  ")
    assert inv.vendor_name == ""
    assert inv.invoice_number == ""
    assert inv.grand_total is None
    assert inv.line_items == []
