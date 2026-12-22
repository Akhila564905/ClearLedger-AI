# The Invoice That Almost Got Paid: Akhila Akula

# ClearLedger AI
### Smart Invoice Intelligence & Human Verification
**Every invoice checked. Every decision accountable.**

> **A readable invoice is not necessarily a trustworthy invoice.** ClearLedger AI helps a clerk extract information, spot possible mistakes and duplicate submissions, correct fields, and make a documented human review. It never approves or sends payments.

**SmartDocs | Associate Developer — Early Careers | Take-home challenge**

## The problem, in my words

A city council processes hundreds of invoices a week. Some are digital PDFs; others are scans. Clerks need to retype supplier details, invoice numbers, dates, line items and totals. A manual mistake can lead to an incorrect payment, and one invoice has already been paid twice.

I saw two connected problems:

1. **Getting structured data from imperfect documents.** Reading a file is only useful if the extracted data is visible and correctable.
2. **Knowing what needs human attention.** A total can be mathematically correct but the invoice could still be a duplicate or be missing essential evidence.

My answer is **ClearLedger AI**: a deliberately focused web prototype for extraction, checks, warning explanations, corrections and human verification. The objective is **to help prevent a bad payment decision**, not automate the decision itself.

## Questions I asked (and the answers), and questions I'd still ask

### Question sent to the SmartDocs team

**Question:** Should duplicate detection assume access to an existing invoice/payment database, or is a sample invoice register sufficient for this prototype?

**Status:** No response received at the time of writing. I proceeded using an explicitly labeled **fictional SQLite register**. This is a provisional assumption, not customer approval.

### Questions I would ask the council

| Question | Why I believe it matters | My prototype decision |
|---|---|---|
| Does “duplicate” mean already received, entered, approved, or **actually paid**? | These states carry different risks. | Flag likely duplicate records; never assert that a payment was made. |
| What if vendor and invoice number match but the amount or date differs? | The second record might be corrected or suspicious. | Show a **possible duplicate** warning even when details differ; leave judgment to the clerk. |
| Could different branches or years reuse invoice numbers? | Exact-number matches may create false alarms. | Keep warnings explainable rather than auto-reject an invoice. |
| Who confirms a correction, and should we preserve the original extracted value? | Corrections must be traceable in financial workflows. | Provide editable fields, revalidation and prototype correction tracking. |
| What makes an invoice safe to pay beyond arithmetic? | A valid total does not prove goods were ordered or supplied. | Note that purchase-order, supplier and delivery-receipt checks are outside this prototype. |
| Which currencies, tax conventions and date formats must be supported? | Incorrect interpretation can change the amount or date. | Use documented supported formats and exact Decimal arithmetic; flag uncertainty. |
| What happens when a scan is unclear or fields are missing? | Guessing may create more risk than stopping. | Leave uncertain fields blank and request human review. |
| Who can approve payments, and what audit trail and privacy rules apply? | Public money requires accountable decisions. | No payment integration or authenticated approval in this prototype. |

**I did not wait for perfect requirements.** I identified the decisions needed for a functioning demonstration, made explicit assumptions, and kept consequential actions with a human.

## Assumptions I made

- **One invoice per upload**: PDF, PNG, JPG or JPEG, up to 10 MB (PDF limit: 15 pages).
- **English-first scope**: digital-PDF text extraction works without OCR; scanned files require installed Tesseract OCR.
- **Extraction approach**: PyMuPDF reads embedded PDF text; Tesseract is the OCR option for scans; Python rules interpret the text into fields. **This is not an LLM-powered field parser.**
- **No invented fields**: unsupported, missing or uncertain values remain blank or **Not verified**.
- **Dates and amounts**: day/month/year takes priority for ambiguous numeric dates; monetary checks use `Decimal` with a documented ±0.01 tolerance.
- **Duplicate data**: a synthetic local SQLite register substitutes for a council database. Matching normalized vendor name and invoice number prompts a warning, even if other details change.
- **Human authority**: **Checks Passed ≠ Payment Approved.** A clerk can review and correct fields, but the tool never authorizes or makes a payment.
- **Prototype limitations**: no real ERP, purchase-order lookup, supplier identity service, authentication or audit-grade approvals; local SQLite data may not persist after hosting restarts.
- **Privacy**: public repository examples and screenshots use fictional invoices only.

## What I built and how to run it

### A four-step clerk-friendly workflow

**Upload → Extract → Verify → Review**

1. **Upload** a document or choose one of eight fictional test invoices.
2. **Extract** identifiable supplier details, invoice number, dates, currency, line items and totals; display the original invoice alongside editable values.
3. **Verify** with 13 deterministic checks for missing values, date/currency issues, quantity × price calculations, subtotal/total differences and possible duplicates in the demo register.
4. **Review** warnings, adjust values, click **Recheck Invoice**, and confirm a **prototype human review**. The application offers a JSON review summary, not a payment button.

### System architecture

```mermaid
flowchart TD
    A[Invoice PDF or Image] --> B{Document type}
    B -->|Digital PDF| C[PyMuPDF text extraction]
    B -->|Scan / image| D[Tesseract OCR when available]
    C --> E[Rule-based field parser]
    D --> E
    E --> F[Editable data and original preview]
    F --> G[Decimal and required-field checks]
    F --> H[Duplicate lookup: synthetic SQLite register]
    G --> I[Clear warnings and check status]
    H --> I
    I --> J[Clerk corrects fields and rechecks]
    J --> G
    I --> K[Human review confirmation only]
    K --> L[Download review summary]
```

**Key design boundary:** Extraction suggests data, validation tests what can be checked, and a person remains responsible for the review. None of these stages initiates payment.

### Application screenshots

These screenshots show the **actual interface using fictional demonstration invoices**.

**1. Welcome screen: upload or try a demo**

![ClearLedger home screen](results_screenshots/01-home.png)

**2. Clean invoice: extracted fields and checked calculations**

![Clean invoice verification](results_screenshots/02-clean-invoice.png)

**3. Possible duplicate: a second invoice deserves scrutiny**

![Possible duplicate warning](results_screenshots/03-duplicate.png)

**4. Incorrect total: explain the discrepancy**

![Incorrect total warning](results_screenshots/04-incorrect-total.png)

**5. Human review: a person stays in control**

![Human review confirmation](results_screenshots/05-human-review.png)

### Technology stack

| Layer | Technology |
|---|---|
| Interface | Python, Streamlit |
| Digital PDF extraction and preview | PyMuPDF, Pillow |
| Scanned-file OCR option | Tesseract, pytesseract |
| Structured field parsing | Python rules and regular expressions |
| Validation | Python `Decimal`, deterministic checks |
| Duplicate-check demo | SQLite and fictional register data |
| Testing | pytest, Streamlit AppTest |

### Project structure

```text
app.py                         # Streamlit interface
src/extractor.py               # PDF/image reading and preview
src/parser.py                  # Structured field extraction
src/validator.py               # Data and arithmetic checks
src/duplicate_checker.py       # Local demonstration register
src/status.py                  # Review statuses
data/sample_invoices/           # Fictional test invoices
tests/                          # Automated tests
results_screenshots/           # Five interface screenshots
README.md
VERIFICATION_LOG.md
QUESTIONS_AND_ASSUMPTIONS.md
AI_USAGE.md
requirements.txt
packages.txt
```

### Run locally

In the project folder:

```powershell
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

**Scanned documents:** A Tesseract executable must be installed for local OCR. `packages.txt` declares the Linux package requirements for the hosting environment. If OCR is unavailable, the application should flag the limitation rather than guess the extracted data.

## How I checked it works

I deliberately tested **both normal and risky scenarios**, using eight fictional invoice PDFs:

| Test | Scenario | Reported result |
|---|---|---|
| 1 | Clean invoice | Checks passed |
| 2 | Possible duplicate | Manual review required |
| 3 | Incorrect total | Manual review required |
| 4 | Missing invoice number | Manual review required |
| 5 | Scanned invoice | Manual review required in local environment without OCR |
| 6 | Messy layout | Manual review required |
| 7 | Multiple line items and tax | Checks passed |
| 8 | Bad date and negative line | Manual review required |

The local automated run **reported 49 passing tests and 0 failures** across extraction, parsing, checks, duplicate detection and Streamlit UI flows. This is **test-suite evidence, not a claim that the parser is accurate on every invoice style**. Full observations and expected-versus-actual outcomes are documented in [VERIFICATION_LOG.md](VERIFICATION_LOG.md).

I also checked the application through its interface, including the original-document preview, visible warnings and the correction/recheck flow. **The important success condition is not just extracting a value; it is making uncertain values and potential errors visible to the clerk.**

**Validation boundary:** Some invoice layouts may not match the rule-based parser. OCR for scanned invoices was not fully verified in the earlier Windows environment because Tesseract was absent; deployed OCR must be tested before claiming scan accuracy.

## How I used AI tools

I used AI **as a development assistant, while keeping responsibility for the design choices and verification**.

- **Problem framing and trade-offs:** I worked through the difference between data extraction, duplicate warnings and human authorization. My priority was to make uncertainty visible rather than automate payment decisions.
- **Implementation support:** Google Antigravity assisted with generating and modifying Python/Streamlit code, debugging an import problem, refining the UI, creating tests and documenting the project.
- **Review and communication:** ChatGPT/Microsoft Copilot helped me discuss the problem scope, examine risks and assumptions, and structure the technical explanation.
- **Verification:** I compared reported test outcomes and visible application behavior, recorded limitations and retained responsibility for the submission.

I did not treat generated code as evidence of correctness. **The meaningful part of using AI was evaluating whether the result addressed the council's actual problem.** Details are in [AI_USAGE.md](AI_USAGE.md); relevant AI conversation records are provided with the submission.

## What I'd do next with more time

1. **Generalize field extraction:** Improve vendor identity, invoice-number labels, table layouts, discount/tax handling and unexpected formats.
2. **Test scanned invoices thoroughly:** Benchmark OCR using skewed, low-resolution and multi-page documents, recording real field-level results.
3. **Strengthen duplicates:** Compare against authorized records with received/approved/paid status and investigate near duplicates without automatic rejection.
4. **Add real accountability:** Authenticated reviewer roles, correction history, permanent storage and audit logs.
5. **Extend pre-payment checks:** Add read-only purchase-order, goods-received and supplier-master matching before any authorizing workflow.

## Demo: 3–5 minute video walkthrough

- **Video:** [Watch the ClearLedger AI demonstration](https://drive.google.com/file/d/1tY-ZqPLygNsRyhjn-F564q1AWiKA5zAX/view?usp=sharing)
- **Live application:** [Open ClearLedger AI](https://clearledger-ai-szfbzbnmts5vc2wqs87rpe.streamlit.app/)

The demonstration focuses on the clean case, duplicate warning, incorrect total and a clerk's verification step. **No invoice is approved or paid automatically.**
