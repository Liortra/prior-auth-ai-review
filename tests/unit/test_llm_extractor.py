from pathlib import Path

import pytest

from pa_review.errors import ExtractionError, LLMError
from pa_review.extraction.llm import SYSTEM_PROMPT, TOOL_NAME, LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from tests.fakes import FakeLLMClient

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"
LAB = next(d for d in load_folder(CASE_DIR) if d.doc_type == "lab_results")


def valid_output() -> dict:
    return RulesExtractor().extract(LAB).model_dump(mode="json")


def test_valid_output_is_parsed():
    client = FakeLLMClient(tool=valid_output())
    result = LLMExtractor(client).extract(LAB)
    assert result.inr == 1.0
    assert result.platelets_k == 245.0
    assert result.evidence["inr"].startswith("INR")


def test_source_and_doc_type_come_from_the_document_not_the_model():
    data = {**valid_output(), "source": "evil.pdf", "doc_type": "ct_report"}
    result = LLMExtractor(FakeLLMClient(tool=data)).extract(LAB)
    assert result.source == LAB.name
    assert result.doc_type == "lab_results"


def test_request_uses_forced_tool_schema_and_document_text():
    client = FakeLLMClient(tool=valid_output())
    LLMExtractor(client).extract(LAB)
    call = client.tool_calls[0]
    assert call["tool_name"] == TOOL_NAME
    assert call["system"] == SYSTEM_PROMPT
    assert LAB.text in call["user"]
    props = call["schema"]["properties"]
    assert "inr" in props and "evidence" in props
    assert "source" not in props and "doc_type" not in props


def test_invalid_output_raises_extraction_error():
    with pytest.raises(ExtractionError):
        LLMExtractor(FakeLLMClient(tool={"inr": "not-a-number"})).extract(LAB)
    with pytest.raises(ExtractionError):
        LLMExtractor(FakeLLMClient(tool={"cpt_codes": "31629"})).extract(LAB)


def test_client_failure_propagates_as_llm_error():
    with pytest.raises(LLMError):
        LLMExtractor(FakeLLMClient(tool=LLMError("down"))).extract(LAB)
