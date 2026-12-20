# AI Customer Complaint & Case Processing System

GenAI Development Program - Final Evaluation, **Project 1: AI-Powered Document Processing & Business Workflow**.

## Problem statement
A support team receives complaints as `.pdf`, `.docx` and `.txt` files. Reading each one, extracting the details, replying to the customer and briefing management is slow and inconsistent. This application automates that for a whole folder of documents in one run.

## Solution overview
For every document in `data/` the system runs a multi-step LLM workflow (not one giant prompt):

1. **Ingest** - extract text from the file (errors handled per file).
2. **Structured extraction** - the LLM fills a Pydantic schema (`ComplaintCase`); output is validated, never saved raw.
3. **Customer email** and 4. **Internal case summary** - generated **in parallel** from the extracted data and the source text.
5. **Report** - per-document files plus a consolidated `final_report.csv`.

## Architecture

```mermaid
flowchart TD
    A[data/ folder<br/>.pdf .docx .txt] --> B[Document Loader<br/>per-file error handling]
    B --> C[Task 1: Structured Extraction<br/>LLM + Pydantic ComplaintCase]
    C --> G{Grounding check<br/>email/phone must exist in source}
    G --> D{complaint == Yes?}
    D -- yes --> E[Task 2: Customer Email<br/>LLM + Pydantic]
    G --> F[Task 3: Case Summary<br/>LLM + Pydantic]
    D -- no --> N[skip email]
    E --> O[output/customer_emails]
    F --> P[output/case_summaries]
    C --> Q[output/structured_data]
    O & P & Q --> R[output/final_report.csv]
```

Documents are processed concurrently (`MAX_WORKERS`); inside each document, Tasks 2 and 3 run in parallel (`ThreadPoolExecutor`).

## Technology stack
Python 3.10+, Pydantic v2, Gemini (`google-genai`) or OpenAI SDK, pypdf, python-docx, python-dotenv, pytest.

## Project structure
```
Capstone project/
├── main.py                    # CLI entry point
├── complaint_ai/
│   ├── config.py              # env-based settings + validation
│   ├── logger.py              # console + file logging
│   ├── document_loader.py     # txt/pdf/docx ingestion
│   ├── schemas.py             # Pydantic models (ComplaintCase, CustomerEmail, CaseSummary)
│   ├── prompts.py             # all prompts
│   ├── llm_client.py          # Gemini / OpenAI / Mock behind one interface; retries; re-prompt
│   ├── tasks.py               # the 3 AI tasks + anti-hallucination guard
│   ├── workflow.py            # orchestration (parallel + batch)
│   └── report.py              # output files + final_report.csv
├── scripts/generate_sample_data.py
├── tests/test_pipeline.py     # offline tests (mock LLM)
├── data/                      # 7 sample documents
├── output/                    # generated results
├── .env.example  requirements.txt  requirements-dev.txt
```

## Setup
```bash
git clone <your-repo-url> && cd complaint-case-processor
python -m venv .venv && source .venv/bin/activate      
pip install -r requirements.txt
cp .env.example .env                                   
```
Edit `.env` and add your key.

### Environment variables
| Variable | Purpose | Default |
|---|---|---|
| `LLM_PROVIDER` | `gemini`, `openai` or `mock` | `gemini` |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | Gemini access (free tier works) | model `gemini-3.5-flash-lite` |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | OpenAI access | model `gpt-4o-mini` |
| `MAX_WORKERS` | documents processed in parallel | `2` |
| `MAX_RETRIES` | API retries (honours the provider's retry-after hint) | `5` |
| `REQUESTS_PER_MINUTE` | client-side rate limit shared by all threads | `10` |
| `DATA_DIR`, `OUTPUT_DIR`, `LOG_DIR` | folders | `data`, `output`, `logs` |
| `COMPANY_NAME`, `SUPPORT_SIGNATURE` | email branding | NovaTech Retail |

> Model names change over time. If a model is rejected, set `GEMINI_MODEL` / `OPENAI_MODEL` to any current model.
> No key? `python main.py --provider mock` runs the whole pipeline offline with a rule-based stand-in (for testing only; not real AI output).

## How to run
```bash
python main.py                      # uses LLM_PROVIDER from .env
python main.py --provider openai --workers 4
python main.py --data-dir my_docs --output-dir my_output
pytest -q                           # 8 offline tests
python scripts/generate_sample_data.py   # regenerate sample data (needs requirements-dev.txt)
```

## Sample input
`data/` contains 7 fictional documents chosen to exercise edge cases:

| File | Scenario |
|---|---|
| `complaint_001.pdf` | Late delivery, resolved, evidence attached |
| `complaint_002.pdf` | Double billing, escalated, **refund unresolved** (email must not promise a date) |
| `complaint_003.txt` | Free-form, **no email address**, phone only |
| `complaint_004.docx` | Damaged product, details inside a table, closed |
| `complaint_005.txt` | **Not a complaint** (praise + warranty question) -> no email generated |
| `complaint_006.pdf` | Messy agent call notes, customer demands a manager |
| `complaint_007_corrupt.pdf` | **Corrupt file** -> logged, marked `failed`, batch continues |

## Sample output
After a run, `output/` contains:
```
output/
├── structured_data/complaint_00X.json   # validated schema
├── customer_emails/complaint_00X.txt    # only for complaints
├── case_summaries/complaint_00X.md
└── final_report.csv                     # one row per file, incl. failed/skipped
```
Structured data shape:
```json
{
  "source_file": "complaint_002.pdf",
  "extracted": {
    "customer_name": "...", "email": "...", "phone_number": "...",
    "complaint_category": "Billing & Payment",
    "issue_description": "...", "resolution_provided": "...",
    "complaint": "Yes", "escalation_required": "Yes",
    "supporting_document_available": "Yes", "case_status": "Escalated"
  }
}
```
(Run the app once with a real provider and commit the generated `output/` folder as your sample output.)

## Key design decisions
- **Orchestrated workflow, not one prompt:** three small LLM tasks, each with its own prompt and schema.
- **Schema-validated outputs:** Pydantic models with validators (blank/"N/A" -> null, malformed email -> null, non-complaints forced to `Not a Complaint`). Invalid JSON triggers one corrective re-prompt.
- **Anti-hallucination:** prompts forbid invented facts; the email prompt bans placeholders/promises; emails containing `[placeholders]` are rejected by validation; extracted email/phone are removed if they do not literally appear in the source; the signature is appended by code so the model cannot invent a name.
- **Prompt-injection hygiene:** documents are wrapped in tags and treated as untrusted data.
- **Parallelism where it is safe:** email and summary are independent so they run concurrently; documents also run concurrently with a configurable cap to respect API rate limits.
- **Resilience:** per-file try/except, a shared client-side rate limiter, retries that honour the provider's retry-after hint (permanent 4xx errors fail fast),  `partial` status if one of the two generation tasks fails, unsupported files reported as `skipped`.
- **Provider-agnostic:** one `LLMClient` interface; Gemini, OpenAI or offline mock.
- **No hard-coded secrets or paths:** everything via `.env`.

## Limitations
- Scanned/image-only PDFs have no text layer (no OCR) and are reported as failed.
- Documents are truncated at `MAX_DOC_CHARS` (default 20,000).
- Emails are drafts and are not sent; human review is recommended before sending.
- Single-complaint-per-file assumption.
- Extraction quality depends on the chosen model.

## Logging
Console and `logs/pipeline.log` record each file, retries, validation failures and removed (ungrounded) fields.
