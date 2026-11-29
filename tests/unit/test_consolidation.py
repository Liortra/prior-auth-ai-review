from pathlib import Path

from pa_review.consolidation import consolidate
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import DocExtraction

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"


def ex(source: str, doc_type: str, **fields) -> DocExtraction:
    return DocExtraction(source=source, doc_type=doc_type, **fields)


def test_priority_prefers_authoritative_source_regardless_of_input_order():
    form = ex("form", "prior_auth_form", lung_rads="4A", nodule_size="18mm")
    ct = ex("ct", "ct_report", lung_rads="4B", nodule_size="18 x 15 mm")
    for order in ([form, ct], [ct, form]):
        facts = consolidate(order)
        assert facts.get("lung_rads") == "4B"
        assert facts.get("nodule_size") == "18 x 15 mm"


def test_first_non_null_falls_through_to_lower_priority():
    ct = ex("ct", "ct_report")
    notes = ex("notes", "clinical_notes", lung_rads="4B")
    assert consolidate([ct, notes]).get("lung_rads") == "4B"


def test_unlisted_doc_type_ranks_last():
    other = ex("x", "unknown", mrn="111")
    lab = ex("lab", "lab_results", mrn="222")
    assert consolidate([other, lab]).get("mrn") == "222"


def test_all_observations_kept_with_source_and_evidence():
    ct = ex("ct", "ct_report", lung_rads="4B", evidence={"lung_rads": "Lung-RADS Category: 4B"})
    form = ex("form", "prior_auth_form", lung_rads="4A")
    obs = consolidate([ct, form]).observations["lung_rads"]
    assert [(o.source, o.value, o.evidence) for o in obs] == [
        ("ct", "4B", "Lung-RADS Category: 4B"),
        ("form", "4A", None),
    ]


def test_malignancy_takes_max_and_matching_text():
    notes = ex("n", "clinical_notes", malignancy_risk_percent=68.0, malignancy_risk_text="Brock 68%")
    form = ex("f", "prior_auth_form", malignancy_risk_percent=71.0, malignancy_risk_text="Brock 68%, Mayo 71%")
    facts = consolidate([notes, form])
    assert facts.get("malignancy_risk_percent") == 71.0
    assert facts.get("malignancy_risk_text") == "Brock 68%, Mayo 71%"


def test_tissue_sampling_any_true_wins():
    a = ex("a", "ct_report", tissue_sampling_recommended=False)
    b = ex("b", "clinical_notes", tissue_sampling_recommended=True)
    assert consolidate([a, b]).get("tissue_sampling_recommended") is True
    assert consolidate([a]).get("tissue_sampling_recommended") is False
    assert "tissue_sampling_recommended" not in consolidate([ex("c", "pft")]).values


def test_pending_items_union_deduplicated():
    a = ex("a", "clinical_notes", pending_items=["EKG", "Consent"])
    b = ex("b", "prior_auth_form", pending_items=["EKG"])
    assert consolidate([a, b]).get("pending_items") == ["EKG", "Consent"]


def test_missing_values_are_absent_not_none():
    facts = consolidate([ex("a", "pft")])
    assert facts.get("inr") is None
    assert "inr" not in facts.values
    assert "cpt_codes" not in facts.values


def test_per_document_fields_observed_but_not_consolidated():
    facts = consolidate([ex("a", "pft", stated_age=73, document_date="2025-11-05")])
    assert "stated_age" not in facts.values
    assert facts.observations["stated_age"][0].value == 73


def test_doc_types_present_unique_in_order():
    facts = consolidate([ex("a", "pft"), ex("b", "ct_report"), ex("c", "pft")])
    assert facts.doc_types_present == ["pft", "ct_report"]


def test_sample_case_consolidated_values():
    extractor = RulesExtractor()
    facts = consolidate([extractor.extract(d) for d in load_folder(CASE_DIR)])
    expected = {
        "case_id": "PA-2025-847291",
        "patient_name": "Margaret A. Johnson",
        "date_of_birth": "1952-03-15",
        "mrn": "847291",
        "requesting_provider": "David Chen, MD",
        "cpt_codes": ["31629", "31632", "77012"],
        "nodule_location": "right upper lobe, posterior segment",
        "nodule_size": "18 x 15 mm",
        "nodule_max_diameter_mm": 18.0,
        "lung_rads": "4B",
        "suv_max": 4.2,
        "malignancy_risk_percent": 71.0,
        "fev1_percent": 62.0,
        "dlco_percent": 58.0,
        "inr": 1.0,
        "platelets_k": 245.0,
        "coagulation_normal": True,
        "tissue_sampling_recommended": True,
        "pending_items": ["EKG"],
    }
    for field, value in expected.items():
        assert facts.get(field) == value, field
    assert "pet_report" not in facts.doc_types_present
