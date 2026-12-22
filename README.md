# The Invoice That Almost Got Paid: Akhila Akula

**ClearLedger AI**  
*Smart Invoice Intelligence & Human Verification*  
**Every invoice checked. Every decision accountable.**

> **Core idea:** An invoice that looks readable is not necessarily an invoice that is safe to pay. ClearLedger AI turns extracted information into **explainable checks and a human review decision**, not automatic payment approval.

**Challenge:** SmartDocs | Associate Developer, Early Careers  
**Built by:** Akhila Akula  
**Demo video:** [Watch the ClearLedger AI walkthrough](https://drive.google.com/file/d/1tY-ZqPLygNsRyhjn-F564q1AWiKA5zAX/view?usp=sharing)

## The problem, in my words

A city council receives hundreds of supplier invoices as PDFs and scans. Clerks manually enter the details; a wrong amount, a missed field, or an invoice entered twice could result in an incorrect payment. The example that matters most is the invoice that **was already paid once but almost passed through again**.

I interpreted the challenge as two connected problems:

1. **Reading:** Can the system turn an invoice into useful fields without silently inventing information?
2. **Trust:** Can a clerk tell which fields and calculations are supported, what looks suspicious, and what still needs a human decision?

I built **ClearLedger AI**, a small human-in-the-loop prototype. It extracts invoice fields, checks numbers and missing information, compares invoice identities against a demonstration register, presents clear warnings, allows corrections, and requires a clerk review step. **It does not approve or issue payments.**

## Questions I asked (and the answers), and questions I'd still ask

### Question I actually sent to SmartDocs

**Q.** For duplicate invoice detection, should I assume access to an existing invoice/payment database, or would a small sample invoice register be sufficient for this prototype?

**Answer:** I have not received a response yet. **I did not treat silence as approval.** I proceeded with a **clearly labeled fictional sample register** and documented that choice as an assumption, not a customer requirement.

### Questions I would ask the council before a real release

| My question | Why it changes the design | Prototype decision while unanswered |
|---|---|---|
| **What does “duplicate” mean if an invoice has the same vendor and number but a different amount or date?** | A changed amount could hide a repeat request or a legitimate correction. | Flag the match for review, explain the differences, and never decide it is fraud. |
| **Is the duplicate check against invoices *received*, *approved*, or actually *paid*?** | A duplicate of a draft is not the same as a second payment. | Use a fictional register only; do not claim to know payment status. |
| **What if a supplier reuses invoice numbers across branches or financial years?** | A simple exact match could create false positives. | Flag possible matches without automatically rejecting them. |
| **Can a clerk correct the extraction, and how would we record the correction?** | OCR output should remain reviewable; corrections need traceability. | Editable fields, rerun checks, and prototype correction tracking. |
| **Is a matching total enough without a purchase order or delivery receipt?** | Arithmetic correctness does not prove goods were ordered or supplied. | Make arithmetic and duplicate checks advisory; leave PO/receipt matching out of scope. |
| **Which currencies, tax rules, languages and invoice layouts are common?** | Parsers, date interpretation and tax validation are locale-specific. | Start with documented formats/currencies and flag unknowns. |
| **What should happen to an illegible or incomplete scan?** | Guessing an invoice number or total could be worse than failing. | Leave fields blank, show “Not verified,” and require review. |
| **Who may review an invoice, and what audit trail must be retained?** | A real approval process needs identity, permissions and accountability. | Review confirmation is a demonstration action, not an authorized payment sign-off. |
| **Where may supplier invoices be stored or processed?** | Real financial documents may contain confidential data. | Use fictional samples in the public project; no real customer system integration. |

These are **proposed questions and assumptions**, not answers supplied by the hiring team.

## Assumptions I made

- **Scope:** A focused prototype for **one uploaded invoice at a time**, supporting PDF, PNG, JPG and JPEG, up to 10 MB (PDF limit: 15 pages).
- **Input:** Primarily English-language invoices. Text-based PDFs are read directly; scanned documents require a working Tesseract OCR installation.
- **Extraction:** Text recognition is AI-based OCR where available, but the mapping to vendor, number, dates, line items and totals uses transparent **rule-based parsing**. No generative model is connected to extract fields.
- **Missing information:** Blank or ambiguous fields stay blank or are marked **Not verified**. A plausible-looking value is not treated as proof of correctness.
- **Dates and currency:** Ambiguous numeric dates default to day/month/year. Supported currency codes and arithmetic tolerances are documented in the code; unknown currencies must not silently pass checks.
- **Financial math:** Exact `Decimal` calculations use a **±0.01 tolerance** for rounding differences; the application checks amounts, not jurisdiction-specific tax law.
- **Duplicates:** A local SQLite register seeded with **synthetic data** is used because no council database was provided. Matching normalized vendor name + invoice number raises a **possible duplicate** warning even if date or amount differs. This does not establish whether an invoice was actually paid.
- **Safety:** A passing check does **not** mean “approved for payment.” Every invoice remains subject to human review. The prototype has no payment integration and no authenticated approval workflow.
- **Data persistence:** Local SQLite is for demonstration; its contents may reset in a free-hosted environment.

## What I built and how to run it

### The experience: four clear steps

**1. Upload → 2. Extract → 3. Verify → 4. Review**

A clerk can upload an invoice or choose one of **eight fictional demo invoices**. The application then:

- Reads the document and shows the **original invoice preview**.
- Extracts vendor, invoice number, dates, currency, line items, subtotal, tax and total **where identifiable**.
- Runs **13 deterministic checks** for missing/unreadable fields, date and currency issues, line-item/subtotal/total arithmetic, and possible duplicates.
- Explains warnings in plain language: **what happened, why it matters, and what to check next**.
- Lets the clerk edit extracted details and **Recheck Invoice**; review confirmation remains separate from automated checks.
- Can export a **JSON review summary**, but cannot issue payments.

### System architecture

```mermaid
flowchart TD
    A[Clerk uploads PDF or image] --> B{Document type}
    B -->|Digital PDF| C[PyMuPDF text extraction]
    B -->|Scan/image| D[Tesseract OCR when installed]
    C --> E[Rule-based field and line-item parser]
    D --> E
    E --> F[Editable invoice review screen]
    F --> G[Validation: dates, missing fields, Decimal arithmetic]
    F --> H[Possible duplicate lookup: synthetic SQLite register]
    G --> I[Explainable checks and warnings]
    H --> I
    I --> J[Clerk corrects and rechecks]
    J --> G
    I --> K[Human review confirmation only]
    K --> L[Download review summary]
```

**Design choice:** I separated reading, parsing, validation and duplicate lookup so an OCR mistake is visible and does not silently turn into a payment decision.

### Application screenshots

Screenshots are from the running prototype using **fictional demonstration invoices**. They show different outcomes, not claims of universal accuracy.

**1. Home: a clear first action for the clerk**
![ClearLedger AI home page](results_screenshots/01-home.png)

**2. Clean invoice: extracted fields and checked arithmetic**
![Clean invoice extraction](results_screenshots/02-clean-invoice.png)

**3. Possible duplicate: a key risk in this challenge**
![Possible duplicate warning](results_screenshots/03-duplicate.png)

**4. Incorrect total: a calculation warning instead of silent acceptance**
![Incorrect invoice total](results_screenshots/04-incorrect-total.png)

**5. Human review: the clerk stays accountable**
![Human review workflow](results_screenshots/05-human-review.png)

### Technology stack

| Responsibility | Technology |
|---|---|
| Interface and review workflow | Python, Streamlit |
| Digital PDF text and preview | PyMuPDF, Pillow |
| Scanned document reading | Tesseract OCR, pytesseract (when installed) |
| Structured field extraction | Python rules and regular expressions |
| Checks and totals | Python `Decimal` |
| Demonstration invoice register | SQLite |
| Tests | pytest, Streamlit AppTest |

### Run it locally

From the repository's root folder:

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

**For scanned documents:** Install the Tesseract executable as well as the Python dependencies. `packages.txt` lists the Linux OCR dependencies. Without executable OCR, digital text PDFs still work; scans/images are flagged rather than guessed.

**Code map:** `app.py` (UI), `src/extractor.py` (text/preview), `src/parser.py` (fields), `src/validator.py` (checks), `src/duplicate_checker.py` (register), `src/status.py` (review state), `tests/` (test suite), `data/sample_invoices/` (fictional examples).

## How I checked it works

I used **eight synthetic cases** to make the intended behavior measurable rather than relying only on a polished interface:

| Test case | What it tests | Reported prototype outcome |
|---|---|---|
| 1. Clean invoice | Extraction and arithmetic | Checks passed |
| 2. Possible duplicate | Same vendor/number despite changed details | Manual review required |
| 3. Incorrect total | Mismatched payment arithmetic | Manual review required |
| 4. Missing invoice number | Critical missing identity | Manual review required |
| 5. Scanned invoice | OCR availability and failure handling | Manual review required: OCR unavailable locally |
| 6. Messy invoice | Parsing with a less predictable layout | Manual review required |
| 7. Multiple line items | Item amounts and tax calculations | Checks passed |
| 8. Bad date and negative line | Invalid date/amount conditions | Manual review required |

Antigravity reported **49 automated tests passed, 0 failed** across UI and backend tests. These are reported execution results, not an invoice-extraction accuracy percentage. Full observed outputs and checks belong in [VERIFICATION_LOG.md](VERIFICATION_LOG.md).

**An additional real-world check exposed a weakness:** On a personal food-delivery tax invoice, the parser read a section heading as the vendor, missed the invoice number, and misread line-item labels. I treated that as a **failed field extraction** and a reason for manual review. I did **not** include this private invoice in the public repository. This shows why a rule-based parser should not be trusted on arbitrary layouts without further testing.

**Known unverified area:** The Tesseract executable was not installed during local tests, so reliable scanned-document OCR has **not** been demonstrated locally. I do not claim otherwise.

## How I used AI tools

I used **Google Antigravity** to help plan and implement the prototype, inspect code, debug a Streamlit import issue, improve the interface, create automated tests and draft technical documentation. I also used ChatGPT/Microsoft Copilot guidance to think through scope, questions, README organization and how to communicate limitations.

AI-generated work was not treated as automatically correct. I checked reported tests, reviewed the app's visible behavior, tried an invoice outside the synthetic set, and documented what the parser got wrong. I remain responsible for understanding the design and every part I submit.

- [AI usage details](AI_USAGE.md)
- **AI chat transcript/share link:** Include with the challenge submission as separately requested by SmartDocs.

## What I'd do next with more time

1. **Prove OCR on real scans:** Install and test Tesseract, plus skewed, low-resolution and multi-page invoices, recording actual field-level results.
2. **Improve layout generalization:** Better vendor identity and invoice-number detection, multi-column tables, tax breakdown parsing and confidence/uncertainty signals.
3. **Make duplicates more robust:** Compare against a real authorized payment register, distinguish received/approved/paid status, and investigate near-duplicate invoices without auto-rejection.
4. **Support audit-ready review:** Authentication, role permissions, correction history, immutable review records and a persistent database.
5. **Extend integration carefully:** Read-only purchase-order, delivery-receipt and supplier-master matching before any real payment workflow is considered.

## Demo: [3–5 minute video walkthrough](https://drive.google.com/file/d/1tY-ZqPLygNsRyhjn-F564q1AWiKA5zAX/view?usp=sharing)

**[Watch ClearLedger AI: demo walkthrough](https://drive.google.com/file/d/1tY-ZqPLygNsRyhjn-F564q1AWiKA5zAX/view?usp=sharing)**

The walkthrough is intended to show a clean invoice, a possible duplicate, an arithmetic mismatch, manual correction/rechecking, and why **human confirmation is required even if automated checks pass**. For detailed limitations and every test's evidence, see [VERIFICATION_LOG.md](VERIFICATION_LOG.md).
