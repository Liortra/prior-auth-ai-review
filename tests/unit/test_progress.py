from pa_review.__main__ import main
from pa_review.errors import LLMError
from pa_review.explanation import LLMExplainer, TemplateExplainer
from pa_review.extraction.llm import LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.models import Status
from pa_review.pipeline import Pipeline, build_pipeline
from tests.fakes import FakeLLMClient


def test_rules_mode_reports_the_expected_stage_sequence(case_docs):
    names = [d.name for d in case_docs]
    messages: list[str] = []
    report = build_pipeline(mode="rules").run(case_docs, messages.append)
    assert messages == [
        "Reading documents",
        *[f"Extracting {i}/5: {name} (rules)" for i, name in enumerate(names, start=1)],
        "Checking consistency",
        "Evaluating criteria",
        "Writing explanation",
        "Done",
    ]
    assert report.recommendation.status is Status.APPROVE


def test_fallback_messages_when_the_llm_fails(case_docs):
    client = FakeLLMClient(tool=LLMError("down"), text=LLMError("down"))
    pipeline = Pipeline(
        LLMExtractor(client),
        LLMExplainer(client),
        fallback_extractor=RulesExtractor(),
        fallback_explainer=TemplateExplainer(),
    )
    names = [d.name for d in case_docs]
    messages: list[str] = []
    pipeline.run(case_docs, messages.append)
    assert f"Extracting 1/5: {names[0]} (llm)" in messages
    assert [m for m in messages if m.startswith("Fallback")] == [
        *[f"Fallback to rules for {n}" for n in names],
        "Fallback to template explanation",
    ]
    assert messages[-1] == "Done"


def test_messages_contain_file_names_only_no_document_text(case_docs):
    messages: list[str] = []
    build_pipeline(mode="rules").run(case_docs, messages.append)
    joined = " ".join(messages)
    assert "Johnson" not in joined and "847291" not in joined.replace("PA-2025-847291", "")


def test_no_callback_is_a_noop_and_a_failing_callback_cannot_change_the_result(case_docs):
    def boom(_: str) -> None:
        raise RuntimeError("ui hook broke")

    pipeline = build_pipeline(mode="rules")
    plain = pipeline.run(case_docs)
    hooked = pipeline.run(case_docs, boom)
    assert hooked.recommendation == plain.recommendation


def test_cli_verbose_prints_progress_to_stderr(capsys, case_dir):
    assert main([str(case_dir), "--mode", "rules", "--verbose", "--strict-schema"]) == 0
    captured = capsys.readouterr()
    assert "[pa_review] Reading documents" in captured.err
    assert "[pa_review] Done" in captured.err
    assert "[pa_review]" not in captured.out  # stdout stays pure JSON


def test_cli_without_verbose_is_silent_on_stderr(capsys, case_dir):
    assert main([str(case_dir), "--mode", "rules"]) == 0
    assert capsys.readouterr().err == ""
