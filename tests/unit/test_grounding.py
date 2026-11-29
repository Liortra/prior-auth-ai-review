from pathlib import Path

from pa_review.extraction.grounding import ground
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import DocExtraction, Document, Severity

DOC = Document(
    name="lab.pdf",
    doc_type="lab_results",
    text="Patient: JOHNSON, MARGARET A. DOB: 03/15/1952 MRN: 847291\nINR 1.0 0.9-1.1\nPlatelet Count 245 x10^3/uL\n"
    "Lung-RADS Category: 4B\nTissue diagnosis is\nrequired.",
)
CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"


def ex(**fields) -> DocExtraction:
    return DocExtraction(source="lab.pdf", doc_type="lab_results", **fields)


def codes(flags):
    return [f.code for f in flags]


def test_grounded_values_pass_unchanged():
    e = ex(inr=1.0, platelets_k=245.0, evidence={"inr": "INR 1.0 0.9-1.1", "platelets_k": "Platelet Count 245"})
    out, flags = ground(e, DOC)
    assert out == e
    assert flags == []


def test_quote_matching_ignores_whitespace_and_case():
    e = ex(tissue_sampling_recommended=True, evidence={"tissue_sampling_recommended": "tissue DIAGNOSIS is required."})
    out, flags = ground(e, DOC)
    assert out.tissue_sampling_recommended is True
    assert flags == []


def test_hallucinated_quote_drops_value_and_flags_minor():
    e = ex(inr=2.5, evidence={"inr": "INR 2.5 was measured on admission"})
    out, flags = ground(e, DOC)
    assert out.inr is None
    assert "inr" not in out.evidence
    assert codes(flags) == ["UNGROUNDED_VALUE"]
    assert flags[0].severity is Severity.MINOR
    assert flags[0].sources == ["lab.pdf"]
    assert "2.5" not in flags[0].message


def test_value_without_quote_is_dropped():
    out, flags = ground(ex(platelets_k=245.0), DOC)
    assert out.platelets_k is None
    assert codes(flags) == ["UNGROUNDED_VALUE"]


def test_list_field_dropped_to_empty_list():
    out, flags = ground(ex(cpt_codes=["31629"], evidence={"cpt_codes": "CPT 31629 requested"}), DOC)
    assert out.cpt_codes == []
    assert codes(flags) == ["UNGROUNDED_VALUE"]


def test_only_the_bad_field_is_dropped():
    e = ex(inr=1.0, platelets_k=999.0, evidence={"inr": "INR 1.0", "platelets_k": "Platelet Count 999 fake"})
    out, flags = ground(e, DOC)
    assert out.inr == 1.0
    assert out.platelets_k is None
    assert len(flags) == 1


def test_weak_evidence_number_not_in_quote_keeps_value():
    out, flags = ground(ex(inr=1.4, evidence={"inr": "INR 1.0 0.9-1.1"}), DOC)
    assert out.inr == 1.4
    assert codes(flags) == ["WEAK_EVIDENCE"]
    assert flags[0].severity is Severity.INFO


def test_weak_evidence_code_and_date_checks():
    ok = ex(
        lung_rads="4B",
        mrn="847291",
        date_of_birth="1952-03-15",
        evidence={
            "lung_rads": "Lung-RADS Category: 4B",
            "mrn": "MRN: 847291",
            "date_of_birth": "DOB: 03/15/1952",
        },
    )
    assert ground(ok, DOC)[1] == []
    bad = ex(
        lung_rads="4A",
        mrn="111111",
        date_of_birth="1952-03-16",
        evidence={
            "lung_rads": "Lung-RADS Category: 4B",
            "mrn": "MRN: 847291",
            "date_of_birth": "DOB: 03/15/1952",
        },
    )
    out, flags = ground(bad, DOC)
    assert codes(flags) == ["WEAK_EVIDENCE"] * 3
    assert out.lung_rads == "4A"  # level 2 never drops


def test_empty_extraction_has_no_flags():
    out, flags = ground(ex(), DOC)
    assert flags == []
    assert out.evidence == {}


def test_rules_output_on_sample_case_is_fully_grounded_and_strong():
    for doc in load_folder(CASE_DIR):
        extraction = RulesExtractor().extract(doc)
        out, flags = ground(extraction, doc)
        assert flags == [], (doc.name, [f.message for f in flags])
        assert out == extraction
