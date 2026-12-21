"""Rule-based structured invoice parsing for InvoiceGuard AI.

IMPORTANT:
This module uses deterministic regular expressions and layout heuristics—NOT
an LLM or generative AI. If a field cannot be extracted reliably, it is left
blank / ``None`` so the validation layer flags it for manual human review.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Optional

from src.models import InvoiceData, LineItem


# Currency token detection (ordered for unambiguous matching)
CURRENCY_MAP = [
    (re.compile(r"\bGBP\b|£", re.IGNORECASE), "GBP"),
    (re.compile(r"\bUSD\b|\bUS\$", re.IGNORECASE), "USD"),
    (re.compile(r"\bEUR\b|€", re.IGNORECASE), "EUR"),
    (re.compile(r"\bINR\b|₹|\bRs\.?\b", re.IGNORECASE), "INR"),
    (re.compile(r"\bCAD\b|\bCA\$", re.IGNORECASE), "CAD"),
    (re.compile(r"\bAUD\b|\bAU\$", re.IGNORECASE), "AUD"),
    (re.compile(r"\$"), "USD"),
]

# Lines that should never be mistaken for a vendor name
NON_VENDOR_PATTERNS = re.compile(
    r"^(?:tax\s+invoice|invoice|commercial\s+invoice|receipt|statement|credit\s+note|"
    r"bill\s+to|sold\s+to|ship\s+to|deliver\s+to|remit\s+to|from|to|date|due\s+date|"
    r"invoice\s*(?:no|number|#)|page\s+\d+|abn|vat|gst|tin|po\s*(?:no|number|#)|"
    r"tel|phone|fax|email|website|www\.|http|account|bank|sort\s+code|iban|swift|"
    r"payment\s+terms|subtotal|sub-total|tax|total|description|qty|quantity|amount)\b",
    re.IGNORECASE,
)

# Date value pattern (ISO, numeric DMY/MDY, or written month)
MONTH_NAMES = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
DATE_TOKEN = (
    rf"(?:\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}}"
    rf"|\d{{1,2}}[-/\.]\d{{1,2}}[-/\.]\d{{2,4}}"
    rf"|\d{{1,2}}\s+{MONTH_NAMES}\s+\d{{4}}"
    rf"|{MONTH_NAMES}\s+\d{{1,2}},?\s+\d{{4}})"
)

# Monetary value pattern (supports optional currency symbol, minus before or
# after the symbol such as "-£50.00" or "£-50.00", commas, and decimals)
MONEY_TOKEN = (
    r"(?:[-−]\s*(?:£|\$|€|₹|GBP|USD|EUR|INR|CAD|AUD)?"
    r"|(?:£|\$|€|₹|GBP|USD|EUR|INR|CAD|AUD)\s*[-−]?"
    r")?\s*\d[\d,]*(?:\.\d{1,2})?"
)

# Header keywords that mark the start/end of line-item sections
ITEM_HEADER_RE = re.compile(
    r"(?:description|item|service|particulars).{0,40}(?:qty|quantity|units?|hrs?|hours?).{0,40}(?:rate|unit\s*price|price).{0,40}(?:amount|total|line\s*total)",
    re.IGNORECASE,
)
ITEM_STOP_RE = re.compile(
    r"^\s*(?:sub[\s-]*total|net\s+total|taxable|vat\b|gst\b|sales\s+tax|tax\b|"
    r"grand\s+total|total\s+due|amount\s+due|balance\s+due|total\b|notes?\b|"
    r"payment\s+instructions?|thank\s+you|bank\s+details?)",
    re.IGNORECASE,
)


def parse_decimal_amount(raw: str) -> Optional[Decimal]:
    """Safely parse a monetary or quantity string into a ``Decimal``.

    Returns ``None`` when parsing fails instead of guessing or crashing.
    """
    if raw is None:
        return None
    cleaned = str(raw).strip()
    if not cleaned:
        return None

    # Handle unicode minus and accounting parentheses for negatives
    is_negative = False
    cleaned = cleaned.replace("−", "-").replace("–", "-")
    if cleaned.startswith("(") and cleaned.endswith(")"):
        is_negative = True
        cleaned = cleaned[1:-1].strip()

    # Strip currency symbols and codes
    cleaned = re.sub(r"(?:£|\$|€|₹|\bGBP\b|\bUSD\b|\bEUR\b|\bINR\b|\bCAD\b|\bAUD\b|\bRs\.?\b)", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace(",", "").replace(" ", "").strip()

    if not cleaned:
        return None

    try:
        value = Decimal(cleaned)
        if is_negative and value > 0:
            value = -value
        return value
    except (InvalidOperation, ValueError):
        return None


def _clean_lines(raw_text: str) -> list[str]:
    """Normalize line endings and strip blank-only lines."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in raw_text.splitlines()]
    return [ln for ln in lines if ln]


def _extract_currency(text: str) -> str:
    """Detect the primary invoice currency from text tokens or symbols."""
    # Prefer explicit currency line if present
    explicit = re.search(r"(?:currency)\s*[:#-]?\s*(GBP|USD|EUR|INR|CAD|AUD)\b", text, re.IGNORECASE)
    if explicit:
        return explicit.group(1).upper()

    for pattern, code in CURRENCY_MAP:
        if pattern.search(text):
            return code
    return ""


def _extract_vendor_name(lines: list[str]) -> str:
    """Extract vendor name from explicit label or top header lines."""
    # 1. Explicit label
    for line in lines[:20]:
        match = re.match(r"^(?:vendor|supplier|from|company|billed\s+by)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" -:|")
            if len(candidate) >= 2 and not NON_VENDOR_PATTERNS.match(candidate):
                return candidate

    # 2. First meaningful header line near the top
    for line in lines[:8]:
        cleaned = line.strip(" -:|")
        if len(cleaned) < 3 or len(cleaned) > 80:
            continue
        if NON_VENDOR_PATTERNS.match(cleaned):
            continue
        # Skip lines that look purely like dates, phone numbers, emails, or URLs
        if "@" in cleaned or re.fullmatch(r"[\d\s\-\+\(\)/\.]+", cleaned):
            continue
        if re.search(r"^(?:\d+\s+)?[A-Za-z]+\s+(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Way|Drive|Dr|Close|Place|Park)\b", cleaned, re.IGNORECASE):
            continue
        if re.fullmatch(DATE_TOKEN, cleaned, re.IGNORECASE):
            continue
        # Skip "Bill To" city council lines if they appear early
        if re.search(r"\b(?:city\s+council|accounts\s+payable)\b", cleaned, re.IGNORECASE):
            continue
        return cleaned

    return ""


def _extract_invoice_number(text: str, lines: list[str]) -> str:
    """Extract invoice number using explicit labels only (never invent one)."""
    patterns = [
        # e.g. "Invoice Number: INV-2026-0042" or "Invoice #: 12345"
        re.compile(
            r"\b(?:invoice|inv)\.?\s*(?:number|no\.?|#|id|ref\.?)\s*[:=\-#]?\s*([A-Z0-9][A-Z0-9/\-_]{1,30})",
            re.IGNORECASE,
        ),
        # e.g. "Inv# INV-101"
        re.compile(r"\binv\s*#\s*([A-Z0-9][A-Z0-9/\-_]{1,30})", re.IGNORECASE),
    ]

    # Reject words commonly following "Invoice No" when the value is actually missing
    invalid_tokens = {
        "DATE", "DUE", "TO", "FROM", "AMOUNT", "TOTAL", "PAGE", "TERMS",
        "NUMBER", "NO", "NA", "N/A", "NONE", "TBD", "PENDING", "BLANK", "MISSING",
    }

    for line in lines:
        for pattern in patterns:
            match = pattern.search(line)
            if not match:
                continue
            token = match.group(1).strip(" .,:;")
            if token.upper() in invalid_tokens:
                continue
            # Must contain at least one digit to avoid grabbing prose words
            if not re.search(r"\d", token):
                continue
            return token

    return ""


def _extract_date_by_labels(lines: list[str], label_regex: str) -> str:
    """Extract a date value associated with the given label regex."""
    pattern = re.compile(rf"(?:{label_regex})\s*[:\-]?\s*({DATE_TOKEN})", re.IGNORECASE)
    for line in lines:
        match = pattern.search(line)
        if match:
            return match.group(1).strip()

    # Fallback: label on one line, date on the immediately following line
    label_only = re.compile(rf"^(?:{label_regex})\s*[:\-]?\s*$", re.IGNORECASE)
    date_only = re.compile(rf"^\s*({DATE_TOKEN})\s*$", re.IGNORECASE)
    for idx, line in enumerate(lines[:-1]):
        if label_only.match(line):
            next_match = date_only.match(lines[idx + 1])
            if next_match:
                return next_match.group(1).strip()
    return ""


def _extract_labeled_amount(lines: list[str], include_re: str, exclude_re: Optional[str] = None) -> Optional[Decimal]:
    """Find the last matching labeled monetary total on its line (or next line)."""
    inc = re.compile(include_re, re.IGNORECASE)
    exc = re.compile(exclude_re, re.IGNORECASE) if exclude_re else None
    money_re = re.compile(rf"({MONEY_TOKEN})\s*$")
    any_money_re = re.compile(rf"({MONEY_TOKEN})")

    candidates: list[Decimal] = []
    for idx, line in enumerate(lines):
        if exc and exc.search(line):
            continue
        match = inc.search(line)
        if not match:
            continue

        # Search only after the label text on the same line
        tail = line[match.end():].strip(" :=-")
        # Remove percentages like "(20%)" or "20%" so tax rate isn't confused with tax amount
        tail = re.sub(r"\(\s*\d+(?:\.\d+)?\s*%\s*\)", "", tail)
        tail = re.sub(r"\b\d+(?:\.\d+)?\s*%", "", tail).strip()

        amt_match = money_re.search(tail) or any_money_re.search(tail)
        if amt_match:
            parsed = parse_decimal_amount(amt_match.group(1))
            if parsed is not None:
                candidates.append(parsed)
        elif idx + 1 < len(lines):
            next_line = lines[idx + 1].strip()
            if re.fullmatch(MONEY_TOKEN, next_line, re.IGNORECASE):
                parsed = parse_decimal_amount(next_line)
                if parsed is not None:
                    candidates.append(parsed)

    return candidates[-1] if candidates else None


def _try_parse_line_item_row(line: str) -> Optional[LineItem]:
    """Parse a single line item row in ``Description  Qty  UnitPrice  Amount`` form."""
    if ITEM_STOP_RE.match(line):
        return None
    if re.search(r"\b(?:invoice|date|due|bill\s+to|phone|email|bank|sort\s+code|account)\b", line, re.IGNORECASE):
        return None

    # Pattern A: inline arithmetic/compact form: Description | Qty | UnitPrice | Amount
    pipe_parts = [p.strip() for p in line.split("|") if p.strip()]
    if len(pipe_parts) >= 4:
        desc = pipe_parts[0]
        qty = parse_decimal_amount(pipe_parts[-3])
        unit_price = parse_decimal_amount(pipe_parts[-2])
        amount = parse_decimal_amount(pipe_parts[-1])
        if desc and qty is not None and unit_price is not None and amount is not None:
            return LineItem(
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                amount=amount,
                raw_line=line,
            )

    # Pattern B: Description  Qty  [x/@]  UnitPrice  Amount  (whitespace separated)
    # Example: "Streetlight LED Bulb Replacement  10  45.00  450.00"
    # Example: "Consulting Services 4 £125.00 £500.00"
    pattern = re.compile(
        r"^(?P<desc>.+?)\s+"
        r"(?P<qty>[-−]?\d+(?:\.\d+)?)\s*(?:[x×@]|hrs?|hours?|units?|days?|ea\.?)?\s+"
        rf"(?P<unit>{MONEY_TOKEN})\s+"
        rf"(?P<amt>{MONEY_TOKEN})$",
        re.IGNORECASE,
    )
    match = pattern.match(line)
    if match:
        desc = match.group("desc").strip(" -:|")
        if len(desc) < 2 or desc.lower() in {"description", "item", "service"}:
            return None
        qty = parse_decimal_amount(match.group("qty"))
        unit_price = parse_decimal_amount(match.group("unit"))
        amount = parse_decimal_amount(match.group("amt"))
        if qty is not None and unit_price is not None and amount is not None:
            return LineItem(
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                amount=amount,
                raw_line=line,
            )

    return None


def _extract_line_items(raw_lines: list[str]) -> list[LineItem]:
    """Extract line items from tabular blocks or multi-line PyMuPDF output.

    ReportLab/PyMuPDF sometimes emit each PDF table cell on its own line rather
    than all four cells on one line. Both single-line rows and stacked 4-line
    cell sequences inside a detected table section are handled carefully.
    """
    items: list[LineItem] = []

    # Locate optional table header line
    header_idx: Optional[int] = None
    for idx, line in enumerate(raw_lines):
        if ITEM_HEADER_RE.search(line):
            header_idx = idx
            break

    # First pass: try single-line row parsing across the section (or full doc)
    scan_lines = raw_lines[header_idx + 1:] if header_idx is not None else raw_lines
    for line in scan_lines:
        if header_idx is not None and ITEM_STOP_RE.match(line):
            break
        item = _try_parse_line_item_row(line)
        if item:
            items.append(item)

    if items:
        return items

    # Second pass: handle stacked 4-cell-per-row PDF extraction (e.g., tables
    # where PyMuPDF outputs Description, Qty, Unit Price, Amount on separate lines).
    start_idx = 0
    for idx, line in enumerate(raw_lines):
        if re.fullmatch(r"(?:description|item|service|particulars)", line, re.IGNORECASE):
            # Look ahead up to 6 lines for column headers ending in Amount / Total
            window = " ".join(raw_lines[idx: idx + 6])
            if re.search(r"(?:qty|quantity)", window, re.IGNORECASE) and re.search(r"(?:amount|total)", window, re.IGNORECASE):
                # Advance past the header words
                start_idx = idx + 1
                while start_idx < len(raw_lines) and re.fullmatch(
                    r"(?:description|item|service|particulars|qty|quantity|units?|unit\s*price|rate|price|amount|line\s*total|total)",
                    raw_lines[start_idx],
                    re.IGNORECASE,
                ):
                    start_idx += 1
                break

    if start_idx == 0 and header_idx is not None:
        start_idx = header_idx + 1

    if start_idx > 0:
        i = start_idx
        while i < len(raw_lines):
            line = raw_lines[i]
            if ITEM_STOP_RE.match(line):
                break
            if i + 3 < len(raw_lines):
                desc = raw_lines[i]
                qty_s = raw_lines[i + 1]
                unit_s = raw_lines[i + 2]
                amt_s = raw_lines[i + 3]
                if (
                    not ITEM_STOP_RE.match(desc)
                    and re.search(r"[A-Za-z]", desc)
                    and re.fullmatch(r"[-−]?\d+(?:\.\d+)?", qty_s.strip())
                    and re.fullmatch(MONEY_TOKEN, unit_s.strip(), re.IGNORECASE)
                    and re.fullmatch(MONEY_TOKEN, amt_s.strip(), re.IGNORECASE)
                ):
                    qty = parse_decimal_amount(qty_s)
                    unit_price = parse_decimal_amount(unit_s)
                    amount = parse_decimal_amount(amt_s)
                    if qty is not None and unit_price is not None and amount is not None:
                        items.append(
                            LineItem(
                                description=desc.strip(),
                                quantity=qty,
                                unit_price=unit_price,
                                amount=amount,
                                raw_line=f"{desc} | {qty_s} | {unit_s} | {amt_s}",
                            )
                        )
                        i += 4
                        continue
            i += 1

    return items


def parse_invoice_text(raw_text: str) -> InvoiceData:
    """Extract structured invoice fields from raw text using deterministic rules.

    Never invents missing values; unrecognized fields remain empty / ``None``.
    """
    if not raw_text or not raw_text.strip():
        return InvoiceData(raw_text=raw_text or "")

    lines = _clean_lines(raw_text)

    vendor_name = _extract_vendor_name(lines)
    invoice_number = _extract_invoice_number(raw_text, lines)
    invoice_date = _extract_date_by_labels(
        lines,
        r"(?:invoice\s+date|inv\.?\s+date|date\s+of\s+invoice|issue\s+date|billed\s+date|date)",
    )
    due_date = _extract_date_by_labels(
        lines,
        r"(?:due\s+date|payment\s+due(?:\s+date)?|pay\s+by|due)",
    )
    currency = _extract_currency(raw_text)
    line_items = _extract_line_items(lines)

    subtotal = _extract_labeled_amount(
        lines,
        include_re=r"\b(?:sub[\s\-]*total|net\s+(?:amount|total)|total\s+before\s+tax|ex[\s\-]*tax)\b",
    )
    tax_amount = _extract_labeled_amount(
        lines,
        include_re=r"\b(?:vat|gst|sales\s+tax|tax\s+amount|tax)\b",
        exclude_re=r"\b(?:tax\s+invoice|tax\s+id|tax\s+number|tax\s+no|tax\s+reg|before\s+tax|ex[\s\-]*tax|taxable)\b",
    )
    grand_total = _extract_labeled_amount(
        lines,
        include_re=r"\b(?:grand\s+total|invoice\s+total|total\s+amount\s+due|total\s+due|amount\s+due|balance\s+due|total\s+payable|total\s+incl(?:uding)?\.?\s*(?:vat|gst|tax)|total)\b",
        exclude_re=r"\b(?:sub[\s\-]*total|line\s+total|net\s+total|total\s+before\s+tax|total\s+items|total\s+qty|total\s+hours)\b",
    )

    return InvoiceData(
        vendor_name=vendor_name,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=currency,
        line_items=line_items,
        subtotal=subtotal,
        tax_amount=tax_amount,
        grand_total=grand_total,
        raw_text=raw_text,
    )
