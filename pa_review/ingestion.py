"""PDF -> text -> Document (with doc_type). The only module that reads input files."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

import pdfplumber

from pa_review.errors import IngestionError
from pa_review.models import DocType, Document

# Only the header of a document decides its type: clinical notes mention CT,
# labs and PFTs in their body, so scanning the full text would misclassify them.
_HEADER_CHARS = 700

# (doc_type, pattern) - first match wins, so order from most to least specific.
_RULES: list[tuple[DocType, re.Pattern[str]]] = [
    ("prior_auth_form", re.compile(r"prior\s+authori[sz]ation\s+request|organizational\s+determination", re.I)),
    ("pet_report", re.compile(r"\bPET[-/ ]?CT\b|positron\s+emission|EXAMINATION:\s*PET", re.I)),
    ("ct_report", re.compile(r"EXAMINATION:\s*CT|diagnostic\s+imaging\s+report|computed\s+tomography", re.I)),
    ("pft", re.compile(r"pulmonary\s+function\s+test|spirometry", re.I)),
    ("lab_results", re.compile(r"laboratory\s+report|clinical\s+laborator", re.I)),
    ("clinical_notes", re.compile(r"consultation\s+note|history\s+and\s+physical|H\s*&\s*P\b|progress\s+note", re.I)),
]


def classify(text: str) -> DocType:
    """Guess the document type from keywords in its header; ``unknown`` if none match."""
    header = text[:_HEADER_CHARS]
    for doc_type, pattern in _RULES:
        if pattern.search(header):
            return doc_type
    return "unknown"


def _read_pdf(path: Path) -> str:
    try:
        with pdfplumber.open(path) as pdf:
            return "\n".join(page.extract_text() or "" for page in pdf.pages)
    except Exception as exc:  # pdfplumber/pdfminer raise many unrelated types
        raise IngestionError(f"Cannot read PDF '{path.name}': {type(exc).__name__}") from exc


def load_files(paths: Iterable[Path | str]) -> list[Document]:
    """Read the given PDFs into Documents, skipping Office temp files (``~$*``)."""
    docs: list[Document] = []
    for raw in paths:
        path = Path(raw)
        if path.name.startswith("~$"):
            continue
        if not path.is_file():
            raise IngestionError(f"File not found: {path.name}")
        text = _read_pdf(path)
        docs.append(Document(name=path.name, doc_type=classify(text), text=text))
    if not docs:
        raise IngestionError("No PDF documents provided")
    return docs


def load_folder(path: Path | str) -> list[Document]:
    """Load every PDF in a folder (sorted by name)."""
    folder = Path(path)
    if not folder.is_dir():
        raise IngestionError(f"Not a folder: {folder.name}")
    pdfs = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".pdf" and not p.name.startswith("~$"))
    if not pdfs:
        raise IngestionError(f"No PDF files found in '{folder.name}'")
    return load_files(pdfs)
