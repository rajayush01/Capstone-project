"""Output writers: per-document files and the consolidated final_report.csv."""
import csv
import json
from pathlib import Path
from typing import List

from .config import Settings

REPORT_COLUMNS = [
    "file_name", "processing_status", "error", "customer_name", "email", "phone_number",
    "complaint_category", "complaint", "escalation_required", "supporting_document_available",
    "case_status", "issue_description", "resolution_provided", "email_generated",
    "case_overview", "recommended_next_action", "structured_file", "email_file", "summary_file",
    "duration_seconds",
]


def output_dirs(output_dir: Path) -> dict:
    dirs = {name: output_dir / name for name in ("structured_data", "customer_emails", "case_summaries")}
    for directory in dirs.values():
        directory.mkdir(parents=True, exist_ok=True)
    return dirs


def write_structured(result, dirs) -> str:
    path = dirs["structured_data"] / f"{Path(result.file_name).stem}.json"
    payload = {"source_file": result.file_name, "extracted": result.case.model_dump()}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return str(path.relative_to(dirs["structured_data"].parent))


def write_email(result, dirs, settings: Settings) -> str:
    path = dirs["customer_emails"] / f"{Path(result.file_name).stem}.txt"
    to = result.case.email or "(no email address in source document)"
    text = (f"To: {to}\nSubject: {result.email.subject}\n\n{result.email.body}\n\n"
            f"Warm regards,\n{settings.signature}\n")
    path.write_text(text, encoding="utf-8")
    return str(path.relative_to(dirs["customer_emails"].parent))


def write_summary(result, dirs) -> str:
    s = result.summary
    path = dirs["case_summaries"] / f"{Path(result.file_name).stem}.md"
    text = (f"# Case Summary - {result.file_name}\n\n"
            f"**Case overview:** {s.case_overview}\n\n**Key issue:** {s.key_issue}\n\n"
            f"**Action taken:** {s.action_taken}\n\n**Current status:** {s.current_status}\n\n"
            f"**Recommended next action:** {s.recommended_next_action}\n")
    path.write_text(text, encoding="utf-8")
    return str(path.relative_to(dirs["case_summaries"].parent))


def write_final_report(results: List, output_dir: Path) -> Path:
    path = output_dir / "final_report.csv"
    with path.open("w", newline="", encoding="utf-8-sig") as handle:  # utf-8-sig opens cleanly in Excel
        writer = csv.DictWriter(handle, fieldnames=REPORT_COLUMNS)
        writer.writeheader()
        for r in results:
            row = {"file_name": r.file_name, "processing_status": r.status, "error": r.error,
                   "email_generated": r.email_note or ("Yes" if r.email else "No"),
                   "structured_file": r.structured_path, "email_file": r.email_path,
                   "summary_file": r.summary_path, "duration_seconds": round(r.duration_s, 2)}
            if r.case:
                row.update({k: v for k, v in r.case.model_dump().items() if k in REPORT_COLUMNS})
            if r.summary:
                row["case_overview"] = r.summary.case_overview
                row["recommended_next_action"] = r.summary.recommended_next_action
            writer.writerow(row)
    return path
