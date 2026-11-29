"""Human-readable reasons for the decision.

Explainers only word an already-made decision; they can never change the
status (ADR-001). ``TemplateExplainer`` is deterministic and works offline;
``LLMExplainer`` raises ``LLMError`` on any problem so the pipeline can fall
back to the template and record it in ``audit.fallbacks`` (ADR-017).
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Protocol

from pa_review.errors import LLMError
from pa_review.llm_client import LLMClient
from pa_review.models import CaseFacts, CheckResult, Decision, Flag, Status
from pa_review.normalize import lobe_of


class Explainer(Protocol):
    """Produces the ``recommendation.reason`` text."""

    name: str

    def explain(
        self, facts: CaseFacts, decision: Decision, results: Sequence[CheckResult], flags: Sequence[Flag]
    ) -> str: ...


def _fmt(value: object) -> str:
    return f"{value:g}" if isinstance(value, float) else str(value)


class TemplateExplainer:
    """Builds the reason from the facts and the decision with fixed sentence templates."""

    name = "template"

    def explain(
        self, facts: CaseFacts, decision: Decision, results: Sequence[CheckResult], flags: Sequence[Flag]
    ) -> str:
        if decision.status is Status.APPROVE:
            return self._approve(facts)
        return self._manual_review(decision)

    @staticmethod
    def _manual_review(decision: Decision) -> str:
        reasons = "; ".join(decision.blocking_reasons) or "the case could not be assessed automatically"
        return f"Manual review required: {reasons}."

    @staticmethod
    def _approve(facts: CaseFacts) -> str:
        """At most two sentences: finding + recommendation, then why the approach fits."""
        lobe = lobe_of(str(facts.get("nodule_location") or ""))
        nodule = f"suspicious {lobe} nodule" if lobe else "suspicious nodule"
        details = ", ".join(
            f"{label}{_fmt(value)}"
            for label, value in (("", facts.get("nodule_size")), ("Lung-RADS ", facts.get("lung_rads")))
            if value
        )
        first = f"The clinical findings ({nodule}{', ' + details if details else ''}) support tissue diagnosis."
        procedure = facts.get("procedure") or "procedure"
        context = []
        if facts.get("fev1_percent") is not None:
            context.append(f"FEV1 {_fmt(facts.get('fev1_percent'))}%")
        if "pneumothorax" in str(facts.get("procedure_rationale") or "").lower():
            context.append("lower pneumothorax risk than CT-guided biopsy")
        second = (
            f"The requested {procedure} is appropriate based on the lesion location "
            "and the patient's pulmonary condition"
        )
        second += f" ({', '.join(context)})." if context else "."
        return f"{first} {second}"


_EXPLAINER_SYSTEM = """\
You write the short justification of a prior-authorization decision that was ALREADY made by deterministic rules.
Write at most 2 plain sentences (under 350 characters in total) for a utilisation-management reviewer: first the \
key finding (nodule location, size, Lung-RADS) and that tissue diagnosis is supported, then why the requested \
procedure fits the lesion location and the patient's pulmonary condition. Use only the facts provided; do not add \
new facts, do not list lab values, and do not mention the rule engine. The decision is APPROVE: never suggest otherwise.
"""

_PRIVATE_FIELDS = frozenset({"patient_name", "date_of_birth", "mrn", "case_id", "requesting_provider"})
_CONTRADICTION = re.compile(
    r"manual review|\bdeny\b|\bdenied\b|\breject|not (?:be )?approv|cannot (?:be )?approv|\bunable to approve", re.I
)
_MAX_REASON_CHARS = 700


class LLMExplainer:
    """Asks Claude to word an APPROVE reason; MANUAL_REVIEW reasons stay deterministic."""

    name = "llm"

    def __init__(self, client: LLMClient) -> None:
        self._client = client
        self._manual = TemplateExplainer()

    def explain(
        self, facts: CaseFacts, decision: Decision, results: Sequence[CheckResult], flags: Sequence[Flag]
    ) -> str:
        """Return the reason; raises ``LLMError`` if the call fails or the text is unusable."""
        if decision.status is not Status.APPROVE:
            return self._manual.explain(facts, decision, results, flags)
        payload = {
            "decision": decision.status.value,
            "facts": {k: v for k, v in facts.values.items() if k not in _PRIVATE_FIELDS},
            "criteria": [{"id": r.id, "status": r.status.value, "detail": r.detail} for r in results],
        }
        text = " ".join(self._client.complete(_EXPLAINER_SYSTEM, json.dumps(payload, default=str)).split())
        if not text or len(text) > _MAX_REASON_CHARS or _CONTRADICTION.search(text):
            raise LLMError("The generated explanation was empty, too long or contradicts the decision")
        return text
