import pytest

from pa_review.errors import ExtractionError, LLMError
from pa_review.extraction.llm import SYSTEM_PROMPT, TOOL_NAME, LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from tests.fakes import FakeLLMClient


@pytest.fixture(scope="module")
def lab(case_docs):
    return next(d for d in case_docs if d.doc_type == "lab_results")


def valid_output(lab) -> dict:
    return RulesExtractor().extract(lab).model_dump(mode="json")


def test_valid_output_is_parsed(lab):
    client = FakeLLMClient(tool=valid_output(lab))
    result = LLMExtractor(client).extract(lab)
    assert result.inr == 1.0
    assert result.platelets_k == 245.0
    assert result.evidence["inr"].startswith("INR")


def test_source_and_doc_type_come_from_the_document_not_the_model(lab):
    data = {**valid_output(lab), "source": "evil.pdf", "doc_type": "ct_report"}
    result = LLMExtractor(FakeLLMClient(tool=data)).extract(lab)
    assert result.source == lab.name
    assert result.doc_type == "lab_results"


def test_request_uses_forced_tool_schema_and_document_text(lab):
    client = FakeLLMClient(tool=valid_output(lab))
    LLMExtractor(client).extract(lab)
    call = client.tool_calls[0]
    assert call["tool_name"] == TOOL_NAME
    assert call["system"] == SYSTEM_PROMPT
    assert lab.text in call["user"]
    props = call["schema"]["properties"]
    assert "inr" in props and "evidence" in props
    assert "source" not in props and "doc_type" not in props


def test_invalid_output_raises_extraction_error(lab):
    with pytest.raises(ExtractionError):
        LLMExtractor(FakeLLMClient(tool={"inr": "not-a-number"})).extract(lab)
    with pytest.raises(ExtractionError):
        LLMExtractor(FakeLLMClient(tool={"cpt_codes": "31629"})).extract(lab)


def test_client_failure_propagates_as_llm_error(lab):
    with pytest.raises(LLMError):
        LLMExtractor(FakeLLMClient(tool=LLMError("down"))).extract(lab)
