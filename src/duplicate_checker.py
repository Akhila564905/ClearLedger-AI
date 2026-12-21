"""SQLite demonstration invoice register and duplicate detection.

IMPORTANT:
This module manages a LOCAL, synthetic demonstration register in SQLite.
It does NOT connect to the council's real payment database or ERP system.
On free cloud hosting (e.g., Streamlit Community Cloud), local SQLite files
may reset when the container restarts or sleeps.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from src.models import DuplicateMatch


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "invoice_register.db"
DEFAULT_SEED_PATH = PROJECT_ROOT / "data" / "sample_register.json"

LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:limited|ltd|incorporated|inc|llc|llp|plc|corporation|corp|company|co)\b\.?",
    re.IGNORECASE,
)


def normalize_vendor_name(vendor_name: str) -> str:
    """Normalize a vendor name for duplicate comparison.

    Steps:
    1. Lowercase and replace ``&`` with ``and``.
    2. Strip common legal suffixes (Ltd, Limited, Inc, Co, etc.).
    3. Remove punctuation and collapse repeated whitespace.
    """
    if not vendor_name:
        return ""
    text = vendor_name.strip().lower()
    text = text.replace("&", " and ")
    text = LEGAL_SUFFIX_RE.sub(" ", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_invoice_number(invoice_number: str) -> str:
    """Normalize an invoice number for duplicate comparison.

    Lowercases and removes whitespace and common separators (``-``, ``/``,
    ``_``, ``.``) so variants like ``GPM-2026-0142`` and ``gpm 2026 0142``
    match. Note that aggressive normalization can increase false positives,
    which is acceptable here because matches only trigger human review.
    """
    if not invoice_number:
        return ""
    text = invoice_number.strip().lower()
    text = re.sub(r"[\s\-/_.,#:]", "", text)
    return text


class InvoiceRegister:
    """SQLite-backed sample register of previously recorded invoices."""

    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH, seed_path: Optional[Path | str] = DEFAULT_SEED_PATH):
        self.db_path = Path(db_path)
        self.seed_path = Path(seed_path) if seed_path is not None else None
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()
        if self.seed_path is not None and self.seed_path.exists():
            self.seed_if_empty(self.seed_path)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _initialize_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS invoice_register (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    vendor_name TEXT NOT NULL,
                    vendor_normalized TEXT NOT NULL,
                    invoice_number TEXT NOT NULL,
                    invoice_number_normalized TEXT NOT NULL,
                    invoice_date TEXT DEFAULT '',
                    grand_total TEXT DEFAULT '',
                    currency TEXT DEFAULT '',
                    recorded_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'REVIEWED_BY_CLERK',
                    notes TEXT DEFAULT ''
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_vendor_inv_norm
                ON invoice_register (vendor_normalized, invoice_number_normalized)
                """
            )
            conn.commit()

    def seed_if_empty(self, seed_path: Path) -> int:
        """Load synthetic demonstration rows if the register is currently empty."""
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM invoice_register").fetchone()[0]
            if count > 0:
                return 0

            records = json.loads(seed_path.read_text(encoding="utf-8"))
            inserted = 0
            for rec in records:
                vendor = str(rec.get("vendor_name", "")).strip()
                inv_no = str(rec.get("invoice_number", "")).strip()
                if not vendor or not inv_no:
                    continue
                conn.execute(
                    """
                    INSERT INTO invoice_register (
                        vendor_name,
                        vendor_normalized,
                        invoice_number,
                        invoice_number_normalized,
                        invoice_date,
                        grand_total,
                        currency,
                        recorded_at,
                        status,
                        notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vendor,
                        normalize_vendor_name(vendor),
                        inv_no,
                        normalize_invoice_number(inv_no),
                        str(rec.get("invoice_date", "")),
                        str(rec.get("grand_total", "")),
                        str(rec.get("currency", "")),
                        str(rec.get("recorded_at", datetime.now().isoformat(timespec="seconds"))),
                        str(rec.get("status", "RECORDED_PAID_DEMO")),
                        "Synthetic demonstration record",
                    ),
                )
                inserted += 1
            conn.commit()
            return inserted

    def list_records(self) -> list[dict]:
        """Return all records in the demonstration register, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, vendor_name, invoice_number, invoice_date, grand_total,
                       currency, recorded_at, status, notes
                FROM invoice_register
                ORDER BY id DESC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def find_duplicates(
        self,
        vendor_name: str,
        invoice_number: str,
        invoice_date: str = "",
        grand_total: str = "",
    ) -> list[DuplicateMatch]:
        """Find records where both normalized vendor name and invoice number match.

        Flags matches even if the invoice date or amount differs.
        """
        v_norm = normalize_vendor_name(vendor_name)
        inv_norm = normalize_invoice_number(invoice_number)
        if not v_norm or not inv_norm:
            return []

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, vendor_name, invoice_number, invoice_date, grand_total,
                       currency, recorded_at, status
                FROM invoice_register
                WHERE vendor_normalized = ? AND invoice_number_normalized = ?
                ORDER BY id DESC
                """,
                (v_norm, inv_norm),
            ).fetchall()

        matches: list[DuplicateMatch] = []
        for row in rows:
            diffs: list[str] = []
            if invoice_date and row["invoice_date"] and invoice_date.strip() != row["invoice_date"].strip():
                diffs.append(f"date differs (uploaded '{invoice_date}' vs recorded '{row['invoice_date']}')")
            if grand_total and row["grand_total"] and grand_total.strip() != row["grand_total"].strip():
                diffs.append(f"amount differs (uploaded '{grand_total}' vs recorded '{row['grand_total']}')")

            reason = (
                f"Normalized vendor name ('{v_norm}') and normalized invoice number "
                f"('{inv_norm}') both match existing register record #{row['id']}."
            )
            if diffs:
                reason += " Note: " + "; ".join(diffs) + " — still flagged as a possible duplicate."

            matches.append(
                DuplicateMatch(
                    record_id=int(row["id"]),
                    vendor_name=row["vendor_name"],
                    invoice_number=row["invoice_number"],
                    invoice_date=row["invoice_date"] or "",
                    grand_total=row["grand_total"] or "",
                    currency=row["currency"] or "",
                    recorded_at=row["recorded_at"],
                    status=row["status"],
                    reason=reason,
                )
            )
        return matches

    def add_record(
        self,
        vendor_name: str,
        invoice_number: str,
        invoice_date: str = "",
        grand_total: str = "",
        currency: str = "",
        status: str = "REVIEWED_BY_CLERK",
        notes: str = "",
    ) -> int:
        """Record a clerk-reviewed invoice in the local demonstration register."""
        vendor = vendor_name.strip()
        inv_no = invoice_number.strip()
        if not vendor or not inv_no:
            raise ValueError("Vendor name and invoice number are required to record an invoice.")

        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO invoice_register (
                    vendor_name,
                    vendor_normalized,
                    invoice_number,
                    invoice_number_normalized,
                    invoice_date,
                    grand_total,
                    currency,
                    recorded_at,
                    status,
                    notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vendor,
                    normalize_vendor_name(vendor),
                    inv_no,
                    normalize_invoice_number(inv_no),
                    invoice_date.strip(),
                    str(grand_total).strip() if grand_total is not None else "",
                    currency.strip(),
                    datetime.now().isoformat(timespec="seconds"),
                    status,
                    notes.strip(),
                ),
            )
            conn.commit()
            return int(cursor.lastrowid)

    def reset_to_seed(self) -> int:
        """Reset the register back to the synthetic seed data (demo helper)."""
        with self._connect() as conn:
            conn.execute("DELETE FROM invoice_register")
            conn.commit()
        if self.seed_path is not None and self.seed_path.exists():
            return self.seed_if_empty(self.seed_path)
        return 0
