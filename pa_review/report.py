"""CaseReport construction and serialisation to the required JSON (ARCHITECTURE section 8)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pa_review.config import THRESHOLDS, Thresholds
from pa_review.criteria import coagulation_status
from pa_review.models import CaseFacts, CaseReport, CheckResult, CheckStatus, Decision, Flag, Recommendation
from pa_review.normalize import lobe_of


def _whole(value: object) -> object:
    """62.0 -> 62 so whole percentages are emitted as integers."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _text(facts: CaseFacts, field: str) -> str | None:
    value = facts.get(field)
    return None if value is None else str(value)


def _finding(facts: CaseFacts, results: Sequence[CheckResult]) -> str | None:
    if facts.get("nodule_size") is None and facts.get("nodule_location") is None:
        return None
    lobe = lobe_of(str(facts.get("nodule_location") or ""))
    suspicious = any(r.id == "SUSPICIOUS_NODULE" and r.status is CheckStatus.PASS for r in results)
    where = f" {lobe}" if lobe else ""
    return (
        f"Suspicious{where} pulmonary nodule"
        if suspicious
        else f"Pulmonary nodule ({lobe or 'location not documented'})"
    )


def _evidence(facts: CaseFacts) -> dict[str, list[dict[str, object]]]:
    return {
        field: [{"source": o.source, "value": o.value, "quote": o.evidence} for o in observations]
        for field, observations in facts.observations.items()
    }


def build_report(
    facts: CaseFacts,
    decision: Decision,
    results: Sequence[CheckResult],
    flags: Sequence[Flag],
    reason: str,
    thresholds: Thresholds = THRESHOLDS,
    run_info: dict[str, object] | None = None,
) -> CaseReport:
    """Assemble the full report; ``run_info`` (mode, fallbacks, documents) goes into ``audit``."""
    get = facts.get
    audit: dict[str, object] = {
        **(run_info or {}),
        "criteria": [r.model_dump(mode="json") for r in results],
        "flags": [f.model_dump(mode="json") for f in flags],
        "blocking_reasons": list(decision.blocking_reasons),
        "evidence": _evidence(facts),
    }
    return CaseReport(
        case_id=_text(facts, "case_id"),
        patient={
            "name": _text(facts, "patient_name"),
            "date_of_birth": _text(facts, "date_of_birth"),
            "mrn": _text(facts, "mrn"),
        },
        request={
            "procedure": get("procedure"),
            "cpt_codes": get("cpt_codes", []),
            "requested_date": get("requested_date"),
        },
        clinical_summary={
            "finding": _finding(facts, results),
            "nodule_size": get("nodule_size"),
            "lung_rads": get("lung_rads"),
            "suv_max": get("suv_max"),
            "fev1_percent": _whole(get("fev1_percent")),
            "dlco_percent": _whole(get("dlco_percent")),
            "coagulation_status": coagulation_status(facts, thresholds),
        },
        recommendation=Recommendation(status=decision.status, reason=reason),
        audit=audit,
    )


def to_required_json(report: CaseReport, include_audit: bool = True) -> dict[str, Any]:
    """The assignment's JSON schema, key order preserved; ``audit`` is an extra top-level key."""
    out: dict[str, Any] = {
        "case_id": report.case_id,
        "patient": dict(report.patient),
        "request": dict(report.request),
        "clinical_summary": dict(report.clinical_summary),
        "recommendation": {"status": report.recommendation.status.value, "reason": report.recommendation.reason},
    }
    if include_audit:
        out["audit"] = report.audit
    return out
