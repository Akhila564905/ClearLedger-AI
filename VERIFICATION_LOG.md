# Verification Log — ClearLedger AI

All results below come from **actual executed commands** and **live browser inspection** on **2026-12-21** (Python 3.14.2, Windows, `PyMuPDF 2.3`, `Streamlit 1.53.1`, `pytesseract 0.3.13`, `Pillow 12.1.0`, `pytest 9.2.0`).

- **Tesseract OCR binary on test machine:** **NOT installed** (`where.exe tesseract` and common Windows paths checked; absent). `pytesseract 0.3.13` and `packages.txt` are configured correctly. Live OCR recognition accuracy on scanned PDFs/images is **BLOCKED locally** pending Tesseract installation or cloud deployment. Text-based PDFs work via PyMuPDF, and missing-OCR fallback behavior was verified honestly.

## Startup & Import Verification

- **Reported issue:** `ImportError: cannot import name 'render_document_preview' from 'src.extractor'`.
- **Finding:** In the current workspace copy, `render_document_preview` is implemented at `src/extractor.py:436-466` and exported in `__all__`. A fresh Python import, `py_compile`, `pytest`, and a clean `streamlit run app.py --server.port 8503` launch all succeeded with zero import errors. (This error can occur if an older Streamlit server process caches a stale `src.extractor` module in memory during hot-reload or runs from the wrong working directory.)
- **Regression guard:** `tests/test_extractor.py::test_render_document_preview_import_regression` explicitly verifies `hasattr`, `callable`, `__all__` export, and clean `app` module import.

## Automated Test Suite Results

- **Pass 1 (initial prototype, prior session):** `33 passed, 1 failed` — fixed `£-50.00` regex in `src/parser.py`, SQLite connection closing (`@contextmanager`) in `src/duplicate_checker.py`, and Streamlit 1.53 `width="stretch"`.
- **Pass 2 (current ClearLedger AI suite):** **`49 passed, 0 failed, 1 upstream warning`** (`anyio` pytest plugin `CallSpec2` deprecation), executed via `python -m pytest -v` (8.47s).
  - `tests/test_app_ui.py`: 9 passed (landing, Scenarios A–E, invalid number warning, invalid currency check, reset workspace).
  - `tests/test_duplicates.py`: 5 passed.
  - `tests/test_end_to_end.py`: 8 passed (all 8 synthetic PDFs).
  - `tests/test_extractor.py`: 13 passed (including `render_document_preview` import regression, magic-byte check, encrypted PDF handling, and oversized file rejection).
  - `tests/test_parser.py`: 4 passed.
  - `tests/test_validator.py`: 10 passed (including `CHECK_13_CURRENCY` and exact `Decimal` precision).

## Synthetic Invoice Extraction & Validation Results (Actual Run)

All 8 invoices are fictional synthetic PDFs under `data/sample_invoices/`. `test5_scanned_invoice.pdf` is `95,351` bytes (~93 KB).

| Test Invoice | Expected Output | Actual Output | Fields Extracted Correctly | Fields Missing / Incorrect / Unverified | Validation Warnings / Failed Checks | Human Verification Performed | Pass / Fail |
|---|---|---|---|---|---|---|---|
| `test1_clean_text.pdf` (Clean Invoice) | Embedded text PDF, 2 items, exact math, `CHECKS PASSED`. | `embedded_pdf_text`, `Alderbrook Grounds Care Ltd`, `AGC-2026-1001`, `2026-10-18` → `2026-11-17`, `GBP`, 2 items, Subtotal `840.00`, Tax `168.00`, Total `1008.00`; **`CHECKS PASSED`**. | Vendor, Inv#, dates, currency, 2 items, subtotal, tax, total. | None. | None (`failed: []`, `not_verified: []`, `dups: 0`). | Verified in `AppTest` Scenario A (`Confirm Human Review` works). | **PASS** |
| `test2_duplicate.pdf` (Duplicate Invoice) | Match seed #1 despite changed date & amount; `MANUAL REVIEW REQUIRED`. | `Greenleaf Parks Maintenance Ltd.`, `GPM-2026-0142`, `2026-10-20`, `GBP 1500.00` matched seed #1 (`2026-09-10`, `GBP 1440.00`); **`MANUAL REVIEW REQUIRED`**. | Vendor, Inv#, dates, currency, 1 item, subtotal, tax, total. | None (intentional duplicate). | `CHECK_11_DUPLICATE` failed (`dups: 1`). | Inspected live in browser (`Review Extracted Details`, side-by-side duplicate card, `Confirm Human Review`). | **PASS** |
| `test3_bad_arithmetic.pdf` (Incorrect Total) | Flag line-item, subtotal, and grand-total errors. | `Stonebridge Waste Solutions Ltd`, `SWS-2026-224`, Subtotal `700.00`, Tax `140.00`, Total `890.00`; **`MANUAL REVIEW REQUIRED`**. | Vendor, Inv#, dates, currency, 2 items, stated totals. | Deliberate math errors in source PDF. | `CHECK_08_LINE_ITEM_MATH` (diff `40.00`), `CHECK_09_SUBTOTAL_MATH` (diff `10.00`), `CHECK_10_GRAND_TOTAL_MATH` (diff `50.00`). | Inspected live in browser (`Mismatch` metrics + 3 `Action Required` cards). | **PASS** |
| `test4_missing_invoice_number.pdf` (Missing Invoice Number) | Leave invoice # blank; fail `CHECK_02`; `CHECK_11` `not_verified`. | `Westgate Stationery Depot`, Inv# `""`, `2026-10-19`, Subtotal `420.00`, Tax `84.00`, Total `504.00`; **`MANUAL REVIEW REQUIRED`**. | Vendor, dates, currency, 2 items, subtotal, tax, total. | Inv# blank by design (not guessed). | Failed: `CHECK_02_INVOICE_NUMBER`. Not verified: `CHECK_11_DUPLICATE`. | Verified in `AppTest` Scenario D (entered `WSD-2026-401`, saw unsaved warning, clicked `Recheck Invoice`). | **PASS** |
| `test5_scanned_invoice.pdf` (Scanned Invoice) | Run OCR fallback if available; otherwise show honest error and `MANUAL REVIEW REQUIRED`. | `method: none`, extraction returned honest error explaining Tesseract binary is missing locally; **`MANUAL REVIEW REQUIRED`**. | None (blocked by missing Tesseract binary). | All fields blank; never invented or marked successful. | Failed: `CHECK_12_EXTRACTION`, `CHECK_01`–`CHECK_04`. Not verified: `CHECK_05`–`CHECK_11`, `CHECK_13`. | Inspected live in browser (error banner, install help expander, rendered page-1 preview image visible). | **BLOCKED (OCR binary absent; fallback PASS)** |
| `test6_messy_formatting.pdf` (Messy Invoice) | Extract reliable fields; missing tax stays `not_verified`. | `*** riverstone signage works ***`, `RSW/2026-99A`, `12/10/2026` → `11/11/2026`, `GBP`, 2 items, Subtotal `495.00`, Tax `None`, Total `594.00`; **`MANUAL REVIEW REQUIRED`**. | Vendor (raw decorative asterisks kept), Inv#, dates, currency, 2 items, subtotal, total. | Tax not itemized (`None` — stays `not_verified`); vendor string includes `***` formatting from source PDF. | Not verified: `CHECK_10_GRAND_TOTAL_MATH`. | Automated E2E verified. | **PASS** |
| `test7_multi_item_tax.pdf` (Multiple Line Items) | Parse 5 line items (incl. qty `1.5`), 20% VAT, `CHECKS PASSED`. | `Highland Civic Engineering Ltd`, `HCE-2026-7712`, `2026-10-11` → `2026-11-10`, `GBP`, 5 items, Subtotal `1915.00`, Tax `383.00`, Total `2298.00`; **`CHECKS PASSED`**. | Vendor, Inv#, dates, currency, all 5 items, subtotal, tax, total. | None. | None (`failed: []`, `not_verified: []`). | Automated E2E verified. | **PASS** |
| `test8_bad_date_and_negative.pdf` (Bad Date & Negative Line) | Flag due date < invoice date and negative fee (`£-50.00`). | `Redhill Facility Cleaners`, `RFC-2026-019`, `2026-10-25`, Due `2026-10-01`, Subtotal `250.00`, Tax `50.00`, Total `300.00`; **`MANUAL REVIEW REQUIRED`**. | Vendor, Inv#, dates, currency, 2 items (incl. `-50.00`), subtotal, tax, total. | Intentional bad date order & negative fee in source PDF. | Failed: `CHECK_06_DATE_ORDER`, `CHECK_07_NEGATIVE_AMOUNTS`. | Automated E2E verified. | **PASS** |

## Live Browser QA Summary (`http://localhost:8503`)

- **Desktop (`1280×800`):** Verified landing page branding (`ClearLedger AI`), `About this prototype` expander, Demo 2 (`Review Extracted Details`, `Check Warnings`, `Complete Human Review` + `Confirm Human Review`), Demo 3 (`Mismatch` metrics + 3 warning cards), Demo 5 (honest missing-OCR message + page-1 preview). Zero console/Streamlit tracebacks, zero ImportErrors.
- **Mobile (`430×900`):** Verified hero, upload/demo cards, and 4 process cards stack cleanly vertically with no horizontal overflow or clipping.
- **Fixes applied after live QA inspection:**
  1. Reduced `st.metric` value font size so `"Not verified"` no longer truncates to `"Not verif..."`.
  2. Made **Vendor Name** input full-width above the 2-column field grid so long supplier names aren't clipped.
  3. Widened the left review column (`[1.42, 0.88]`) and configured `Line Items` column widths (`Qty`, `Unit Price`, `Amount`) to prevent horizontal clipping of `Amount`.
  4. Added spacing above the hero description on mobile (`margin-top: 0.6rem`).
  5. Shortened `Download Review Summary (JSON)` → `Download Summary (JSON)` so review action buttons align neatly.
  6. Added `html.escape()` around dynamic strings rendered inside status and warning HTML cards.
  7. Added `uploader_version` state counter to reset the file uploader cleanly after clicking `Upload Different Invoice`.

## Remaining Untested / Blocked Items

- **Live Tesseract OCR accuracy:** Blocked locally (binary not installed on this Windows machine).
- **Dark-mode visual screenshot:** CSS uses Streamlit theme variables (`var(--secondary-background-color)`, `var(--text-color)`) plus `@media (prefers-color-scheme: dark)` safeguards, though only the configured light theme was visually screenshotted.
- **Live Streamlit Community Cloud deployment:** Not yet deployed to a public URL.
