"""The LLM path end to end with a fake client: fallbacks, grounding and explainer behaviour."""

import pytest

from pa_review.config import Settings
from pa_review.errors import ExtractionError, LLMError, PAReviewError
from pa_review.explanation import LLMExplainer, TemplateExplainer
from pa_review.extraction.llm import LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.models import CaseFacts, CheckResult, CheckStatus, Decision, Status
from pa_review.pipeline import Pipeline, build_pipeline
from tests.fakes import FakeLLMClient, canned_from_rules

GOOD_TEXT = "Suspicious right upper lobe nodule (18 x 15 mm, Lung-RADS 4B); the biopsy approach fits the lesion."


def llm_pipeline(docs, tool=None, text=GOOD_TEXT) -> tuple[Pipeline, FakeLLMClient]:
    client = FakeLLMClient(tool=tool or canned_from_rules(docs), text=text)
    pipeline = Pipeline(
        LLMExtractor(client),
        LLMExplainer(client),
        fallback_extractor=RulesExtractor(),
        fallback_explainer=TemplateExplainer(),
        model=client.model,
    )
    return pipeline, client


def test_llm_path_approves_and_records_mode(case_docs):
    pipeline, client = llm_pipeline(case_docs)
    report = pipeline.run(case_docs)
    assert report.recommendation.status is Status.APPROVE
    assert report.recommendation.reason == GOOD_TEXT
    audit = report.audit
    assert (audit["extraction_mode"], audit["explainer"], audit["model"]) == ("llm", "llm", "fake-model")
    assert audit["fallbacks"] == []
    assert len(client.tool_calls) == 5
    assert not any(f["code"] in ("UNGROUNDED_VALUE", "WEAK_EVIDENCE") for f in audit["flags"])


def test_invalid_llm_output_for_one_document_falls_back_to_rules(case_docs):
    canned = canned_from_rules(case_docs)

    def handler(user: str):
        if case_docs[3].text in user:  # lab results
            return {"inr": "garbage"}
        return canned(user)

    report = llm_pipeline(case_docs, tool=handler)[0].run(case_docs)
    assert report.recommendation.status is Status.APPROVE
    fallbacks = report.audit["fallbacks"]
    assert len(fallbacks) == 1
    assert fallbacks[0]["stage"] == "extraction"
    assert fallbacks[0]["document"] == case_docs[3].name
    assert (fallbacks[0]["from"], fallbacks[0]["to"]) == ("llm", "rules")


def test_llm_outage_falls_back_for_every_document_and_the_explanation(case_docs):
    client_error = LLMError("down")
    pipeline, _ = llm_pipeline(case_docs, tool=client_error, text=client_error)
    report = pipeline.run(case_docs)
    assert report.recommendation.status is Status.APPROVE
    stages = [f["stage"] for f in report.audit["fallbacks"]]
    assert stages == ["extraction"] * 5 + ["explanation"]
    assert report.audit["explainer"] == "template"
    assert "right upper lobe" in report.recommendation.reason


def test_without_fallback_the_error_propagates(case_docs):
    client = FakeLLMClient(tool=LLMError("down"))
    with pytest.raises(LLMError):
        Pipeline(LLMExtractor(client), TemplateExplainer()).run(case_docs)


def test_hallucinated_value_is_dropped_flagged_and_blocks_approval(case_docs):
    canned = canned_from_rules(case_docs)

    def handler(user: str):
        data = canned(user)
        if case_docs[3].text in user:  # lab: platelets with a quote that is not in the document
            data["platelets_k"] = 245.0
            data["evidence"]["platelets_k"] = "Platelet count 245 confirmed by a second lab"
        return data

    report = llm_pipeline(case_docs, tool=handler)[0].run(case_docs)
    flags = {f["code"]: f for f in report.audit["flags"]}
    assert flags["UNGROUNDED_VALUE"]["severity"] == "minor"
    assert report.recommendation.status is Status.MANUAL_REVIEW
    assert "NO_CONTRAINDICATION" in report.recommendation.reason


# --- explainer ---------------------------------------------------------------------------------

FACTS = CaseFacts(values={"mrn": "1", "patient_name": "X Y", "nodule_size": "18 mm", "lung_rads": "4B"})
RESULTS = [CheckResult(id="A", description="d", status=CheckStatus.PASS, detail="ok")]


def explain(client, status=Status.APPROVE, reasons=()):
    decision = Decision(status=status, blocking_reasons=list(reasons))
    return LLMExplainer(client).explain(FACTS, decision, RESULTS, [])


def test_explainer_uses_llm_text_without_patient_identifiers():
    client = FakeLLMClient(text="Findings support biopsy.")
    assert explain(client) == "Findings support biopsy."
    sent = client.complete_calls[0]["user"]
    assert "18 mm" in sent
    assert "patient_name" not in sent and '"mrn"' not in sent


@pytest.mark.parametrize(
    "bad",
    ["", "This case needs manual review.", "The request is denied.", "x" * 800, "We cannot approve this."],
)
def test_explainer_rejects_unusable_or_contradicting_text(bad):
    client = FakeLLMClient(text=bad)
    if not bad:  # an empty completion is rejected by the same guard
        client = FakeLLMClient(text=" ")
    with pytest.raises(LLMError):
        explain(client)


def test_explainer_client_error_propagates_for_pipeline_fallback():
    with pytest.raises(LLMError):
        explain(FakeLLMClient(text=LLMError("down")))


def test_manual_review_reason_is_deterministic_and_does_not_call_the_llm():
    client = FakeLLMClient(text="Approved!")
    reason = explain(client, Status.MANUAL_REVIEW, ["X UNKNOWN: y"])
    assert reason == "Manual review required: X UNKNOWN: y."
    assert client.complete_calls == []


# --- factory -------------------------------------------------------------------------------------


def test_build_pipeline_auto_without_key_uses_rules(case_docs):
    pipeline = build_pipeline(Settings(), mode="auto")
    assert pipeline.run(case_docs).audit["extraction_mode"] == "rules"


def test_build_pipeline_llm_without_key_is_an_error():
    with pytest.raises(PAReviewError):
        build_pipeline(Settings(), mode="llm")


def test_build_pipeline_auto_with_key_uses_llm_with_injected_client(case_docs):
    client = FakeLLMClient(tool=canned_from_rules(case_docs))
    report = build_pipeline(Settings(anthropic_api_key="k"), mode="auto", client=client).run(case_docs)
    assert report.audit["extraction_mode"] == "llm"


def test_build_pipeline_rules_mode_ignores_key(case_docs):
    report = build_pipeline(Settings(anthropic_api_key="k"), mode="rules").run(case_docs)
    assert report.audit["extraction_mode"] == "rules"


def test_extraction_error_type_is_a_pipeline_error():
    assert issubclass(ExtractionError, PAReviewError)
