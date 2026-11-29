import json
from pathlib import Path

import pytest

from pa_review.__main__ import main
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import DocExtraction, Status
from pa_review.pipeline import build_pipeline, run_folder

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"

EXPECTED = {
    "case_id": "PA-2025-847291",
    "patient": {"name": "Margaret A. Johnson", "date_of_birth": "1952-03-15", "mrn": "847291"},
    "request": {
        "procedure": "Robotic-Assisted Transbronchial Lung Biopsy",
        "cpt_codes": ["31629", "31632", "77012"],
        "requested_date": "2025-12-10",
    },
    "clinical_summary": {
        "finding": "Suspicious right upper lobe pulmonary nodule",
        "nodule_size": "18 x 15 mm",
        "lung_rads": "4B",
        "suv_max": 4.2,
        "fev1_percent": 62,
        "dlco_percent": 58,
        "coagulation_status": "Normal",
    },
}


@pytest.fixture(scope="module")
def result():
    return run_folder(CASE_DIR, mode="rules")


@pytest.fixture(scope="module")
def extractions() -> list[DocExtraction]:
    extractor = RulesExtractor()
    return [extractor.extract(d) for d in load_folder(CASE_DIR)]


def test_matches_required_output_except_reason(result):
    assert {k: v for k, v in result.items() if k not in ("recommendation", "audit")} == EXPECTED
    assert list(result)[:5] == ["case_id", "patient", "request", "clinical_summary", "recommendation"]
    assert list(result["clinical_summary"]) == list(EXPECTED["clinical_summary"])
    assert result["recommendation"]["status"] == "APPROVE"
    assert list(result["recommendation"]) == ["status", "reason"]


def test_reason_is_informative(result):
    reason = result["recommendation"]["reason"]
    assert reason
    assert "right upper lobe" in reason


def test_whole_percentages_are_ints_in_text(result):
    text = json.dumps(result)
    assert '"fev1_percent": 62,' in text
    assert '"dlco_percent": 58,' in text


def test_audit_contents(result):
    audit = result["audit"]
    assert audit["extraction_mode"] == "rules"
    assert audit["explainer"] == "template"
    assert audit["fallbacks"] == []
    assert len(audit["documents"]) == 5
    assert [c["status"] for c in audit["criteria"]] == ["PASS"] * 4
    assert {f["code"] for f in audit["flags"]} == {
        "PET_REPORT_MISSING",
        "CPT_ADDITIONAL_LOBE_UNSUPPORTED",
        "CPT_NAVIGATION_CODE_MISSING",
        "AGE_INCONSISTENT",
        "PENDING_PREPROCEDURE_ITEMS",
    }
    assert audit["blocking_reasons"] == []
    quote = audit["evidence"]["lung_rads"][0]
    assert {"source", "value", "quote"} <= quote.keys()
    json.dumps(result)  # fully serialisable


def test_strict_schema_omits_audit():
    assert "audit" not in run_folder(CASE_DIR, mode="rules", include_audit=False)


# --- negative scenarios: mutate extractions before consolidation -------------------------------


def _mutate(extractions, **update):
    return [e.model_copy(update=update) for e in extractions]


def _review(extractions):
    return build_pipeline(mode="rules").review(extractions)


def test_mrn_mismatch(extractions):
    changed = [e.model_copy(update={"mrn": "999999"}) if e.doc_type == "clinical_notes" else e for e in extractions]
    report = _review(changed)
    assert report.recommendation.status is Status.MANUAL_REVIEW
    assert "PATIENT_IDENTITY_MISMATCH" in report.recommendation.reason


def test_inr_2(extractions):
    changed = [e.model_copy(update={"inr": 2.0}) if e.doc_type == "lab_results" else e for e in extractions]
    report = _review(changed)
    assert report.recommendation.status is Status.MANUAL_REVIEW
    assert "NO_CONTRAINDICATION" in report.recommendation.reason
    assert report.clinical_summary["coagulation_status"] == "Abnormal"


def test_no_tissue_sampling_recommendation(extractions):
    report = _review(_mutate(extractions, tissue_sampling_recommended=None))
    assert report.recommendation.status is Status.MANUAL_REVIEW
    assert "TISSUE_SAMPLING_RECOMMENDED" in report.recommendation.reason


def test_missing_lung_rads(extractions):
    report = _review(_mutate(extractions, lung_rads=None))
    assert report.recommendation.status is Status.MANUAL_REVIEW
    assert "SUSPICIOUS_NODULE" in report.recommendation.reason
    assert report.clinical_summary["lung_rads"] is None
    assert report.clinical_summary["finding"] == "Pulmonary nodule (right upper lobe)"


# --- CLI -----------------------------------------------------------------------------------------


def test_cli_writes_output_file(tmp_path, capsys):
    out = tmp_path / "sub" / "output.json"
    assert main([str(CASE_DIR), "--out", str(out), "--mode", "rules"]) == 0
    written = json.loads(out.read_text())
    assert written["recommendation"]["status"] == "APPROVE"
    assert json.loads(capsys.readouterr().out) == written


def test_cli_strict_schema(tmp_path):
    out = tmp_path / "o.json"
    assert main([str(CASE_DIR), "--out", str(out), "--strict-schema"]) == 0
    assert "audit" not in json.loads(out.read_text())


def test_cli_errors_return_nonzero(tmp_path, capsys):
    assert main([str(tmp_path)]) == 1
    assert "error:" in capsys.readouterr().err
    assert main([str(CASE_DIR), "--mode", "llm"]) == 1
