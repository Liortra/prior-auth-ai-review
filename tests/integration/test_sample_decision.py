from pathlib import Path

from pa_review.consistency import run_checks
from pa_review.consolidation import consolidate
from pa_review.decision import DecisionEngine
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import CheckStatus, Status

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"


def test_sample_case_is_approved_with_four_passing_criteria():
    extractor = RulesExtractor()
    facts = consolidate([extractor.extract(d) for d in load_folder(CASE_DIR)])
    decision, results = DecisionEngine().decide(facts, run_checks(facts))
    assert {r.id: r.status for r in results} == dict.fromkeys(
        ["SUSPICIOUS_NODULE", "TISSUE_SAMPLING_RECOMMENDED", "PROCEDURE_MATCHES_FINDINGS", "NO_CONTRAINDICATION"],
        CheckStatus.PASS,
    )
    assert decision.status is Status.APPROVE
    assert decision.blocking_reasons == []
