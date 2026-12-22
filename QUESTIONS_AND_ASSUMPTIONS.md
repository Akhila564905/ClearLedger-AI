# Questions and Assumptions — ClearLedger AI

No answers from the SmartDocs hiring team have been received yet. Nothing in this document is fabricated; unanswered questions are explicitly marked **Awaiting hiring team response** and paired with the assumption used in this prototype.

## Question Submitted to the SmartDocs Hiring Team

| Question Submitted | Status | Assumption Used Until Answered |
|---|---|---|
| *"For duplicate invoice detection, should we assume access to an existing invoice database, or would a sample invoice register be sufficient?"* | **Awaiting hiring team response** | *"A synthetic sample invoice register is used because access to the council's actual invoice or payment database has not been provided."* |

If the hiring team later provides a different answer, the SQLite adapter in `src/duplicate_checker.py` can be replaced with the requested database or API without changing extraction, parsing, or validation logic.

## Additional Questions I Would Still Ask

| # | Question | Assumption Used in Prototype | Impact / Risk |
|---|---|---|---|
| 1 | Are all supplier invoices in English? | Assume English-language labels (`Invoice Number`, `Subtotal`, `VAT`, `Grand Total`, etc.). | Non-English invoices may fail rule-based parsing and fall back to manual review. |
| 2 | Which currencies and date formats should be supported? | **Supported currencies:** `GBP`, `USD`, `EUR`, `INR`, `CAD`, `AUD`, `NZD`, `CHF`, `JPY`, `SGD` (blank → `Not verified`, unrecognized → `Failed`). Prioritize `DD/MM/YYYY` over `MM/DD/YYYY` for ambiguous numeric dates; ISO `YYYY-MM-DD` and written month names are also supported. | A US invoice formatted `04/05/2026` could be read as 4 May instead of 5 April; the original preview and raw text remain visible for verification. |
| 3 | What rounding tolerance should Finance allow for arithmetic checks? | Use Python `Decimal` with a documented tolerance of `±0.01` currency units. | Different per-line rounding rules may trigger a manual review warning (safe failure mode). |
| 4 | Should statutory tax rates (e.g., 20% VAT) be validated directly? | Verify `Subtotal + Tax == Grand Total` deterministically rather than assuming a fixed tax percentage (rates vary by supplier, category, and jurisdiction). | Wrong-rate VAT invoices that still sum cleanly require clerk review. |
| 5 | Which fields define a possible duplicate invoice? | Normalized vendor name **and** normalized invoice number must both match an existing SQLite register entry, even if the date or amount differs. | Separator removal (`INV-01` == `INV/01`) can increase false positives, which is acceptable because matches only trigger human review. |
| 6 | Should negative amounts always be flagged, or are credit notes allowed? | Flag all negative monetary amounts and quantities as critical (`CHECK_07_NEGATIVE_AMOUNTS`) so a clerk confirms whether the document is an authorized credit note or an error. | Legitimate credit notes require manual review (safe default). |
| 7 | What happens when OCR is unavailable locally? | Never silently return empty text or pretend OCR succeeded. Display an honest error explaining Tesseract OCR is unavailable, offer expandable setup instructions, keep the page-1 preview visible, and mark the invoice **Manual Review Required**. | Scanned PDFs and images need Tesseract locally or `packages.txt` on Streamlit Community Cloud for automatic text extraction. |
| 8 | What are the supported invoice types and upload limits? | Single invoice per upload; `.pdf`, `.png`, `.jpg`, `.jpeg`; max 10 MB; max 15 PDF pages; extension and file-content magic bytes validated. | Batch uploads, Word/Excel files, and encrypted PDFs are outside automated extraction scope (clear error shown). |
| 9 | Is there any live payment, supplier verification, or PO matching integration? | **No.** No live payment execution, no external supplier/bank-account verification, and no purchase order (PO) matching exist in this prototype. | Clerks must verify POs, supplier details, and payment authorization separately outside this tool. |
| 10 | What authentication, audit logging, and retention controls are required? | None implemented yet. Review confirmation is explicitly labeled as a **demonstration-only confirmation**, not a legally authorized or audited payment approval. | Production deployment requires SSO, role-based access, immutable audit trails, encryption at rest, and retention policies. |

## Key Design Boundaries

- **OCR vs. Rule-Based Parsing:** Tesseract OCR provides machine-learning-based optical character recognition from images. Structured field extraction (`src/parser.py`) uses deterministic regex and layout heuristics — **not** generative AI or an LLM.
- **No Confidence Fabrication:** Field-level confidence percentages are never invented. When Tesseract runs, it may report an average word-level recognition score (`0–100%`), explicitly labeled as **not** guaranteed field-level accuracy.
- **Safe Handling of Unknowns:** If line items, subtotal, tax, or currency cannot be verified, the corresponding check is marked **`Not verified`**, never `Passed`, and the invoice remains in **`Manual Review Required`**.
- **Sample Register Disclaimer:** Duplicate detection uses a **local synthetic SQLite demonstration register** (`data/invoice_register.db`, seeded from `data/sample_register.json`). It does **not** represent the council's real payment database, and free cloud hosting may reset local SQLite storage on restart.
