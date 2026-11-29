import pytest

from pa_review.config import THRESHOLDS
from pa_review.consistency import (
    DEFAULT_CHECKS,
    AgeInconsistent,
    CptAdditionalLobeUnsupported,
    CptNavigationCodeMissing,
    LungRadsMismatch,
    NoduleLocationMismatch,
    NoduleSizeMismatch,
    PatientIdentityMismatch,
    PendingPreprocedureItems,
    PetReportMissing,
    PftMismatch,
    SuvMismatch,
    run_checks,
)
from pa_review.models import CaseFacts, Observation, Severity


def make_facts(observed: dict[str, list[tuple[str, object]]] | None = None, doc_types=(), **values) -> CaseFacts:
    """Hand-built facts: ``observed`` maps field -> [(source, value)]; ``values`` are consolidated values."""
    observations = {f: [Observation(source=s, value=v) for s, v in pairs] for f, pairs in (observed or {}).items()}
    return CaseFacts(values=values, observations=observations, doc_types_present=list(doc_types))


def run(check, facts):
    return check.run(facts, THRESHOLDS)


# --- disagreement checks: (check, field, matching pair, differing pair) ---------------------
CASES = [
    (PatientIdentityMismatch(), "mrn", ("847291", "847291"), ("847291", "999999")),
    (PatientIdentityMismatch(), "patient_name", ("Margaret A. Johnson", "margaret a.  johnson"), ("A B", "C D")),
    (PatientIdentityMismatch(), "date_of_birth", ("1952-03-15", "1952-03-15"), ("1952-03-15", "1953-03-15")),
    (NoduleSizeMismatch(), "nodule_max_diameter_mm", (18.0, 19.5), (18.0, 25.0)),
    (
        NoduleLocationMismatch(),
        "nodule_location",
        ("right upper lobe, posterior segment", "RUL"),
        ("right upper lobe", "left lower lobe"),
    ),
    (LungRadsMismatch(), "lung_rads", ("4B", "4b"), ("4B", "3")),
    (PftMismatch(), "fev1_percent", (62.0, 63.5), (62.0, 70.0)),
    (PftMismatch(), "dlco_percent", (58.0, 58.0), (58.0, 40.0)),
    (SuvMismatch(), "suv_max", (4.2, 4.2), (4.2, 6.0)),
]


@pytest.mark.parametrize(("check", "field", "same", "different"), CASES)
def test_disagreement_check_pass_and_fail(check, field, same, different):
    ok = make_facts({field: [("a", same[0]), ("b", same[1])]})
    assert run(check, ok) == []
    bad = run(check, make_facts({field: [("a", different[0]), ("b", different[1])]}))
    assert len(bad) == 1
    assert bad[0].code == check.code
    assert bad[0].severity is Severity.MATERIAL
    assert bad[0].sources == ["a", "b"]
    assert field in bad[0].message


@pytest.mark.parametrize(("check", "field", "same", "different"), CASES)
def test_disagreement_check_single_or_no_observation_is_quiet(check, field, same, different):
    assert run(check, make_facts({field: [("a", same[0])]})) == []
    assert run(check, make_facts()) == []


def test_flag_message_never_contains_values():
    flags = run(PatientIdentityMismatch(), make_facts({"mrn": [("a", "847291"), ("b", "123456")]}))
    assert "847291" not in flags[0].message


def test_pet_report_missing():
    obs = {"suv_max": [("form", 4.2)]}
    flag = run(PetReportMissing(), make_facts(obs, doc_types=["prior_auth_form"]))[0]
    assert flag.severity is Severity.MINOR
    assert run(PetReportMissing(), make_facts(obs, doc_types=["pet_report"])) == []
    assert run(PetReportMissing(), make_facts(doc_types=["prior_auth_form"])) == []


def test_additional_lobe_cpt():
    one_lobe = {"nodule_location": [("ct", "right upper lobe, posterior segment"), ("n", "RUL")]}
    flag = run(CptAdditionalLobeUnsupported(), make_facts(one_lobe, cpt_codes=["31629", "31632"]))[0]
    assert flag.severity is Severity.MINOR
    two_lobes = {"nodule_location": [("ct", "right upper lobe"), ("n", "left lower lobe")]}
    assert run(CptAdditionalLobeUnsupported(), make_facts(two_lobes, cpt_codes=["31629", "31632"])) == []
    assert run(CptAdditionalLobeUnsupported(), make_facts(one_lobe, cpt_codes=["31629"])) == []
    assert run(CptAdditionalLobeUnsupported(), make_facts()) == []


def test_navigation_code_missing():
    check = CptNavigationCodeMissing()
    robotic = "Robotic-Assisted Transbronchial Lung Biopsy"
    flag = run(check, make_facts(procedure=robotic, cpt_codes=["31629"]))[0]
    assert flag.severity is Severity.MINOR
    assert run(check, make_facts(procedure=robotic, cpt_codes=["31629", "31627"])) == []
    assert run(check, make_facts(procedure="Transbronchial Lung Biopsy", cpt_codes=["31629"])) == []
    assert run(check, make_facts()) == []


def test_age_inconsistent():
    check = AgeInconsistent()
    dates = {"form": "2025-11-15", "pft": "2025-11-05"}
    observed = {
        "document_date": [(s, d) for s, d in dates.items()],
        "stated_age": [("form", 72), ("pft", 73)],
    }
    flags = run(check, make_facts(observed, date_of_birth="1952-03-15"))
    assert len(flags) == 1
    assert flags[0].sources == ["form"]
    assert flags[0].severity is Severity.MINOR
    ok = {**observed, "stated_age": [("form", 73), ("pft", 73)]}
    assert run(check, make_facts(ok, date_of_birth="1952-03-15")) == []
    assert run(check, make_facts(observed)) == []  # no DOB -> cannot check
    no_dates = {"stated_age": [("form", 72)]}
    assert run(check, make_facts(no_dates, date_of_birth="1952-03-15")) == []


def test_pending_items():
    flag = run(PendingPreprocedureItems(), make_facts({"pending_items": [("n", ["EKG"])]}, pending_items=["EKG"]))[0]
    assert flag.severity is Severity.INFO
    assert "EKG" in flag.message
    assert run(PendingPreprocedureItems(), make_facts()) == []


def test_run_checks_aggregates_and_accepts_custom_registry():
    facts = make_facts({"mrn": [("a", "1"), ("b", "2")]}, pending_items=["EKG"])
    codes = [f.code for f in run_checks(facts)]
    assert codes == ["PATIENT_IDENTITY_MISMATCH", "PENDING_PREPROCEDURE_ITEMS"]
    assert [f.code for f in run_checks(facts, checks=[PendingPreprocedureItems()])] == ["PENDING_PREPROCEDURE_ITEMS"]


def test_registry_codes_unique_and_complete():
    codes = [c.code for c in DEFAULT_CHECKS]
    assert len(codes) == len(set(codes)) == 11
