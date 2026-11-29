from pa_review.criteria import DEFAULT_CRITERIA
from pa_review.decision import DecisionEngine
from pa_review.models import CaseFacts, CheckResult, CheckStatus, Flag, Severity, Status
from tests.unit.test_criteria import facts


class FixedCriterion:
    def __init__(self, id: str, status: CheckStatus) -> None:
        self.id, self.description, self._status = id, id, status

    def evaluate(self, facts, thresholds) -> CheckResult:
        return CheckResult(id=self.id, description=self.description, status=self._status, detail="because")


def flag(severity: Severity) -> Flag:
    return Flag(code="X", severity=severity, message="msg")


def test_all_pass_approves():
    decision, results = DecisionEngine().decide(facts(), [])
    assert decision.status is Status.APPROVE
    assert decision.blocking_reasons == []
    assert [r.status for r in results] == [CheckStatus.PASS] * 4


def test_one_unknown_goes_to_manual_review():
    decision, _ = DecisionEngine().decide(facts(lung_rads=None), [])
    assert decision.status is Status.MANUAL_REVIEW
    assert decision.blocking_reasons == ["SUSPICIOUS_NODULE UNKNOWN: Lung-RADS category is not documented"]


def test_one_fail_goes_to_manual_review():
    decision, _ = DecisionEngine().decide(facts(inr=2.0), [])
    assert decision.status is Status.MANUAL_REVIEW
    assert decision.blocking_reasons[0].startswith("NO_CONTRAINDICATION FAIL")


def test_material_flag_blocks_even_when_all_criteria_pass():
    material = Flag(code="PATIENT_IDENTITY_MISMATCH", severity=Severity.MATERIAL, message="mrn differ")
    decision, results = DecisionEngine().decide(facts(), [material])
    assert all(r.status is CheckStatus.PASS for r in results)
    assert decision.status is Status.MANUAL_REVIEW
    assert decision.blocking_reasons == ["PATIENT_IDENTITY_MISMATCH: mrn differ"]


def test_minor_and_info_flags_do_not_block():
    decision, _ = DecisionEngine().decide(facts(), [flag(Severity.MINOR), flag(Severity.INFO)])
    assert decision.status is Status.APPROVE
    assert decision.blocking_reasons == []


def test_no_criteria_never_approves():
    decision, results = DecisionEngine(criteria=[]).decide(facts(), [])
    assert decision.status is Status.MANUAL_REVIEW
    assert results == []


def test_engine_only_combines_results():
    passing = DecisionEngine([FixedCriterion("A", CheckStatus.PASS), FixedCriterion("B", CheckStatus.PASS)])
    assert passing.decide(CaseFacts(), [])[0].status is Status.APPROVE
    mixed = DecisionEngine([FixedCriterion("A", CheckStatus.PASS), FixedCriterion("B", CheckStatus.FAIL)])
    assert mixed.decide(CaseFacts(), [])[0].status is Status.MANUAL_REVIEW


def test_default_engine_uses_four_criteria():
    assert len(DEFAULT_CRITERIA) == 4
