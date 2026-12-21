# AI Usage Disclosure

This take-home assessment permits AI tools and coding agents, with the candidate responsible for understanding and explaining the submitted solution. Below is an honest account of how **Antigravity** was used in building and refining **InvoiceGuard AI**.

## How Antigravity Assisted

1. **Planning & UX Design**
   - Designed the modular backend structure (`src/`) and later redesigned `app.py` into a clear 4-step guided workflow (`Upload Invoice` → `Review Details` → `Check Warnings` → `Complete Review`) using native Streamlit theming (`.streamlit/config.toml`) and minimal high-contrast CSS.
2. **Coding & Bug Fixes**
   - Implemented extraction (`PyMuPDF` + `Tesseract OCR` fallback + page-1 preview), deterministic rule-based parsing (no LLM), `Decimal` validation (12 checks), normalized SQLite duplicate detection, status rules, JSON review summary export, and clerk-edit tracking.
   - Fixed real issues caught during testing:
     - Negative currency regex support for `£-50.00` in `src/parser.py`.
     - Explicit SQLite connection closing via `@contextmanager` in `src/duplicate_checker.py` (Windows `WinError 32`).
     - Streamlit 1.53 `width="stretch"` API updates.
     - Sample scanned PDF compression (`6.5 MB` → `95 KB`).
     - Removed redundant oversized preview expander on failed-OCR views, improved duplicate comparison typography, and balanced card layout.
3. **Testing & Visual QA**
   - Generated 8 fictional synthetic test invoices (`scripts/generate_sample_invoices.py`) and 42 automated `pytest` tests (including `tests/test_app_ui.py` covering Scenarios A–E with Streamlit `AppTest`).
   - Launched the live app on `http://localhost:8502` and inspected desktop layout, tabs, warnings, confirmation flow, and scanned-PDF fallback using a browser subagent.
4. **Documentation**
   - Updated `README.md`, `QUESTIONS_AND_ASSUMPTIONS.md`, `VERIFICATION_LOG.md`, and this file strictly from actual observed results, marking the SmartDocs hiring-team question as **Pending** and recording missing local Tesseract OCR honestly.

## What I (Akula Akhila) Personally Need to Verify & Understand

1. Review every file in `src/` and `app.py` so I can explain PyMuPDF vs. Tesseract OCR, rule-based parsing (not an LLM), `Decimal` math, normalized duplicate detection, and why human review is mandatory.
2. Click through the live app myself (`streamlit run app.py`) on desktop and a narrower browser window.
3. Install Tesseract OCR locally (or test after deploying to Streamlit Community Cloud with `packages.txt`) to observe real OCR text accuracy on `test5_scanned_invoice.pdf` and real photographed scans.
4. Push the repository to GitHub, deploy to Streamlit Community Cloud, and test the live public URL before adding it to `README.md`.

## Remaining Limitations

- **No LLM / layout-AI parser:** Rule-based parsing works best on clean and moderately messy invoices; unusual layouts need clerk edits.
- **Tesseract OCR not tested locally** (binary absent on this Windows machine).
- **Local SQLite demo register only** (hiring team response on DB access is **Pending**; free cloud storage may reset on restart).
- **Prototype confirmation only:** No user login, role permissions, immutable audit trail, or live payment/ERP integration.
- I do **not** claim to have handwritten every line without AI assistance.
