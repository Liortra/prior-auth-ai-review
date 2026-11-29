from pathlib import Path

from pa_review.__main__ import main
from pa_review.errors import LLMError
from pa_review.explanation import LLMExplainer, TemplateExplainer
from pa_review.extraction.llm import LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import Status
from pa_review.pipeline import Pipeline, build_pipeline
from tests.fakes import FakeLLMClient

CASE_DIR = Path(__file__).resolve().parents[2] / "data" / "case_PA-2025-847291"
DOCS = load_folder(CASE_DIR)
NAMES = [d.name for d in DOCS]


def test_rules_mode_reports_the_expected_stage_sequence():
    messages: list[str] = []
    report = build_pipeline(mode="rules").run(DOCS, messages.append)
    assert messages == [
        "Reading documents",
        *[f"Extracting {i}/5: {name} (rules)" for i, name in enumerate(NAMES, start=1)],
        "Checking consistency",
        "Evaluating criteria",
        "Writing explanation",
        "Done",
    ]
    assert report.recommendation.status is Status.APPROVE


def test_fallback_messages_when_the_llm_fails():
    client = FakeLLMClient(tool=LLMError("down"), text=LLMError("down"))
    pipeline = Pipeline(
        LLMExtractor(client),
        LLMExplainer(client),
        fallback_extractor=RulesExtractor(),
        fallback_explainer=TemplateExplainer(),
    )
    messages: list[str] = []
    pipeline.run(DOCS, messages.append)
    assert f"Extracting 1/5: {NAMES[0]} (llm)" in messages
    assert [m for m in messages if m.startswith("Fallback")] == [
        *[f"Fallback to rules for {n}" for n in NAMES],
        "Fallback to template explanation",
    ]
    assert messages[-1] == "Done"


def test_messages_contain_file_names_only_no_document_text():
    messages: list[str] = []
    build_pipeline(mode="rules").run(DOCS, messages.append)
    joined = " ".join(messages)
    assert "Johnson" not in joined and "847291" not in joined.replace("PA-2025-847291", "")


def test_no_callback_is_a_noop_and_a_failing_callback_cannot_change_the_result():
    def boom(_: str) -> None:
        raise RuntimeError("ui hook broke")

    pipeline = build_pipeline(mode="rules")
    plain = pipeline.run(DOCS)
    hooked = pipeline.run(DOCS, boom)
    assert hooked.recommendation == plain.recommendation


def test_cli_verbose_prints_progress_to_stderr(capsys):
    assert main([str(CASE_DIR), "--mode", "rules", "--verbose", "--strict-schema"]) == 0
    captured = capsys.readouterr()
    assert "[pa_review] Reading documents" in captured.err
    assert "[pa_review] Done" in captured.err
    assert "[pa_review]" not in captured.out  # stdout stays pure JSON


def test_cli_without_verbose_is_silent_on_stderr(capsys):
    assert main([str(CASE_DIR), "--mode", "rules"]) == 0
    assert capsys.readouterr().err == ""
