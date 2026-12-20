"""The three AI tasks. Each is a small, independent function with one LLM call."""
import logging
import re

from .config import Settings
from .llm_client import LLMClient
from .logger import LOGGER_NAME
from .prompts import (EMAIL_SYSTEM, EXTRACTION_SYSTEM, SUMMARY_SYSTEM, email_prompt,
                      extraction_prompt, summary_prompt)
from .schemas import CaseSummary, ComplaintCase, CustomerEmail

logger = logging.getLogger(f"{LOGGER_NAME}.tasks")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


def _ground_contact_details(case: ComplaintCase, source_text: str) -> ComplaintCase:
    """Anti-hallucination guard: contact details must literally appear in the source document."""
    updates = {}
    if case.email and case.email.lower() not in source_text.lower():
        logger.warning("Email '%s' not found in source text - removed", case.email)
        updates["email"] = None
    if case.phone_number and _digits(case.phone_number) not in _digits(source_text):
        logger.warning("Phone '%s' not found in source text - removed", case.phone_number)
        updates["phone_number"] = None
    return case.model_copy(update=updates) if updates else case


def extract_case(llm: LLMClient, document_text: str) -> ComplaintCase:
    """Task 1: Document -> validated ComplaintCase."""
    case = llm.generate_structured(EXTRACTION_SYSTEM, extraction_prompt(document_text), ComplaintCase)
    return _ground_contact_details(case, document_text)


def generate_email(llm: LLMClient, case: ComplaintCase, document_text: str, settings: Settings) -> CustomerEmail:
    """Task 2: Extracted data + document -> customer email."""
    system = EMAIL_SYSTEM.format(company=settings.company_name)
    return llm.generate_structured(system, email_prompt(case.model_dump(), document_text), CustomerEmail)


def generate_summary(llm: LLMClient, case: ComplaintCase, document_text: str) -> CaseSummary:
    """Task 3: Extracted data + document -> internal case summary."""
    return llm.generate_structured(SUMMARY_SYSTEM, summary_prompt(case.model_dump(), document_text), CaseSummary)
