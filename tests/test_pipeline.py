"""Offline tests (mock LLM, no API key needed). Run: pytest -q"""
import csv
import dataclasses
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from complaint_ai.config import Settings
from complaint_ai.document_loader import DocumentLoadError, discover_documents, load_document
from complaint_ai.llm_client import LLMClient, MockClient
from complaint_ai.schemas import ComplaintCase, CustomerEmail
from complaint_ai.tasks import extract_case
from complaint_ai.workflow import run_batch

DATA = Path(__file__).resolve().parent.parent / "data"


def test_loader_reads_all_three_formats():
    assert "Priya Sharma" in load_document(DATA / "complaint_001.pdf", 20000)
    assert "Anita Desai" in load_document(DATA / "complaint_003.txt", 20000)
    assert "Mohammed Iqbal" in load_document(DATA / "complaint_004.docx", 20000)  # table content too


def test_corrupt_pdf_raises_clean_error():
    with pytest.raises(DocumentLoadError):
        load_document(DATA / "complaint_007_corrupt.pdf", 20000)


def test_schema_normalises_blanks_and_bad_email():
    case = ComplaintCase(
        customer_name="N/A", email="not-an-email", phone_number="", complaint_category="Other",
        issue_description="x", resolution_provided="none", complaint="Yes",
        escalation_required="No", supporting_document_available="No", case_status="Open")
    assert case.customer_name is None and case.email is None
    assert case.phone_number is None and case.resolution_provided is None


def test_non_complaint_forces_status():
    case = ComplaintCase(
        customer_name="A", email=None, phone_number=None, complaint_category="Other",
        issue_description="praise", resolution_provided=None, complaint="No",
        escalation_required="Yes", supporting_document_available="No", case_status="Open")
    assert case.case_status == "Not a Complaint" and case.escalation_required == "No"


def test_email_rejects_placeholders():
    with pytest.raises(ValueError):
        CustomerEmail(subject="Hi", body="Dear customer, thank you for writing to us. Regards, [Your Name]")


class HallucinatingClient(LLMClient):
    """Returns an email and phone that are NOT in the document."""
    def _complete_json(self, system, prompt, schema):
        return ('{"customer_name":"Test","email":"fake@invented.com","phone_number":"+1 555 000 1111",'
                '"complaint_category":"Other","issue_description":"issue","resolution_provided":null,'
                '"complaint":"Yes","escalation_required":"No","supporting_document_available":"No","case_status":"Open"}')


def test_hallucinated_contact_details_are_removed():
    case = extract_case(HallucinatingClient(max_retries=1), "Customer Test wrote about an issue.")
    assert case.email is None and case.phone_number is None


@pytest.fixture
def batch(tmp_path):
    data = tmp_path / "data"
    shutil.copytree(DATA, data)
    (data / "readme.md").write_text("unsupported", encoding="utf-8")
    settings = dataclasses.replace(
        Settings.from_env(), provider="mock", data_dir=data, output_dir=tmp_path / "out", max_workers=3)
    return settings, run_batch(settings, MockClient())


def test_batch_processes_everything_and_isolates_failures(batch):
    settings, results = batch
    status = {r.file_name: r.status for r in results}
    assert status["complaint_001.pdf"] == "success"
    assert status["complaint_007_corrupt.pdf"] == "failed"
    assert status["readme.md"] == "skipped"
    assert sum(s == "success" for s in status.values()) == 6


def test_outputs_and_report_created(batch):
    settings, _ = batch
    out = settings.output_dir
    assert (out / "structured_data" / "complaint_001.json").exists()
    assert (out / "customer_emails" / "complaint_001.txt").exists()
    assert (out / "case_summaries" / "complaint_001.md").exists()
    assert not (out / "customer_emails" / "complaint_005.txt").exists()  # not a complaint -> no email
    rows = list(csv.DictReader((out / "final_report.csv").open(encoding="utf-8-sig")))
    assert len(rows) == 8
    row5 = next(r for r in rows if r["file_name"] == "complaint_005.txt")
    assert row5["complaint"] == "No" and row5["case_status"] == "Not a Complaint"
