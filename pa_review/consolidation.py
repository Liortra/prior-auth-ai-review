"""Merge per-document extractions into one CaseFacts using source priority.

The priority table is data (ARCHITECTURE section 4), so changing which document
is authoritative for a field never touches control flow. Every observation is
kept so consistency checks and the audit report can see all sources.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from pa_review.models import CaseFacts, DocExtraction, DocType, Observation

_FORM_FIRST: tuple[DocType, ...] = ("prior_auth_form", "clinical_notes")
_IMAGING: tuple[DocType, ...] = ("ct_report", "clinical_notes", "prior_auth_form")
_LUNG_FUNCTION: tuple[DocType, ...] = ("pft", "clinical_notes", "prior_auth_form")
_COAGULATION: tuple[DocType, ...] = ("lab_results", "clinical_notes")

# Document types in order of authority; unlisted types rank last (input order).
PRIORITY: dict[str, tuple[DocType, ...]] = {
    **dict.fromkeys(
        (
            "case_id",
            "patient_name",
            "date_of_birth",
            "requesting_provider",
            "procedure",
            "cpt_codes",
            "icd10_codes",
            "requested_date",
            "facility",
        ),
        _FORM_FIRST,
    ),
    "mrn": ("clinical_notes", "lab_results", "ct_report", "pft"),
    **dict.fromkeys(
        ("nodule_location", "nodule_size", "nodule_max_diameter_mm", "nodule_characteristics", "lung_rads"),
        _IMAGING,
    ),
    "suv_max": ("pet_report", "clinical_notes", "prior_auth_form"),
    **dict.fromkeys(("fev1_percent", "dlco_percent"), _LUNG_FUNCTION),
    **dict.fromkeys(("pt_seconds", "inr", "ptt_seconds", "platelets_k", "coagulation_normal"), _COAGULATION),
    "procedure_rationale": ("clinical_notes", "prior_auth_form"),
}

# Fields that are per-document by nature: observed (for checks) but never consolidated.
OBSERVATION_ONLY = frozenset({"stated_age", "document_date"})
_NOT_FACTS = frozenset({"source", "doc_type", "evidence"})

FIELDS: tuple[str, ...] = tuple(f for f in DocExtraction.model_fields if f not in _NOT_FACTS)


def _is_empty(value: object) -> bool:
    return value is None or value == [] or value == ""


def _max_risk_percent(items: Sequence[DocExtraction]) -> object:
    values = [e.malignancy_risk_percent for e in items if e.malignancy_risk_percent is not None]
    return max(values) if values else None


def _risk_text_of_max(items: Sequence[DocExtraction]) -> object:
    scored = [e for e in items if e.malignancy_risk_percent is not None and e.malignancy_risk_text]
    if scored:
        return max(scored, key=lambda e: e.malignancy_risk_percent or 0.0).malignancy_risk_text
    return next((e.malignancy_risk_text for e in items if e.malignancy_risk_text), None)


def _any_true(items: Sequence[DocExtraction]) -> object:
    values = [e.tissue_sampling_recommended for e in items if e.tissue_sampling_recommended is not None]
    return any(values) if values else None


def _union_pending(items: Sequence[DocExtraction]) -> object:
    merged = list(dict.fromkeys(p for e in items for p in e.pending_items))
    return merged or None


# Fields that combine all sources instead of taking the first by priority.
MERGERS: dict[str, Callable[[Sequence[DocExtraction]], object]] = {
    "malignancy_risk_percent": _max_risk_percent,
    "malignancy_risk_text": _risk_text_of_max,
    "tissue_sampling_recommended": _any_true,
    "pending_items": _union_pending,
}


def _by_authority(field: str, items: Sequence[DocExtraction]) -> list[DocExtraction]:
    order = PRIORITY.get(field, ())
    rank = {doc_type: i for i, doc_type in enumerate(order)}
    return sorted(items, key=lambda e: rank.get(e.doc_type, len(order)))  # sorted() is stable


def _choose(field: str, items: Sequence[DocExtraction]) -> object:
    if field in MERGERS:
        return MERGERS[field](items)
    for item in _by_authority(field, items):
        value = getattr(item, field)
        if not _is_empty(value):
            return value
    return None


def consolidate(extractions: Sequence[DocExtraction]) -> CaseFacts:
    """Build the single CaseFacts view: chosen value per field plus all observations."""
    values: dict[str, object] = {}
    observations: dict[str, list[Observation]] = {}
    for field in FIELDS:
        seen = [
            Observation(source=e.source, value=getattr(e, field), evidence=e.evidence.get(field))
            for e in extractions
            if not _is_empty(getattr(e, field))
        ]
        if seen:
            observations[field] = seen
        if field in OBSERVATION_ONLY:
            continue
        chosen = _choose(field, extractions)
        if not _is_empty(chosen):
            values[field] = chosen
    return CaseFacts(
        values=values,
        observations=observations,
        doc_types_present=list(dict.fromkeys(e.doc_type for e in extractions)),
    )
