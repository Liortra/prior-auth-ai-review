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
from pa_review.errors import PAReviewError
from pa_review.explanation import Explainer, TemplateExplainer
from pa_review.extraction.base import Extractor
from pa_review.extraction.rules import RulesExtractor
from pa_review.ingestion import load_folder
from pa_review.models import CaseReport, DocExtraction, Document
from pa_review.report import build_report, to_required_json

Mode = Literal["auto", "rules", "llm"]


class Pipeline:
    """documents -> extractions -> facts -> flags + criteria -> decision -> reason -> report."""

    def __init__(
        self,
        extractor: Extractor,
        explainer: Explainer,
        criteria: Sequence[Criterion] = DEFAULT_CRITERIA,
        checks: Sequence[ConsistencyCheck] = DEFAULT_CHECKS,
        thresholds: Thresholds = THRESHOLDS,
    ) -> None:
        self._extractor = extractor
        self._explainer = explainer
        self._engine = DecisionEngine(criteria)
        self._checks = checks
        self._thresholds = thresholds

    def run(self, documents: Sequence[Document]) -> CaseReport:
        """Review one case from its documents."""
        return self.review([self._extractor.extract(d) for d in documents])

    def review(self, extractions: Sequence[DocExtraction]) -> CaseReport:
        """Review a case from ready extractions (also the seam for tests that mutate facts)."""
        facts = consolidate(extractions)
        flags = run_checks(facts, self._checks, self._thresholds)
        decision, results = self._engine.decide(facts, flags, self._thresholds)
        reason = self._explainer.explain(facts, decision, results, flags)
        run_info: dict[str, object] = {
            "extraction_mode": self._extractor.name,
            "explainer": self._explainer.name,
            "fallbacks": [],
            "documents": [{"name": e.source, "doc_type": e.doc_type} for e in extractions],
        }
        return build_report(facts, decision, results, flags, reason, self._thresholds, run_info)


def build_pipeline(settings: Settings | None = None, mode: Mode = "auto") -> Pipeline:
    """Choose concrete extractor/explainer. The LLM path is added in task 6."""
    if mode == "llm":
        raise PAReviewError("LLM mode is not available yet")
    return Pipeline(extractor=RulesExtractor(), explainer=TemplateExplainer())


def run_folder(
    path: Path | str, settings: Settings | None = None, mode: Mode = "auto", include_audit: bool = True
) -> dict[str, Any]:
    """Convenience: load a case folder, run the pipeline, return the required JSON."""
    report = build_pipeline(settings, mode).run(load_folder(path))
    return to_required_json(report, include_audit=include_audit)
