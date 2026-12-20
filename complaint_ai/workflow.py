"""Workflow orchestration.

    Document -> [Extraction] -> +-> [Customer Email]  (only if it is a complaint)
                                +-> [Case Summary]     (runs in parallel with the email)

Documents are processed concurrently (MAX_WORKERS); one failing file never stops the batch.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from .config import Settings
from .document_loader import discover_documents, load_document
from .llm_client import LLMClient
from .logger import LOGGER_NAME
from .report import output_dirs, write_email, write_final_report, write_structured, write_summary
from .schemas import CaseSummary, ComplaintCase, CustomerEmail
from .tasks import extract_case, generate_email, generate_summary

logger = logging.getLogger(f"{LOGGER_NAME}.workflow")


@dataclass
class CaseResult:
    file_name: str
    status: str = "failed"  # success | partial | failed | skipped
    case: Optional[ComplaintCase] = None
    email: Optional[CustomerEmail] = None
    summary: Optional[CaseSummary] = None
    email_note: str = ""
    error: str = ""
    duration_s: float = 0.0
    structured_path: str = ""
    email_path: str = ""
    summary_path: str = ""


def process_document(path: Path, llm: LLMClient, settings: Settings, dirs: dict) -> CaseResult:
    started = time.perf_counter()
    result = CaseResult(file_name=path.name)
    logger.info("Processing %s", path.name)

    # Step 1: ingestion + structured extraction (everything else depends on this)
    try:
        text = load_document(path, settings.max_chars)
        result.case = extract_case(llm, text)
    except Exception as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        result.duration_s = time.perf_counter() - started
        logger.error("FAILED %s -> %s", path.name, result.error)
        return result
    result.structured_path = write_structured(result, dirs)

    # Step 2: email and summary are independent, so run them in parallel
    errors = []
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix=f"gen-{path.stem[-3:]}") as pool:
        summary_future = pool.submit(generate_summary, llm, result.case, text)
        if result.case.complaint == "Yes":
            email_future = pool.submit(generate_email, llm, result.case, text, settings)
        else:
            email_future = None
            result.email_note = "No (not a complaint)"

        try:
            result.summary = summary_future.result()
            result.summary_path = write_summary(result, dirs)
        except Exception as exc:
            errors.append(f"summary: {type(exc).__name__}: {exc}")
        if email_future is not None:
            try:
                result.email = email_future.result()
                result.email_path = write_email(result, dirs, settings)
            except Exception as exc:
                errors.append(f"email: {type(exc).__name__}: {exc}")

    result.error = " | ".join(errors)
    result.status = "partial" if errors else "success"
    result.duration_s = time.perf_counter() - started
    logger.info("Finished %s [%s] in %.1fs", path.name, result.status, result.duration_s)
    return result


def run_batch(settings: Settings, llm: LLMClient) -> List[CaseResult]:
    """Process every eligible file in data/, write all outputs and the final report."""
    dirs = output_dirs(settings.output_dir)
    eligible, skipped = discover_documents(settings.data_dir)
    logger.info("Found %d eligible and %d unsupported file(s) in %s", len(eligible), len(skipped), settings.data_dir)

    with ThreadPoolExecutor(max_workers=settings.max_workers, thread_name_prefix="doc") as pool:
        futures = [pool.submit(process_document, p, llm, settings, dirs) for p in eligible]
        results = [f.result() for f in futures]  # keeps filename order

    for path in skipped:
        logger.warning("Skipping unsupported file: %s", path.name)
        results.append(CaseResult(file_name=path.name, status="skipped", error=f"unsupported file type '{path.suffix}'"))

    report_path = write_final_report(results, settings.output_dir)
    logger.info("Final report written to %s", report_path)
    return results
