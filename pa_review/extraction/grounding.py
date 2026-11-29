"""Hallucination guard (ADR-003): every extracted value must be backed by a real quote.

Level 1 - the evidence quote must occur in the source text, otherwise the value
is dropped (so downstream it is UNKNOWN -> MANUAL_REVIEW) and ``UNGROUNDED_VALUE``
is raised. Level 2 - for scalar values, the value must appear in its quote,
otherwise ``WEAK_EVIDENCE`` is raised without dropping anything.
"""

from __future__ import annotations

import re

from pa_review.models import DocExtraction, Document, Flag, Severity
from pa_review.normalize import to_iso_date

_NOT_VALUES = frozenset({"source", "doc_type", "evidence"})
VALUE_FIELDS: tuple[str, ...] = tuple(f for f in DocExtraction.model_fields if f not in _NOT_VALUES)

_NUMERIC = (
    "stated_age",
    "nodule_max_diameter_mm",
    "suv_max",
    "malignancy_risk_percent",
    "fev1_percent",
    "dlco_percent",
    "pt_seconds",
    "inr",
    "ptt_seconds",
    "platelets_k",
)
_CODES = ("lung_rads", "mrn", "case_id")
_DATES = ("date_of_birth", "document_date", "requested_date")

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4}|[A-Z][a-z]+\.? \d{1,2}, \d{4}")


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def _is_empty(value: object) -> bool:
    return value is None or value == [] or value == ""


def _supported(field: str, value: object, quote: str) -> bool:
    """Does the scalar ``value`` appear in ``quote`` (numbers by value, dates by parsed date)?"""
    if field in _NUMERIC and isinstance(value, int | float) and not isinstance(value, bool):
        return any(float(tok) == float(value) for tok in _NUMBER.findall(quote))
    if field in _CODES:
        return _norm(str(value)) in _norm(quote)
    if field in _DATES:
        return any(to_iso_date(tok) == value for tok in _DATE.findall(quote))
    return True


def ground(extraction: DocExtraction, doc: Document) -> tuple[DocExtraction, list[Flag]]:
    """Drop ungrounded values and flag weak evidence; returns a new extraction and the flags."""
    source_text = _norm(doc.text)
    updates: dict[str, object] = {}
    evidence: dict[str, str] = {}
    flags: list[Flag] = []
    for field in VALUE_FIELDS:
        value = getattr(extraction, field)
        if _is_empty(value):
            continue
        quote = extraction.evidence.get(field, "")
        if not quote or _norm(quote) not in source_text:
            updates[field] = DocExtraction.model_fields[field].get_default(call_default_factory=True)
            reason = "no evidence quote" if not quote else "evidence quote not found in the document"
            flags.append(
                Flag(
                    code="UNGROUNDED_VALUE",
                    severity=Severity.MINOR,
                    message=f"{field} dropped: {reason}",
                    sources=[doc.name],
                )
            )
            continue
        evidence[field] = quote
        if not _supported(field, value, quote):
            flags.append(
                Flag(
                    code="WEAK_EVIDENCE",
                    severity=Severity.INFO,
                    message=f"{field}: the value does not appear in its evidence quote",
                    sources=[doc.name],
                )
            )
    return extraction.model_copy(update={**updates, "evidence": evidence}), flags
