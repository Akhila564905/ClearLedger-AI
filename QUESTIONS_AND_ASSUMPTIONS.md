# Questions and Assumptions

No answers from the SmartDocs hiring team have been received yet. Nothing in this document is fabricated; unanswered questions are explicitly marked **Pending** and paired with the assumption used in this prototype.

## Question Asked to the SmartDocs Hiring Team

| Question Asked | Hiring Team Response | Assumption Used Until Answered |
|---|---|---|
| *"For duplicate invoice detection, should I assume access to an existing invoice database, or would a small sample invoice register be sufficient for the prototype?"* | **Pending** | *"A synthetic sample invoice register is used because access to the council's actual invoice or payment database has not been provided."* |

If the hiring team later provides a different answer, the SQLite adapter in `src/duplicate_checker.py` can be replaced with the requested database or API without modifying extraction, parsing, or validation.

## Additional Questions I Would Still Ask

| # | Question | Assumption Used in Prototype | Impact / Risk |
|---|---|---|---|
| 1 | Are all supplier invoices in English? | Assume English-language labels (`Invoice Number`, `Subtotal`, `VAT`, `Grand Total`, etc.). | Non-English invoices may fail rule-based parsing and fall back to manual review. |
| 2 | What is the primary currency and date format? | Support GBP, USD, EUR, INR, CAD, AUD tokens/symbols. Prioritize `DD/MM/YYYY` over `MM/DD/YYYY` for ambiguous numeric dates; also accept ISO `YYYY-MM-DD` and written month names. | A US supplier writing `04/05/2026` could be read as 4 May instead of 5 April; original preview and raw text remain visible for clerk verification. |
| 3 | What rounding tolerance should Finance allow for tax and line-item checks? | Use Python `Decimal` with a documented tolerance of `±0.01` currency units. | Invoices using different rounding rules per line item might trigger a manual review warning (safe failure mode). |
| 4 | Which fields define a possible duplicate invoice? | Normalized vendor name **and** normalized invoice number must both match an existing SQLite register entry, even if the date, amount, or other details differ. | Aggressive separator removal (e.g., `INV-01` == `INV/01`) can create occasional false positives, which is acceptable because matches only trigger human review. |
| 5 | Should negative amounts always be flagged, or are credit notes allowed in the same workflow? | Flag all negative monetary amounts and quantities as critical (`CHECK_07_NEGATIVE_AMOUNTS`) so a clerk confirms whether the document is a legitimate credit note or an error. | Valid credit notes require manual review (safe default). |
| 6 | What happens when a scanned PDF has no OCR tool installed locally? | Never silently return empty text. Show a concise error explaining Tesseract OCR is unavailable locally, keep install instructions inside an expandable help section, and mark the invoice **Needs Manual Review**. | Scanned PDFs require Tesseract locally or `packages.txt` on Streamlit Community Cloud for automatic OCR. |
| 7 | How many invoices are uploaded at once, and what are the file limits? | Single invoice per upload; `.pdf`, `.png`, `.jpg`, `.jpeg`; max 10 MB; max 15 pages per PDF. | Batch uploads are out of scope for this prototype. |
| 8 | Should clerks be able to approve payments inside this tool? | **No.** The prototype has no payment processing and never displays "Payment Approved" from automated checks. | Final approval and payment remain strictly outside this tool. |
| 9 | What authentication, audit logging, and data retention controls are needed? | None implemented in this prototype. The clerk sign-off is explicitly labeled as a **prototype review confirmation**, not an audited approval. | Production deployment requires SSO, immutable audit trails, encryption at rest, and retention policies. |
| 10 | Is purchase order (PO) or vendor bank-account verification required? | Out of scope. No live PO lookup or external supplier verification service is connected. | Clerks must still verify POs and bank details separately. |

## Key Design Boundaries

- **OCR vs. Rule-Based Parsing:** Tesseract OCR uses machine-learning-based optical character recognition to read text from images. Structured field extraction (`src/parser.py`) uses deterministic regex and layout rules — **not** an LLM or generative AI.
- **No Confidence Fabrication:** The app never invents field-level confidence percentages. When Tesseract runs, it may report an average word-level OCR recognition score (`0–100%`), explicitly labeled as **not** guaranteed field-level accuracy.
- **Safe Handling of Unknowns:** If line items, subtotal, or tax cannot be extracted, the corresponding arithmetic check is marked **`Not Verified`**, never `Passed`, and the invoice remains in **`Needs Manual Review`**.
- **Cloud Storage Caveat:** On free cloud hosting (such as Streamlit Community Cloud), local SQLite storage (`data/invoice_register.db`) may reset when the container restarts or sleeps.
