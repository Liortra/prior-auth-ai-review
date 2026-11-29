"""Orchestration and wiring. The only place that picks concrete classes (factory + DI)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pa_review.config import THRESHOLDS, Settings, Thresholds
from pa_review.consistency import DEFAULT_CHECKS, ConsistencyCheck, run_checks
from pa_review.consolidation import consolidate
from pa_review.criteria import DEFAULT_CRITERIA, Criterion
from pa_review.decision import DecisionEngine
from pa_review.errors import ExtractionError, LLMError, PAReviewError
from pa_review.explanation import Explainer, LLMExplainer, TemplateExplainer
from pa_review.extraction.base import Extractor
from pa_review.extraction.grounding import ground
from pa_review.extraction.llm import LLMExtractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.llm_client import AnthropicClient, LLMClient
from pa_review.models import CaseReport, DocExtraction, Document, Flag
from pa_review.report import build_report, to_required_json

Mode = Literal["auto", "rules", "llm"]


class Pipeline:
    """documents -> extractions -> grounding -> facts -> flags + criteria -> decision -> reason -> report.

    LLM failures degrade to the fallback extractor/explainer and are recorded in ``audit.fallbacks``.
    """

    def __init__(
        self,
        extractor: Extractor,
        explainer: Explainer,
        criteria: Sequence[Criterion] = DEFAULT_CRITERIA,
        checks: Sequence[ConsistencyCheck] = DEFAULT_CHECKS,
        thresholds: Thresholds = THRESHOLDS,
        fallback_extractor: Extractor | None = None,
        fallback_explainer: Explainer | None = None,
        model: str | None = None,
    ) -> None:
        self._extractor = extractor
        self._explainer = explainer
        self._engine = DecisionEngine(criteria)
        self._checks = checks
        self._thresholds = thresholds
        self._fallback_extractor = fallback_extractor
        self._fallback_explainer = fallback_explainer
        self._model = model

    def run(self, documents: Sequence[Document]) -> CaseReport:
        """Review one case from its documents."""
        fallbacks: list[dict[str, str]] = []
        extractions: list[DocExtraction] = []
        grounding_flags: list[Flag] = []
        for doc in documents:
            extraction = self._extract(doc, fallbacks)
            extraction, flags = ground(extraction, doc)
            extractions.append(extraction)
            grounding_flags.extend(flags)
        return self.review(extractions, grounding_flags, fallbacks)

    def review(
        self,
        extractions: Sequence[DocExtraction],
        extra_flags: Sequence[Flag] = (),
        fallbacks: Sequence[dict[str, str]] = (),
    ) -> CaseReport:
        """Review a case from ready extractions (also the seam for tests that mutate facts)."""
        fallbacks = list(fallbacks)
        facts = consolidate(extractions)
        flags = [*run_checks(facts, self._checks, self._thresholds), *extra_flags]
        decision, results = self._engine.decide(facts, flags, self._thresholds)
        reason, explainer_name = self._explain(facts, decision, results, flags, fallbacks)
        run_info: dict[str, object] = {
            "extraction_mode": self._extractor.name,
            "explainer": explainer_name,
            "model": self._model,
            "fallbacks": fallbacks,
            "documents": [{"name": e.source, "doc_type": e.doc_type} for e in extractions],
        }
        return build_report(facts, decision, results, flags, reason, self._thresholds, run_info)

    def _extract(self, doc: Document, fallbacks: list[dict[str, str]]) -> DocExtraction:
        try:
            return self._extractor.extract(doc)
        except (LLMError, ExtractionError) as exc:
            if self._fallback_extractor is None:
                raise
            fallbacks.append(
                _fallback("extraction", self._extractor.name, self._fallback_extractor.name, exc, doc.name)
            )
            return self._fallback_extractor.extract(doc)

    def _explain(self, facts, decision, results, flags, fallbacks: list[dict[str, str]]) -> tuple[str, str]:
        try:
            return self._explainer.explain(facts, decision, results, flags), self._explainer.name
        except LLMError as exc:
            if self._fallback_explainer is None:
                raise
            fallbacks.append(_fallback("explanation", self._explainer.name, self._fallback_explainer.name, exc))
            return self._fallback_explainer.explain(facts, decision, results, flags), self._fallback_explainer.name


def _fallback(stage: str, source: str, target: str, exc: Exception, document: str | None = None) -> dict[str, str]:
    entry = {"stage": stage, "from": source, "to": target, "reason": f"{type(exc).__name__}: {exc}"}
    if document:
        entry["document"] = document
    return entry


def build_pipeline(settings: Settings | None = None, mode: Mode = "auto", client: LLMClient | None = None) -> Pipeline:
    """Choose concrete extractor/explainer. ``auto`` uses the LLM only when an API key (or client) is available."""
    settings = settings or Settings.from_env()
    use_llm = mode == "llm" or (mode == "auto" and (client is not None or settings.llm_enabled))
    if not use_llm:
        return Pipeline(extractor=RulesExtractor(), explainer=TemplateExplainer())
    if client is None:
        if not settings.llm_enabled:
            raise PAReviewError("LLM mode needs ANTHROPIC_API_KEY (see .env.example)")
        client = AnthropicClient(settings)
    return Pipeline(
        extractor=LLMExtractor(client),
        explainer=LLMExplainer(client),
        fallback_extractor=RulesExtractor(),
        fallback_explainer=TemplateExplainer(),
        model=client.model,
    )


def run_folder(
    path: Path | str, settings: Settings | None = None, mode: Mode = "auto", include_audit: bool = True
) -> dict[str, Any]:
    """Convenience: load a case folder, run the pipeline, return the required JSON."""
    report = build_pipeline(settings, mode).run(load_folder(path))
    return to_required_json(report, include_audit=include_audit)
