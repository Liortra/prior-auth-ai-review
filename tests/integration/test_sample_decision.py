from pa_review.consistency import run_checks
from pa_review.consolidation import consolidate
from pa_review.decision import DecisionEngine
from pa_review.extraction.rules import RulesExtractor
from pa_review.models import CheckStatus, Status


def test_sample_case_is_approved_with_four_passing_criteria(case_docs):
    extractor = RulesExtractor()
    facts = consolidate([extractor.extract(d) for d in case_docs])
    decision, results = DecisionEngine().decide(facts, run_checks(facts))
    assert {r.id: r.status for r in results} == dict.fromkeys(
        ["SUSPICIOUS_NODULE", "TISSUE_SAMPLING_RECOMMENDED", "PROCEDURE_MATCHES_FINDINGS", "NO_CONTRAINDICATION"],
        CheckStatus.PASS,
    )
    assert decision.status is Status.APPROVE
    assert decision.blocking_reasons == []
