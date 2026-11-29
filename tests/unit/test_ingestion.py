from pathlib import Path

import pytest

from pa_review.config import THRESHOLDS, Settings
from pa_review.errors import IngestionError
from pa_review.ingestion import classify, load_files, load_folder

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"

EXPECTED = {
    "01_Prior_Auth_Request_Form.pdf": "prior_auth_form",
    "02_Clinical_Notes_H_and_P.pdf": "clinical_notes",
    "03_CT_Chest_Report.pdf": "ct_report",
    "04_Laboratory_Results.pdf": "lab_results",
    "05_Pulmonary_Function_Tests.pdf": "pft",
}


def test_sample_case_classification():
    docs = load_folder(CASE_DIR)
    assert {d.name: d.doc_type for d in docs} == EXPECTED
    assert all(d.text.strip() for d in docs)


def test_empty_folder_raises(tmp_path):
    with pytest.raises(IngestionError):
        load_folder(tmp_path)


def test_missing_folder_raises(tmp_path):
    with pytest.raises(IngestionError):
        load_folder(tmp_path / "nope")


def test_temp_files_skipped(tmp_path):
    (tmp_path / "~$temp.pdf").write_bytes(b"x")
    with pytest.raises(IngestionError):
        load_folder(tmp_path)
    with pytest.raises(IngestionError):
        load_files([tmp_path / "~$temp.pdf"])


def test_corrupt_pdf_raises(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(IngestionError):
        load_files([bad])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "unknown"),
        ("hello", "unknown"),
        ("PULMONARY FUNCTION TEST REPORT", "pft"),
        ("DIAGNOSTIC IMAGING REPORT\nEXAMINATION: PET-CT whole body", "pet_report"),
        ("EXAMINATION: CT Chest", "ct_report"),
        ("MEDICARE PRIOR AUTHORIZATION REQUEST", "prior_auth_form"),
        ("LABORATORY REPORT", "lab_results"),
        ("PULMONARY CONSULTATION NOTE", "clinical_notes"),
    ],
)
def test_classify_short_strings(text, expected):
    assert classify(text) == expected


def test_classify_uses_header_only():
    body = "x" * 800 + " LABORATORY REPORT"
    assert classify("PULMONARY CONSULTATION NOTE\n" + body) == "clinical_notes"
    assert classify(body) == "unknown"


def test_settings_defaults_and_env(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("PA_MODEL", "my-model")
    s = Settings.from_env()
    assert s.model == "my-model"
    assert not s.llm_enabled
    assert Settings(anthropic_api_key="k").llm_enabled


def test_thresholds_values():
    assert {"4A", "4B", "4X"} == THRESHOLDS.SUSPICIOUS_LUNG_RADS
    assert THRESHOLDS.MAX_INR == 1.5
    assert "31629" in THRESHOLDS.BIOPSY_CPT
