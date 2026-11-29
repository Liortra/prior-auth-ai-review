from pathlib import Path

import pytest

from pa_review.extraction.base import Extractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import Document

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"

COMMON = {
    "patient_name": "Margaret A. Johnson",
    "date_of_birth": "1952-03-15",
}

# Per-document expectations from docs/CASE_ANALYSIS.md (fields the document states).
EXPECTED: dict[str, dict[str, object]] = {
    "01_Prior_Auth_Request_Form.pdf": {
        **COMMON,
        "case_id": "PA-2025-847291",
        "mrn": None,
        "stated_age": 72,
        "document_date": "2025-11-15",
        "requesting_provider": "David Chen, MD",
        "procedure": "Robotic-Assisted Transbronchial Lung Biopsy",
        "cpt_codes": ["31629", "31632", "77012"],
        "icd10_codes": ["R91.1", "F17.211", "J44.9", "Z77.22"],
        "requested_date": "2025-12-10",
        "facility": "UC Davis Medical Center, Sacramento, CA",
        "nodule_location": "right upper lobe, posterior segment",
        "nodule_size": "18mm",
        "nodule_max_diameter_mm": 18.0,
        "lung_rads": "4B",
        "suv_max": 4.2,
        "malignancy_risk_percent": 71.0,
        "malignancy_risk_text": "Brock 68%, Mayo 71%",
        "fev1_percent": 62.0,
        "dlco_percent": None,
        "tissue_sampling_recommended": True,
        "pending_items": [],
    },
    "02_Clinical_Notes_H_and_P.pdf": {
        **COMMON,
        "case_id": None,
        "mrn": "847291",
        "stated_age": 72,
        "document_date": "2025-11-10",
        "requesting_provider": "David Chen, MD",
        "procedure": None,
        "cpt_codes": [],
        "nodule_location": "right upper lobe, posterior segment",
        "nodule_size": "18mm",
        "nodule_max_diameter_mm": 18.0,
        "nodule_characteristics": "part-solid, spiculated margins",
        "lung_rads": "4B",
        "suv_max": 4.2,
        "malignancy_risk_percent": 68.0,
        "fev1_percent": 62.0,
        "dlco_percent": 58.0,
        "coagulation_normal": True,
        "inr": None,
        "tissue_sampling_recommended": True,
        "pending_items": ["EKG"],
    },
    "03_CT_Chest_Report.pdf": {
        **COMMON,
        "mrn": "847291",
        "stated_age": 72,
        "document_date": "2025-10-15",
        "requesting_provider": None,
        "nodule_location": "right upper lobe, posterior segment",
        "nodule_size": "18 x 15 mm",
        "nodule_max_diameter_mm": 18.0,
        "nodule_characteristics": "part-solid, spiculated margins, 12 mm solid component",
        "lung_rads": "4B",
        "suv_max": None,
        "fev1_percent": None,
        "tissue_sampling_recommended": True,
    },
    "04_Laboratory_Results.pdf": {
        **COMMON,
        "mrn": "847291",
        "document_date": "2025-11-08",
        "pt_seconds": 12.1,
        "inr": 1.0,
        "ptt_seconds": 28.4,
        "platelets_k": 245.0,
        "coagulation_normal": True,
        "nodule_size": None,
        "lung_rads": None,
        "tissue_sampling_recommended": None,
    },
    "05_Pulmonary_Function_Tests.pdf": {
        **COMMON,
        "mrn": "847291",
        "stated_age": 73,
        "document_date": "2025-11-05",
        "fev1_percent": 62.0,
        "dlco_percent": 58.0,
        "inr": None,
        "nodule_size": None,
        "tissue_sampling_recommended": None,
    },
}

DOCS = {d.name: d for d in load_folder(CASE_DIR)}


def _collapse(s: str) -> str:
    return " ".join(s.split())


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_sample_document_values(name):
    result = RulesExtractor().extract(DOCS[name])
    assert result.source == name
    assert result.doc_type == DOCS[name].doc_type
    for field, expected in EXPECTED[name].items():
        assert getattr(result, field) == expected, field


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_evidence_is_verbatim_and_complete(name):
    doc = DOCS[name]
    result = RulesExtractor().extract(doc)
    text = _collapse(doc.text)
    assert result.evidence, "expected some evidence"
    for field, quote in result.evidence.items():
        assert _collapse(quote) in text, field
    for field in result.model_fields_set - {"source", "doc_type", "evidence"}:
        assert field in result.evidence, f"{field} has a value but no evidence"


def test_procedure_rationale_from_form_and_notes():
    form = RulesExtractor().extract(DOCS["01_Prior_Auth_Request_Form.pdf"])
    notes = RulesExtractor().extract(DOCS["02_Clinical_Notes_H_and_P.pdf"])
    assert "not accessible via conventional bronchoscopy" in (form.procedure_rationale or "")
    assert "pneumothorax" in (form.procedure_rationale or "")
    assert "Lower pneumothorax risk" in (notes.procedure_rationale or "")


def test_empty_text_yields_no_facts():
    result = RulesExtractor().extract(Document(name="x.pdf", doc_type="unknown", text=""))
    assert result.model_dump(exclude={"source", "doc_type", "evidence"}, exclude_defaults=True) == {}
    assert result.evidence == {}


def test_does_not_guess_missing_values():
    text = "EXAMINATION: CT Chest\n1.25mm slice thickness. Nodule in the chest."
    result = RulesExtractor().extract(Document(name="x.pdf", doc_type="ct_report", text=text))
    assert result.nodule_size is None
    assert result.lung_rads is None
    assert result.tissue_sampling_recommended is None


def test_conforms_to_extractor_protocol():
    extractor: Extractor = RulesExtractor()
    assert extractor.name == "rules"
