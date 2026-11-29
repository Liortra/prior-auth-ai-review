import pytest

from pa_review.config import THRESHOLDS
from pa_review.criteria import (
    DEFAULT_CRITERIA,
    NoContraindication,
    ProcedureMatchesFindings,
    SuspiciousNodule,
    TissueSamplingRecommended,
    coagulation_status,
)
from pa_review.models import CaseFacts, CheckStatus, Observation

PASS, FAIL, UNKNOWN = CheckStatus.PASS, CheckStatus.FAIL, CheckStatus.UNKNOWN

GOOD = {
    "nodule_size": "18 x 15 mm",
    "nodule_location": "right upper lobe",
    "lung_rads": "4B",
    "malignancy_risk_percent": 71.0,
    "tissue_sampling_recommended": True,
    "procedure": "Robotic-Assisted Transbronchial Lung Biopsy",
    "cpt_codes": ["31629", "31632"],
    "icd10_codes": ["R91.1", "J44.9"],
    "procedure_rationale": "Peripheral lesion not accessible by conventional bronchoscopy",
    "inr": 1.0,
    "ptt_seconds": 28.4,
    "coagulation_normal": True,
    "platelets_k": 245.0,
    "fev1_percent": 62.0,
}


def facts(**overrides) -> CaseFacts:
    """GOOD values with overrides; an override of None removes the field."""
    values = {k: v for k, v in {**GOOD, **overrides}.items() if v is not None}
    return CaseFacts(values=values)


def status(criterion, **overrides):
    return criterion.evaluate(facts(**overrides), THRESHOLDS).status


# --- SUSPICIOUS_NODULE ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, PASS),
        ({"lung_rads": "4A", "malignancy_risk_percent": None}, PASS),
        ({"lung_rads": "3", "malignancy_risk_percent": 70.0}, PASS),
        ({"lung_rads": "3", "malignancy_risk_percent": 10.0}, FAIL),
        ({"lung_rads": "3", "malignancy_risk_percent": None}, UNKNOWN),
        ({"lung_rads": None}, UNKNOWN),
        ({"nodule_size": None, "nodule_location": None}, UNKNOWN),
    ],
)
def test_suspicious_nodule(overrides, expected):
    assert status(SuspiciousNodule(), **overrides) is expected


def test_risk_at_threshold_counts():
    at = THRESHOLDS.HIGH_RISK_MALIGNANCY_PERCENT
    assert status(SuspiciousNodule(), lung_rads="3", malignancy_risk_percent=at) is PASS


# --- TISSUE_SAMPLING_RECOMMENDED -------------------------------------------------------------


@pytest.mark.parametrize(("value", "expected"), [(True, PASS), (False, FAIL), (None, UNKNOWN)])
def test_tissue_sampling(value, expected):
    assert status(TissueSamplingRecommended(), tissue_sampling_recommended=value) is expected


# --- PROCEDURE_MATCHES_FINDINGS --------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, PASS),
        ({"procedure": "Total knee replacement"}, FAIL),
        ({"cpt_codes": ["77012"]}, FAIL),
        ({"icd10_codes": ["J44.9"]}, FAIL),
        ({"procedure": None}, UNKNOWN),
        ({"cpt_codes": None}, UNKNOWN),
        ({"icd10_codes": None}, UNKNOWN),
        ({"procedure_rationale": None}, UNKNOWN),
        ({"cpt_codes": ["77012"], "procedure_rationale": None}, FAIL),  # a definite mismatch wins over a gap
    ],
)
def test_procedure_matches_findings(overrides, expected):
    assert status(ProcedureMatchesFindings(), **overrides) is expected


# --- NO_CONTRAINDICATION ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, PASS),
        ({"inr": 1.5}, PASS),
        ({"inr": 2.0}, FAIL),
        ({"inr": 2.0, "coagulation_normal": True}, FAIL),  # numbers override a generic "normal"
        ({"ptt_seconds": 55.0}, FAIL),
        ({"platelets_k": 30.0}, FAIL),
        ({"fev1_percent": 35.0}, FAIL),
        ({"inr": None, "ptt_seconds": None}, PASS),  # explicit "coagulation normal" fills the gap
        ({"inr": None, "ptt_seconds": None, "coagulation_normal": None}, UNKNOWN),
        ({"platelets_k": None}, UNKNOWN),
        ({"fev1_percent": None}, UNKNOWN),
        ({"fev1_percent": None, "inr": 3.0}, FAIL),  # fail beats unknown
    ],
)
def test_no_contraindication(overrides, expected):
    assert status(NoContraindication(), **overrides) is expected


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, "Normal"),
        ({"inr": 2.0}, "Abnormal"),
        ({"ptt_seconds": 99.0}, "Abnormal"),
        ({"inr": None, "ptt_seconds": None, "coagulation_normal": None}, "Unknown"),
        ({"inr": 1.0, "ptt_seconds": None, "coagulation_normal": None}, "Unknown"),
    ],
)
def test_coagulation_status(overrides, expected):
    assert coagulation_status(facts(**overrides), THRESHOLDS) == expected


# --- shared behaviour -------------------------------------------------------------------------


def test_results_carry_detail_and_evidence():
    f = CaseFacts(
        values=GOOD,
        observations={"lung_rads": [Observation(source="ct", value="4B", evidence="Lung-RADS Category: 4B")]},
    )
    result = SuspiciousNodule().evaluate(f, THRESHOLDS)
    assert result.id == "SUSPICIOUS_NODULE"
    assert result.detail
    assert result.evidence == ["ct: Lung-RADS Category: 4B"]


def test_empty_facts_give_unknown_never_an_exception():
    empty = CaseFacts()
    for criterion in DEFAULT_CRITERIA:
        result = criterion.evaluate(empty, THRESHOLDS)
        assert result.status is UNKNOWN
        assert result.detail


def test_default_criteria_ids():
    assert [c.id for c in DEFAULT_CRITERIA] == [
        "SUSPICIOUS_NODULE",
        "TISSUE_SAMPLING_RECOMMENDED",
        "PROCEDURE_MATCHES_FINDINGS",
        "NO_CONTRAINDICATION",
    ]
