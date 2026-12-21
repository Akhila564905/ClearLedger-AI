"""Data models for InvoiceGuard AI.

All monetary values use Python's ``Decimal`` type to avoid floating-point
rounding errors (e.g., ``0.1 + 0.2 != 0.3``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional


# Verification statuses (Feature G)
STATUS_CHECKS_PASSED = "CHECKS PASSED"
STATUS_MANUAL_REVIEW = "MANUAL REVIEW REQUIRED"
STATUS_REVIEWED_BY_CLERK = "REVIEWED BY CLERK"

# Extraction methods (Feature B)
METHOD_PDF_TEXT = "embedded_pdf_text"
METHOD_OCR_PDF = "ocr_scanned_pdf"
METHOD_OCR_IMAGE = "ocr_image"
METHOD_NONE = "none"

# Arithmetic check statuses (Feature E)
CHECK_PASSED = "passed"
CHECK_FAILED = "failed"
CHECK_NOT_VERIFIED = "not_verified"


@dataclass
class LineItem:
    """A single billed line item on an invoice."""

    description: str = ""
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    amount: Optional[Decimal] = None
    raw_line: str = ""


@dataclass
class InvoiceData:
    """Structured fields extracted from or edited for a single invoice.

    Missing or unreliable values are kept as ``None`` (or empty string for
    text fields) rather than guessed or invented.
    """

    vendor_name: str = ""
    invoice_number: str = ""
    invoice_date: str = ""
    due_date: str = ""
    currency: str = ""
    line_items: list[LineItem] = field(default_factory=list)
    subtotal: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    grand_total: Optional[Decimal] = None
    raw_text: str = ""


@dataclass
class ExtractionResult:
    """Output of the document text extraction layer."""

    success: bool
    raw_text: str = ""
    method: str = METHOD_NONE
    method_label: str = "None"
    page_count: int = 0
    char_count: int = 0
    used_ocr_fallback: bool = False
    ocr_available: bool = True
    ocr_mean_confidence: Optional[float] = None
    ocr_word_count: int = 0
    warnings: list[str] = field(default_factory=list)
    error: str = ""


@dataclass
class ValidationIssue:
    """A single finding produced by the validation engine."""

    check_id: str
    title: str
    severity: str  # "critical", "warning", "info"
    status: str  # "failed", "not_verified", "passed"
    message: str


@dataclass
class DuplicateMatch:
    """A match found in the local SQLite demonstration invoice register."""

    record_id: int
    vendor_name: str
    invoice_number: str
    invoice_date: str
    grand_total: str
    currency: str
    recorded_at: str
    status: str
    reason: str


@dataclass
class ValidationReport:
    """Complete result of running all automated checks on an invoice."""

    overall_status: str
    issues: list[ValidationIssue] = field(default_factory=list)
    check_results: dict[str, str] = field(default_factory=dict)
    duplicate_matches: list[DuplicateMatch] = field(default_factory=list)
    arithmetic_line_items_status: str = CHECK_NOT_VERIFIED
    arithmetic_subtotal_status: str = CHECK_NOT_VERIFIED
    arithmetic_grand_total_status: str = CHECK_NOT_VERIFIED
    tolerance_used: Decimal = Decimal("0.01")
    summary_message: str = ""

    @property
    def critical_issues(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "critical"]

    @property
    def warning_issues(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def passed_checks(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.status == CHECK_PASSED]
