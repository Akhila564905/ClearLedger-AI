# AI Usage Disclosure — ClearLedger AI

This SmartDocs hiring challenge (*"The Invoice That Almost Got Paid"*) explicitly permits AI coding tools, with the candidate responsible for understanding, verifying, and explaining the submitted solution. Below is an honest account of how **Google Antigravity** assisted with **ClearLedger AI**.

## How Google Antigravity Assisted

1. **Code Generation & Architecture**
   - Built and refined the modular Python backend (`src/models.py`, `src/extractor.py`, `src/parser.py`, `src/validator.py`, `src/duplicate_checker.py`, `src/status.py`) and the Streamlit UI (`app.py`).
   - Added `render_document_preview()` (explicitly exported in `__all__`), magic-byte upload validation, `TESSERACT_CMD` support, `CHECK_13_CURRENCY` validation, HTML escaping in dynamic cards, and `uploader_version` reset handling.
2. **Debugging**
   - Diagnosed the reported `ImportError: cannot import name 'render_document_preview' from 'src.extractor'` by checking `app.py`, `src/extractor.py`, Python compilation, module imports, and regression tests (confirming the function is defined and exported in `__all__`, and guarding it with a regression test).
   - Fixed negative-currency regex matching (`£-50.00`), Windows SQLite file locking (`@contextmanager`), Streamlit 1.53 `width="stretch"` API updates, and sample scanned PDF file size (`6.5 MB` → `95 KB`).
   - Fixed real visual issues found in live browser QA (`Not verif...` metric truncation, narrow `Vendor Name` clipping, `Line Items` table clipping, mobile hero spacing, and wrapped review action button).
3. **UI/UX Improvements**
   - Rebranded visible UI and documentation to **ClearLedger AI** (*Smart Invoice Intelligence & Human Verification* — *"Every invoice checked. Every decision accountable."*).
   - Built the landing page, 4-step process cards, theme-aware light/dark CSS, plain-language warning cards (`What went wrong` / `Why it matters` / `What to verify next`), side-by-side duplicate comparison, and human review confirmation workflow.
4. **Test Creation**
   - Generated 8 synthetic fictional PDFs (`scripts/generate_sample_invoices.py`) and **49 automated `pytest` tests** (including `tests/test_app_ui.py` Streamlit `AppTest` journeys and `test_render_document_preview_import_regression`).
5. **Documentation**
   - Updated `README.md`, `VERIFICATION_LOG.md`, `QUESTIONS_AND_ASSUMPTIONS.md`, and this file strictly from actual observed results.

## Actual Tests Executed vs. AI Suggestions

| Category | Executed & Verified Directly | Still Pending / Candidate Action |
|---|---|---|
| Compilation & imports | `py_compile` across `app.py`, `src/`, and generator script; direct Python import check of `render_document_preview`. | None. |
| Automated tests | `python -m pytest -v` → **49 passed, 0 failed** (1 upstream `anyio` warning). | Re-run after any future edits. |
| Sample invoice audit | Ran all 8 synthetic PDFs through extraction, parsing, validation, and duplicate detection. | Verify real supplier invoices if permitted later. |
| Live browser QA | Inspected `http://localhost:8503` at `1280×800` and `430×900` (landing, Demo 2, Demo 3, Demo 5). | Re-inspect dark theme manually in browser. |
| Tesseract OCR accuracy | Checked `pytesseract`, `packages.txt`, `PATH`, and common Windows paths — binary **not installed** locally. | Install Tesseract (`winget install --id UB-Mannheim.TesseractOCR`) or test on Streamlit Community Cloud to measure live OCR accuracy. |
| Cloud deployment | Config files verified locally (`requirements.txt`, `packages.txt`, `.streamlit/config.toml`, `.gitignore`). | Push to GitHub, deploy to Streamlit Community Cloud, and test the live URL. |

## AI Conversation History Requirement

SmartDocs requests the AI conversation or a shareable transcript with the submission. I (Akula Akhila) will export/attach the actual Google Antigravity conversation transcript when submitting (note: an earlier conversation was unavailable during continuation, so the continuation transcript should be included honestly).

## Disclosure Summary

- I do **not** claim that all code was written manually without AI assistance.
- The application uses **deterministic rule-based field extraction** and **Tesseract OCR** (when installed) — **not** generative AI / an LLM.
- I am responsible for reviewing every file in `src/` and `app.py` and explaining the design honestly during the SmartDocs interview/review.
