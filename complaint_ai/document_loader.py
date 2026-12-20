"""Document ingestion: discover files in data/ and extract plain text (.txt, .pdf, .docx)."""
import logging
from pathlib import Path
from typing import List, Tuple

from .logger import LOGGER_NAME

logger = logging.getLogger(f"{LOGGER_NAME}.loader")

SUPPORTED_EXTENSIONS = {".txt", ".pdf", ".docx"}


class DocumentLoadError(Exception):
    """Raised when a single document cannot be read. Never stops the whole batch."""


def discover_documents(data_dir: Path) -> Tuple[List[Path], List[Path]]:
    """Return (eligible_files, skipped_files) sorted by name. Hidden files are ignored."""
    eligible, skipped = [], []
    for path in sorted(data_dir.iterdir()):
        if not path.is_file() or path.name.startswith((".", "~$")):
            continue
        (eligible if path.suffix.lower() in SUPPORTED_EXTENSIONS else skipped).append(path)
    return eligible, skipped


def _read_txt(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentLoadError("could not decode text file")


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    if reader.is_encrypted:
        raise DocumentLoadError("PDF is password protected")
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _read_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            parts.append(" : ".join(c for c in cells if c))
    return "\n".join(parts)


_READERS = {".txt": _read_txt, ".pdf": _read_pdf, ".docx": _read_docx}


def load_document(path: Path, max_chars: int) -> str:
    """Extract text from one file, raising DocumentLoadError with a readable reason."""
    reader = _READERS.get(path.suffix.lower())
    if reader is None:
        raise DocumentLoadError(f"unsupported file type '{path.suffix}'")
    try:
        text = reader(path)
    except DocumentLoadError:
        raise
    except Exception as exc:  # corrupt files raise many different library errors
        raise DocumentLoadError(f"cannot read {path.suffix} file ({type(exc).__name__}: {exc})") from exc

    text = text.strip()
    if not text:
        raise DocumentLoadError("no extractable text (empty file or scanned image PDF)")
    if len(text) > max_chars:
        logger.warning("%s truncated from %d to %d characters", path.name, len(text), max_chars)
        text = text[:max_chars]
    return text
