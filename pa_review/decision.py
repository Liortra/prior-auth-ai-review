"""Deterministic decision engine (ARCHITECTURE section 7).

Contains no clinical knowledge: all medicine lives in the criteria. No LLM ever
touches the status (ADR-001).
"""

from __future__ import annotations

from collections.abc import Sequence

from pa_review.config import THRESHOLDS, Thresholds
from pa_review.criteria import DEFAULT_CRITERIA, Criterion
from pa_review.models import CaseFacts, CheckResult, CheckStatus, Decision, Flag, Severity, Status


class DecisionEngine:
    """APPROVE only if every criterion passes and no material flag exists; else MANUAL_REVIEW."""

    def __init__(self, criteria: Sequence[Criterion] = DEFAULT_CRITERIA) -> None:
        self._criteria = tuple(criteria)

    def decide(
        self, facts: CaseFacts, flags: Sequence[Flag], thresholds: Thresholds = THRESHOLDS
    ) -> tuple[Decision, list[CheckResult]]:
        """Evaluate all criteria and combine them with the flags into a Decision."""
        results = [c.evaluate(facts, thresholds) for c in self._criteria]
        reasons = [f"{r.id} {r.status.value}: {r.detail}" for r in results if r.status is not CheckStatus.PASS]
        reasons += [f"{f.code}: {f.message}" for f in flags if f.severity is Severity.MATERIAL]
        if not results:  # no rules must never mean "approve"
            reasons.append("No approval criteria are configured")
        status = Status.MANUAL_REVIEW if reasons else Status.APPROVE
        return Decision(status=status, blocking_reasons=reasons), results
