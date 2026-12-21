# Verification Log

All results below come from **actual command executions** and **live browser inspection** on **2026-12-21** (Python 3.14.2, Windows, `PyMuPDF 2.3`, `Streamlit 1.53.1`, `pytest 9.2.0`).

- **Tesseract OCR binary on test machine:** **NOT installed** (`where.exe tesseract` and common Windows paths checked and absent). Live OCR recognition accuracy on scanned PDFs/images could **not** be measured locally. Text-based PDFs work via PyMuPDF, and missing-OCR fallback behavior was verified honestly.

## Automated Test Suite Results

- **Pass 1 (initial prototype):** `33 passed, 1 failed` — `test8_bad_date_and_negative.pdf` missed `£-50.00` (minus after currency symbol). Fixed `MONEY_TOKEN` regex in `src/parser.py`.
- **Additional fix (Pass 1):** Wrapped SQLite connections in `@contextmanager` (`finally: conn.close()`) in `src/duplicate_checker.py` to prevent Windows `WinError 32` temp-file locks.
- **Additional fix (Pass 1):** Updated `use_container_width=True` to `width="stretch"` for Streamlit 1.53 compatibility.
- **Pass 2 (UX redesign + `tests/test_app_ui.py` + preview helper):** **`42 passed, 0 failed, 1 upstream warning`** (`anyio` pytest plugin `CallSpec2` deprecation), executed via `python -m pytest -q` (11.47s) after all visual QA fixes.
- **Sample file size optimization:** Compressed `test5_scanned_invoice.pdf` from `6.5 MB` (uncompressed PNG-in-PDF) to **`95 KB`** (JPEG quality 82 inside PDF with `deflate=True`).

## End-to-End User Journey Verification (Scenarios A–E)

| Scenario | User Journey | Expected Behavior | Actual Behavior | Status | Issues Found & Fixes |
|---|---|---|---|---|---|
| **A** | Landing → `1. Clean Invoice` → Extract → Verify math → Confirm human review | Clean extraction, exact `Decimal` math, `Checks Passed`, human review records prototype confirmation without approving payment. | Verified via `test_scenario_a_clean_invoice_and_human_review` (`AppTest`): Vendor=`Alderbrook Grounds Care Ltd`, Inv#=`AGC-2026-1001`, Total=`1008.00`; confirmation alert shown. | **PASS** | None. |
| **B** | Landing → `2. Possible Duplicate` → Check Warnings → Confirm review | Match register record #1 despite changed date & amount; show side-by-side comparison; require manual review. | Verified via `AppTest` AND live browser QA at `http://localhost:8502`: red `Needs Manual Review` banner, duplicate comparison card, `What/Why/Action` card, `Confirm Human Review` updated stepper to all green & unlocked `Save to Demo Register`. | **PASS** | Visual QA noticed backtick values rendered green monospace; changed to clean bold text. |
| **C** | Landing → `3. Incorrect Total` → Check Warnings | Detect line-item, subtotal, and grand-total mismatches with exact differences. | Verified via `test_scenario_c_incorrect_total_mismatch` (`AppTest`) and E2E test: all 3 math metrics show `Mismatch`; diffs `40.00`, `10.00`, and `50.00` reported clearly. | **PASS** | None. |
| **D** | Landing → `4. Missing Invoice Number` → Edit invoice # → Apply Edits & Re-run Checks | Invoice # stays blank initially; clerk enters `WSD-2026-401`, clicks **Apply Edits & Re-run Checks**, correction is logged and validation updates. | Verified via `test_scenario_d_missing_invoice_number_edit_and_rerun` (`AppTest`): field updated, success message confirmed clerk correction recorded. | **PASS** | None. |
| **E** | Landing → `5. Scanned Invoice` | Run OCR fallback if Tesseract exists; otherwise display honest concise error, install help expander, and `Needs Manual Review`. | Verified via `AppTest` AND live browser QA: clear error explaining Tesseract binary is missing locally, expandable Windows/macOS/Linux/Cloud help, sharp rendered preview inside Step 2. **Actual OCR text recognition remains untested locally.** | **PARTIAL / PASS (fallback verified; OCR untested locally)** | Visual QA spotted oversized redundant preview expander above the tabs; removed it so Step 2 preview is the single source and tabs stay visible higher on screen. |

## Synthetic Invoice Extraction & Validation Results

| Test ID | File Name | Expected Result | Actual Result | Pass / Fail |
|---|---|---|---|---|
| TEST 1 | `test1_clean_text.pdf` | Embedded text PDF, 2 items, exact math, `CHECKS PASSED`. | `Alderbrook Grounds Care Ltd` / `AGC-2026-1001`, 2 items, Subtotal `840.00`, Tax `168.00`, Total `1008.00`; `CHECKS PASSED`. | **PASS** |
| TEST 2 | `test2_duplicate.pdf` | Match seed #1 (`Greenleaf Parks Maintenance Ltd` / `GPM-2026-0142`) with changed amount/date; `MANUAL REVIEW REQUIRED`. | Matched #1 (`1440.00` vs `1500.00`, `2026-09-10` vs `2026-10-20`); `CHECK_11_DUPLICATE` failed; `MANUAL REVIEW REQUIRED`. | **PASS** |
| TEST 3 | `test3_bad_arithmetic.pdf` | Flag line-item, subtotal, and grand-total errors. | `CHECK_08` diff `40.00`, `CHECK_09` diff `10.00`, `CHECK_10` diff `50.00`; `MANUAL REVIEW REQUIRED`. | **PASS** |
| TEST 4 | `test4_missing_invoice_number.pdf` | Leave invoice # blank; fail `CHECK_02`; `CHECK_11` `not_verified`. | Inv# `""`, `CHECK_02` failed, `CHECK_11` `not_verified`; `MANUAL REVIEW REQUIRED`. | **PASS** |
| TEST 5 | `test5_scanned_invoice.pdf` | OCR fallback or honest error; never silent empty. | Missing Tesseract detected; clear error shown; `CHECK_12` failed; arithmetic & duplicate checks `not_verified`. | **PARTIAL / PASS (OCR untested locally)** |
| TEST 6 | `test6_messy_formatting.pdf` | Extract reliable fields; missing tax stays `not_verified`. | Vendor `*** riverstone signage works ***`, Inv# `RSW/2026-99A`, 2 items, Subtotal `495.00`, Tax `None`, Total `594.00`; `CHECK_10` `not_verified`. | **PASS** |
| TEST 7 | `test7_multi_item_tax.pdf` | 5 line items (incl. qty `1.5`), 20% VAT, `CHECKS PASSED`. | All 5 items parsed, Subtotal `1915.00`, Tax `383.00`, Total `2298.00`; `CHECKS PASSED`. | **PASS** |
| TEST 8 | `test8_bad_date_and_negative.pdf` | Flag due date < invoice date and negative amount (`£-50.00`). | `CHECK_06` failed (`2026-10-01` < `2026-10-25`), `CHECK_07` failed (`-50.00`); `MANUAL REVIEW REQUIRED`. | **PASS** |

## Visual QA Summary (`http://localhost:8502`, `1280×800`)

- Verified **no overlapping elements, clipping, horizontal overflow, or Python tracebacks**.
- Verified all tested buttons work (`About this prototype`, demo dropdown, `Load Demo Invoice`, `Step 2 / 3 / 4` tabs, `Confirm Human Review`, `Upload Different Invoice`).
- `Save to Demo Register` correctly stayed disabled before review confirmation and enabled afterward (not clicked, leaving seed data intact).
- Fixes applied from visual QA:
  1. Removed redundant full-width preview expander above tabs for failed OCR extractions.
  2. Replaced green monospace backticks in the duplicate comparison card with clean bold text.
  3. Added concise balancing helper text inside `1. Upload Invoice` and `Clerk Corrections Made` cards.

## Not Tested Yet

- **Live Tesseract OCR accuracy** (binary absent on local Windows environment).
- **Tablet/mobile viewport visual check** in a real browser (CSS grid breakpoint `@media (max-width: 720px)` is written but was only inspected at `1280×800`).
- **Live Streamlit Community Cloud deployment** (no public URL tested yet).
