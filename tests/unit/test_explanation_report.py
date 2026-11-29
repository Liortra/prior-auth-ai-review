from pa_review.explanation import TemplateExplainer
from pa_review.models import (
    CaseFacts,
    CheckResult,
    CheckStatus,
    Decision,
    Flag,
    Severity,
    Status,
)
from pa_review.report import build_report, to_required_json

FACTS = CaseFacts(
    values={
        "case_id": "PA-1",
        "nodule_location": "right upper lobe, posterior segment",
        "nodule_size": "18 x 15 mm",
        "lung_rads": "4B",
        "fev1_percent": 62.0,
        "dlco_percent": 58.5,
        "suv_max": 4.0,
        "inr": 1.0,
        "ptt_seconds": 28.0,
    }
)
PASSING = [CheckResult(id="SUSPICIOUS_NODULE", description="d", status=CheckStatus.PASS, detail="ok")]


def test_template_approve_is_two_sentences_without_flag_codes():
    flags = [Flag(code="AGE_INCONSISTENT", severity=Severity.MINOR, message="m")]
    facts = CaseFacts(values={**FACTS.values, "procedure_rationale": "Lower pneumothorax risk given COPD"})
    reason = TemplateExplainer().explain(facts, Decision(status=Status.APPROVE), PASSING, flags)
    assert "right upper lobe" in reason
    assert "18 x 15 mm" in reason
    assert "Lung-RADS 4B" in reason
    assert "FEV1 62%" in reason
    assert "pneumothorax" in reason
    assert "AGE_INCONSISTENT" not in reason
    assert reason.count(". ") == 1 and reason.endswith(".")


def test_template_manual_review_lists_blocking_reasons():
    decision = Decision(status=Status.MANUAL_REVIEW, blocking_reasons=["A UNKNOWN: x", "B FAIL: y"])
    reason = TemplateExplainer().explain(FACTS, decision, [], [])
    assert reason == "Manual review required: A UNKNOWN: x; B FAIL: y."


def test_template_handles_sparse_facts():
    reason = TemplateExplainer().explain(CaseFacts(), Decision(status=Status.APPROVE), [], [])
    assert reason.startswith("The clinical findings (suspicious nodule) support tissue diagnosis.")
    assert "requested requested" not in reason


def test_report_json_shape_and_int_percentages():
    report = build_report(FACTS, Decision(status=Status.APPROVE), PASSING, [], "because")
    out = to_required_json(report)
    assert list(out) == ["case_id", "patient", "request", "clinical_summary", "recommendation", "audit"]
    summary = out["clinical_summary"]
    assert summary["fev1_percent"] == 62
    assert isinstance(summary["fev1_percent"], int)
    assert summary["dlco_percent"] == 58.5
    assert summary["suv_max"] == 4.0
    assert summary["coagulation_status"] == "Normal"
    assert summary["finding"] == "Suspicious right upper lobe pulmonary nodule"
    assert out["patient"] == {"name": None, "date_of_birth": None, "mrn": None}
    assert "audit" not in to_required_json(report, include_audit=False)


def test_report_finding_when_not_suspicious_and_coagulation_unknown():
    facts = CaseFacts(values={"nodule_location": "RUL", "nodule_size": "5 mm"})
    failing = [CheckResult(id="SUSPICIOUS_NODULE", description="d", status=CheckStatus.FAIL, detail="no")]
    out = to_required_json(build_report(facts, Decision(status=Status.MANUAL_REVIEW), failing, [], "r"))
    assert out["clinical_summary"]["finding"] == "Pulmonary nodule (right upper lobe)"
    assert out["clinical_summary"]["coagulation_status"] == "Unknown"
    assert out["recommendation"]["status"] == "MANUAL_REVIEW"
