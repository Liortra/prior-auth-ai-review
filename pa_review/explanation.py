"""Human-readable reasons for the decision.

The explainer only words an already-made decision; it can never change the
status (ADR-001). ``TemplateExplainer`` is deterministic and works offline.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from pa_review.models import CaseFacts, CheckResult, CheckStatus, Decision, Flag, Severity, Status
from pa_review.normalize import lobe_of

_RATIONALE_LIMIT = 240


class Explainer(Protocol):
    """Produces the ``recommendation.reason`` text."""

    name: str

    def explain(
        self, facts: CaseFacts, decision: Decision, results: Sequence[CheckResult], flags: Sequence[Flag]
    ) -> str: ...


def _fmt(value: object) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


def _clip(text: str, limit: int = _RATIONALE_LIMIT) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text.rstrip(".")
    return text[:limit].rsplit(" ", 1)[0].rstrip(".,;:") + "..."


def _first(text: str) -> str:
    """First sentence of a rationale (the whole text if it has no sentence break)."""
    head, sep, _ = text.partition(". ")
    return head if sep else text


class TemplateExplainer:
    """Builds the reason from the facts and the decision with fixed sentence templates."""

    name = "template"

    def explain(
        self, facts: CaseFacts, decision: Decision, results: Sequence[CheckResult], flags: Sequence[Flag]
    ) -> str:
        if decision.status is Status.APPROVE:
            return self._approve(facts, results, flags)
        return self._manual_review(decision)

    @staticmethod
    def _manual_review(decision: Decision) -> str:
        reasons = "; ".join(decision.blocking_reasons) or "the case could not be assessed automatically"
        return f"Manual review required: {reasons}."

    @staticmethod
    def _approve(facts: CaseFacts, results: Sequence[CheckResult], flags: Sequence[Flag]) -> str:
        lobe = lobe_of(str(facts.get("nodule_location") or ""))
        nodule = f"suspicious {lobe} pulmonary nodule" if lobe else "suspicious pulmonary nodule"
        details = [
            ("", facts.get("nodule_size")),
            ("Lung-RADS ", facts.get("lung_rads")),
            ("SUVmax ", facts.get("suv_max")),
            (
                "malignancy risk ",
                f"{_fmt(facts.get('malignancy_risk_percent'))}%" if facts.get("malignancy_risk_percent") else None,
            ),
        ]
        described = ", ".join(f"{label}{_fmt(v)}" for label, v in details if v)
        sentences = [
            f"The clinical findings support tissue diagnosis: {nodule}"
            + (f" ({described})" if described else "")
            + ", and tissue sampling is recommended."
        ]
        procedure = facts.get("procedure") or "requested procedure"
        pulmonary = ", ".join(
            f"{label} {_fmt(facts.get(key))}%"
            for label, key in (("FEV1", "fev1_percent"), ("DLCO", "dlco_percent"))
            if facts.get(key) is not None
        )
        fit = f"The requested {procedure} is appropriate based on the lesion location"
        fit += (
            f" and the patient's pulmonary condition ({pulmonary})." if pulmonary else " and the patient's condition."
        )
        sentences.append(fit)
        if rationale := facts.get("procedure_rationale"):
            sentences.append(f"Documented rationale: {_clip(_first(str(rationale)))}.")
        safety = next((r for r in results if r.id == "NO_CONTRAINDICATION" and r.status is CheckStatus.PASS), None)
        if safety:
            sentences.append(f"Pre-procedure tests show no contraindication: {safety.detail}.")
        notes = [f.code for f in flags if f.severity is not Severity.INFO]
        if notes:
            sentences.append(f"Non-blocking notes for the reviewer: {', '.join(notes)}.")
        return " ".join(sentences)
