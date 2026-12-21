# The Invoice That Almost Got Paid: Akula Akhila

## The problem, in my words

A city council receives hundreds of supplier invoices every week as text-based PDFs and scanned documents. Staff manually type details into payment systems, which is slow and prone to costly mistakes—including an invoice that was recently paid twice.

The council does **not** want an automated system that blindly approves or pays invoices. It needs a clear, trustworthy human-in-the-loop review app (**InvoiceGuard AI**) that extracts what it can, flags missing fields, calculation mismatches, and possible duplicates, and guides a clerk through reviewing, correcting, and confirming each invoice before payment happens outside the tool.

## Questions I asked (and the answers), and questions I'd still ask

### Question asked to the SmartDocs hiring team

- **Question:** *"For duplicate invoice detection, should I assume access to an existing invoice database, or would a small sample invoice register be sufficient for the prototype?"*
- **Response status:** **Pending** (no answer fabricated).
- **Assumption used until answered:** *"A synthetic sample invoice register is used because access to the council's actual invoice or payment database has not been provided."*

Additional unanswered questions (languages, date format priority, rounding tolerance, credit-note policy, ERP integration, authentication/audit logs, and peak volume) are documented honestly in [QUESTIONS_AND_ASSUMPTIONS.md](QUESTIONS_AND_ASSUMPTIONS.md).

## Assumptions I made

- **English-language invoices**, processed **one file at a time** (`.pdf`, `.png`, `.jpg`, `.jpeg`, max 10 MB, max 15 PDF pages).
- **Local synthetic SQLite register only** — no connection to the council's real payment database, ERP, PO system, or external supplier verification service.
- **No real customer financial documents** are bundled or stored; every sample invoice and register row is fictional.
- **No automatic payment approval or payment execution.** Even when checks pass (`CHECKS PASSED`), human review is still required before payment.
- **Prototype review confirmation only** — there is no login or user authentication yet, so clicking **Confirm Human Review** is clearly labeled as a prototype confirmation rather than an audited approval.
- **Exact `Decimal` math** with a documented `±0.01` rounding tolerance. Unknown or missing data is marked **Not Verified**, never **Passed**.
- **DMY (`DD/MM/YYYY`) prioritized over MDY** for ambiguous numeric dates; ISO (`YYYY-MM-DD`) and written month names are also supported.
- **Ephemeral cloud SQLite caveat:** On free cloud hosting (such as Streamlit Community Cloud), local SQLite storage may reset on restart.

## What I built and how to run it

**InvoiceGuard AI** — *Extract, verify, and review invoices with confidence.*

### Why this UI design was chosen

First-time users should know what to do immediately without reading technical documentation:

- **Focused landing screen:** Two obvious actions side-by-side (**1. Upload Invoice** and **2. Try Demo Invoice**), with technical architecture tucked inside **About this prototype**.
- **Guided 4-step workflow bar:** `Upload Invoice` → `Review Details` → `Check Warnings` → `Complete Review`.
- **Progressive disclosure & clean tabs:** Editable invoice fields sit alongside the real **Original Invoice Preview** (rendered via PyMuPDF/Pillow); raw extracted text stays collapsed in a technical expander; passed checks are collapsed when warnings need attention.
- **Plain-language validation cards:** Every warning explains **What was detected**, **Why it matters**, and **What to check** (e.g., *Possible Duplicate Invoice*, *Missing Information*, *Calculation Mismatch*).
- **Native Streamlit theming:** Configured via `.streamlit/config.toml` (deep navy `#142C4C`, soft light-gray background `#F5F7FA`, white cards, green/amber/red status accents) with minimal CSS and high contrast.
- **Safe editing & complete separation of responsibilities:** Clerk corrections are tracked separately from automated checks and persist cleanly across reruns. Includes working **Download Review Summary (JSON)** and **Reset Demo Register** actions.

### Architecture

- `app.py` — Guided Streamlit UI (`Upload`, `Review Extracted Details`, `Check Warnings`, `Complete Human Review`).
- `src/models.py` — Dataclasses using `Decimal` for monetary values.
- `src/extractor.py` — File validation, **PyMuPDF** embedded PDF text extraction, **Tesseract OCR** fallback, and `render_document_preview()` for page-1 image previews.
  - *Important distinction:* **Tesseract OCR** is a machine-learning-based text-recognition engine for images. **Field extraction** in `src/parser.py` uses **deterministic rule-based regex and heuristics** — not an LLM or generative AI.
- `src/parser.py` — Rule-based field & multi-line-item extraction. Never invents missing values.
- `src/validator.py` — 12 validation checks using `Decimal` arithmetic (`±0.01` tolerance).
- `src/duplicate_checker.py` — Local SQLite demonstration register seeded from `data/sample_register.json`; matches normalized vendor name **and** normalized invoice number even when date or amount differs.
- `src/status.py` — Computes `CHECKS PASSED`, `MANUAL REVIEW REQUIRED`, or `REVIEWED BY CLERK`.
- `scripts/generate_sample_invoices.py` — Generates 8 fictional synthetic test invoices (with `test5_scanned_invoice.pdf` JPEG-compressed to ~95 KB for fast loading).
- `tests/` — 42 automated `pytest` tests (unit, E2E across all 8 invoices, and Streamlit `AppTest` UI journeys A–E).

### How to run locally

```powershell
# 1. Install dependencies (no paid API keys needed)
pip install -r requirements.txt

# 2. Run automated tests
python -m pytest -v

# 3. Launch the web app
streamlit run app.py
```

*(Optional for scanned PDFs and images)* **Install Tesseract OCR:**
- **Windows:** Install from UB Mannheim and add `tesseract.exe` to `PATH`.
- **macOS:** `brew install tesseract`
- **Debian/Ubuntu:** `sudo apt-get install tesseract-ocr tesseract-ocr-eng`
- **Streamlit Community Cloud:** Configured automatically via `packages.txt`.

Without Tesseract installed, text-based PDFs continue to work via PyMuPDF, while scanned PDFs/images fail gracefully with a concise notice and **Needs Manual Review**.

### Deployment readiness (Streamlit Community Cloud)

- `app.py`, `requirements.txt`, `packages.txt`, `.streamlit/config.toml`, `data/sample_register.json`, and `data/sample_invoices/` are all ready for GitHub → Streamlit Community Cloud.
- **Not yet publicly deployed:** No live URL is claimed until deployed and verified from GitHub.
- **Persistence caveat:** Local SQLite (`data/invoice_register.db`) may reset on free cloud hosting restarts.

## How I checked it works

- **Automated tests (`python -m pytest -q`):** **42 passed, 0 failed** (1 upstream warning from `anyio`'s pytest plugin).
- **UI journeys (`tests/test_app_ui.py` via Streamlit `AppTest`):** Tested initial landing screen, Scenario A (clean invoice + human review), Scenario B (duplicate detection warning), Scenario C (arithmetic mismatch metrics), Scenario D (missing invoice number → clerk edit → re-run checks), Scenario E (scanned PDF honest missing-OCR handling), and workspace reset button.
- **Visual browser QA (`http://localhost:8502`, desktop `1280×800`):** Verified landing screen, duplicate warning comparison card, editable fields + document preview, clerk confirmation flow, and scanned-invoice fallback. Fixed visual issues found (removed redundant oversized preview expander above tabs on scanned PDFs, improved duplicate comparison typography, balanced landing and Step 4 cards).
- **Known local environment gap:** Tesseract OCR binary is **not** installed on this Windows machine, so live OCR text accuracy on `test5_scanned_invoice.pdf` could **not** be measured locally.

Full scenario-by-scenario and invoice-by-invoice evidence is recorded in [VERIFICATION_LOG.md](VERIFICATION_LOG.md).

## How I used AI tools

I used the **Antigravity** coding agent to help plan the solution, build and refine the Streamlit UI and Python modules, write automated `pytest` and `AppTest` tests, perform live browser visual QA, and draft documentation. Every claimed test result comes from real command output, and limitations (such as missing local Tesseract OCR and pending hiring-team answer) are stated honestly.

See [AI_USAGE.md](AI_USAGE.md) for the complete transparent breakdown.

## What I'd do next with more time

1. Install Tesseract OCR locally (or verify on Streamlit Community Cloud) and benchmark OCR accuracy on real skewed/noisy scans.
2. Add image preprocessing (deskewing, adaptive thresholding) for poor-quality scans.
3. Replace local SQLite with a persistent database (e.g., PostgreSQL), user authentication, and immutable audit trails.
4. Support near-duplicate warnings (same vendor + similar amount + close date) separately from normalized vendor+invoice-number matches.
5. Expand parsing for multi-line wrapped descriptions, locale number formatting (`1.234,56`), and mixed tax rates.
6. Integrate read-only purchase order (PO) matching and supplier master-data verification.

## Demo

This app has **not** yet been deployed to a public URL. To run it locally:

```powershell
streamlit run app.py
```

On the first screen, pick **1. Upload Invoice** or **2. Try Demo Invoice** to walk through the 8 synthetic fictional invoices (including clean, duplicate, incorrect total, missing invoice number, scanned PDF, messy layout, multi-item tax, and bad date/negative line cases).
